import os
import re
import shutil
import subprocess
from pathlib import Path
from xml.etree.ElementTree import Element, ElementTree, SubElement

from docx import Document
from PIL import Image
from pypdf import PdfReader

from .analysis import fmt, mln
from .serialization import sha256, write_json

APP = Path(__file__).resolve().parents[1]


def compact(text):
    return "".join(text.replace("–", "−").replace("-", "−").split())


def report_tokens(result):
    entries = {
        "NPV merchant": mln(result.cvp.npv),
        "EBITDA merchant": mln(result.cvp.ebitda),
        "денежная BE": fmt(result.cvp.break_evens["cash"].value, 0),
        "финансовая BE": fmt(result.cvp.break_evens["npv"].value, 0),
        "мощность": fmt(result.logistics.regulations[0].volume / result.logistics.regulations[0].capacity_usage, 0)
        if result.logistics.regulations[0].capacity_usage else None,
    }
    if result.risk:
        entries.update({"NPV toll": mln(result.risk.toll_npv), "CVaR merchant": mln(result.risk.risks["euler"].cvar),
                        "финансовый тариф": fmt(result.risk.fee_npv)})
    return {key: value for key, value in entries.items() if value not in (None, "н/д")}


def report_text(doc):
    return "\n".join([p.text for p in doc.paragraphs]
                     + [cell.text for table in doc.tables for row in table.rows for cell in row.cells])


def images_on_page(page):
    images = len(page.images)
    patterns = page["/Resources"].get("/Pattern", {})
    painted = {operands[-1] for operands, operator in page.get_contents().operations
               if operator in (b"scn", b"SCN") and operands and isinstance(operands[-1], str)}
    for name in painted.intersection(patterns):
        resources = patterns[name].get_object().get("/Resources", {})
        images += sum(obj.get_object().get("/Subtype") == "/Image"
                      for obj in resources.get("/XObject", {}).values())
    return images


class ArtifactAudit:
    def __init__(self, out, logs, harness):
        self.out = out
        self.logs = logs
        self.harness = harness
        self.review = out / "review"
        self.review.mkdir(exist_ok=True)

    def invoke(self, command, artifact_id, cwd):
        log = self.logs / f"{self.harness.run_id}_{artifact_id}.txt"
        try:
            env = dict(os.environ, TMP=str(self.logs), TEMP=str(self.logs), TMPDIR=str(self.logs))
            result = subprocess.run(command, cwd=cwd, env=env, stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT, timeout=55,
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            log.write_bytes(result.stdout)
            if result.returncode:
                self.harness.record("render", artifact_id, status="FAIL", severity="WARNING",
                                    error=f"Код выхода {result.returncode}", traceback_path=log.name)
            return result.returncode == 0
        except (OSError, subprocess.TimeoutExpired) as error:
            log.write_text(str(error), encoding="utf-8")
            self.harness.record("render", artifact_id, status="FAIL", severity="WARNING",
                                error=str(error), traceback_path=log.name)
            return False

    def convert(self, path, slug):
        pdf = path.with_suffix(".pdf")
        program_dirs = {os.environ.get(key) for key in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)")}
        for root in sorted(x for x in program_dirs if x):
            x2t = Path(root) / "R7-Office/Editors/converter/x2t.exe"
            fonts = Path(os.environ.get("LOCALAPPDATA", "")) / "R7-Office/Editors/data/fonts"
            all_fonts = fonts / "AllFonts.js"
            if x2t.is_file() and all_fonts.is_file() and (fonts / "font_selection.bin").is_file():
                work = self.logs / f"{self.harness.run_id}_{slug}_r7"
                work.mkdir()
                task = Element("TaskQueueDataConvert")
                parameters = {
                    "m_sFileFrom": path, "m_sFileTo": pdf, "m_nFormatTo": 513,
                    "m_sFontDir": fonts, "m_sAllFontsPath": all_fonts, "m_sTempDir": work,
                }
                for name, value in parameters.items():
                    SubElement(task, name).text = str(value)
                xml = self.logs / f"{self.harness.run_id}_{slug}_x2t.xml"
                ElementTree(task).write(xml, encoding="utf-8", xml_declaration=True)
                if self.invoke([str(x2t), str(xml)], slug + "_x2t", x2t.parent) and pdf.is_file():
                    return "Р7-Офис (x2t)"
        if program := (shutil.which("soffice") or shutil.which("libreoffice")):
            profile = (self.logs / ("lo_" + self.harness.run_id)).as_uri()
            command = [program, "-env:UserInstallation=" + profile, "--headless",
                       "--convert-to", "pdf", "--outdir", str(path.parent), str(path)]
            if self.invoke(command, slug + "_libreoffice", path.parent) and pdf.is_file():
                return "LibreOffice"
        return None

    def render(self, pdf, slug):
        target = self.review / slug
        target.mkdir(exist_ok=True)
        if runner := shutil.which("powershell"):
            command = [runner, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File",
                       str(APP / "tools/render_pdf.ps1"), "-PdfPath", str(pdf), "-OutputDirectory", str(target)]
        elif runner := shutil.which("pdftoppm"):
            command = [runner, "-r", "120", "-png", str(pdf), str(target / "page")]
        else:
            return {}
        if not self.invoke(command, slug + "_raster", self.out):
            return {}
        evidence = {}
        for path in sorted(target.glob("page*.png")):
            with Image.open(path) as im:
                im.verify()
            evidence[path.relative_to(self.out).as_posix()] = sha256(path)
        return evidence

    def review_report(self, path, result, slug, expected_figures):
        doc = Document(path)
        text = report_text(doc)
        tokens = report_tokens(result)
        values = {name: compact(value) in compact(text) for name, value in tokens.items()}
        captions = [p.text for p in doc.paragraphs if p.text.startswith("Рисунок ")]
        table_captions = [p.text for p in doc.paragraphs if p.text.startswith("Таблица ")]
        has_header = all(table.rows[0]._tr.xpath("./w:trPr/w:tblHeader") for table in doc.tables)
        status = ("PASS" if all(values.values()) and len(captions) == len(doc.inline_shapes) == expected_figures
                  and len(doc.tables) == len(table_captions) and has_header
                  and not re.search(r"\[(?:N|НАЗВАНИЕ|ОБЪЕКТ|ГОРОД|ГОД)", text) else "FAIL")
        info = {"docx_status": status, "sha256": sha256(path), "metrics_match": values, "tables": len(doc.tables),
                "figures": len(captions), "visual_status": "NOT_VERIFIED", "pdf_status": "NOT_VERIFIED"}
        engine = self.convert(path, slug)
        if engine is None:
            self.harness.record("artifacts", slug + "_pdf", status="NOT_VERIFIED", severity="WARNING",
                                error="Конвертер DOCX→PDF недоступен")
            return info
        pdf = path.with_suffix(".pdf")
        pages = PdfReader(pdf).pages
        texts = [page.extract_text() or "" for page in pages]
        pdf_tokens = {name: compact(value) in compact("\n".join(texts)) for name, value in tokens.items()}
        figure_pages = []
        for i, page in enumerate(pages):
            caption_count = len(re.findall(r"Рисунок\d+\.", compact(texts[i])))
            if caption_count:
                figure_pages.append({"page": i + 1, "captions": caption_count, "images": images_on_page(page)})
        nonempty = all(text.strip() and "\0" not in text for text in texts)
        page_count_ok = slug != "memo" or 4 <= len(pages) <= 7
        figures_with_captions = (sum(x["captions"] for x in figure_pages) == expected_figures
                                 and all(x["images"] >= x["captions"] for x in figure_pages))
        rendered = self.render(pdf, slug)
        info.update({"pdf_status": "PASS" if page_count_ok and nonempty and figures_with_captions
                     and all(pdf_tokens.values()) else "FAIL", "engine": engine, "pages": len(pages),
                     "pdf_sha256": sha256(pdf), "nonempty_pages": nonempty, "page_count_in_range": page_count_ok,
                     "figure_pages": figure_pages, "figure_caption_same_page": figures_with_captions,
                     "pdf_metrics_match": pdf_tokens, "rendered_pages": rendered,
                     "render_status": "PASS" if len(rendered) == len(pages) else "NOT_VERIFIED"})
        return info

    def build(self, paths, result):
        rv = {}
        for path, slug, count in zip(paths, ("full", "memo"), (6, 4)):
            if result.risk is None:
                count -= 2 if slug == "full" else 1
            info = self.review_report(path, result, slug, count)
            rv[slug] = info
            self.harness.record("artifacts", slug + "_docx", "Числа, таблицы, рисунки",
                                source=path.name, status=info["docx_status"])
            self.harness.record("artifacts", slug + "_pdf_layout", "Пагинация и подписи",
                                source=info.get("engine", ""), status=info["pdf_status"],
                                severity="BLOCKER" if info["pdf_status"] == "FAIL" else "INFO")
        write_json(self.out / "report_validation.json", rv)
        return rv
