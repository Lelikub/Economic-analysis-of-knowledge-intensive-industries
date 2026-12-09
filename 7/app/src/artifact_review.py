import os
import shutil
import subprocess
from pathlib import Path
from xml.etree.ElementTree import Element, ElementTree, SubElement

from docx import Document
from PIL import Image
from pypdf import PdfReader

from .serialization import sha256

APP = Path(__file__).resolve().parents[1]


def report_text(doc):
    return "\n".join([p.text for p in doc.paragraphs]
                     + [c.text for table in doc.tables for row in table.rows for c in row.cells])


def compact(text):
    return "".join(text.replace("–","−").replace("-","−").split())


def images_on_page(page):
    images = len(page.images)
    patterns = page["/Resources"].get("/Pattern", {})
    painted = {operands[-1] for operands,operator in page.get_contents().operations
               if operator in (b"scn",b"SCN") and operands and isinstance(operands[-1],str)}
    for key in painted.intersection(patterns):
        xobjects = patterns[key].get_object().get("/Resources",{}).get("/XObject",{})
        images += sum(obj.get_object().get("/Subtype")=="/Image" for obj in xobjects.values())
    return images


class ArtifactAudit:
    def __init__(self,out,logs,harness):
        self.out,self.logs,self.harness = out,logs,harness

    def invoke(self,command,slug,cwd):
        log = self.logs / f"{self.harness.run_id}_{slug}.txt"
        env = dict(os.environ,TMP=str(self.logs),TEMP=str(self.logs),TMPDIR=str(self.logs))
        try:
            proc = subprocess.run(command,cwd=cwd,env=env,capture_output=True,timeout=55,
                                  creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
            log.write_bytes(proc.stdout+b"\n--- stderr ---\n"+proc.stderr)
            if proc.returncode:
                self.harness.append("render",slug,"FAIL",error=f"exit {proc.returncode}",traceback_path=log.name)
            return proc.returncode==0
        except (OSError,subprocess.TimeoutExpired) as e:
            log.write_text(str(e),encoding="utf-8")
            self.harness.append("render",slug,"FAIL",error=str(e),traceback_path=log.name)
            return False

    def convert(self,path,slug):
        pdf = path.with_suffix(".pdf")
        roots = {Path(os.environ[k]) for k in ("ProgramFiles","ProgramW6432","ProgramFiles(x86)","LOCALAPPDATA")
                 if k in os.environ}
        fonts = Path(os.environ.get("LOCALAPPDATA",""))/"R7-Office/Editors/data/fonts"
        all_fonts = fonts/"AllFonts.js"
        for root in sorted(roots):
            x2t = root/"R7-Office/Editors/converter/x2t.exe"
            if x2t.is_file() and all_fonts.is_file() and (fonts/"font_selection.bin").is_file():
                work = self.logs/f"{self.harness.run_id}_{slug}_r7"
                work.mkdir(exist_ok=True)
                task = Element("TaskQueueDataConvert")
                values = {"m_sFileFrom":path,"m_sFileTo":pdf,"m_nFormatTo":513,"m_sFontDir":fonts,
                          "m_sAllFontsPath":all_fonts,"m_sTempDir":work}
                for name,value in values.items():
                    SubElement(task,name).text=str(value)
                xml=self.logs/f"{self.harness.run_id}_{slug}_x2t.xml"
                ElementTree(task).write(xml,encoding="utf-8",xml_declaration=True)
                if self.invoke([str(x2t),str(xml)],slug+"_x2t",x2t.parent) and pdf.is_file():
                    return "Р7-Офис"
        if program := shutil.which("soffice") or shutil.which("libreoffice"):
            profile=(self.logs/f"{self.harness.run_id}_lo").as_uri()
            command=[program,"-env:UserInstallation="+profile,"--headless","--convert-to","pdf","--outdir",str(path.parent),str(path)]
            if self.invoke(command,slug+"_libreoffice",path.parent) and pdf.is_file():
                return "LibreOffice"
        return None

    def render(self,pdf,slug):
        dest=self.out/"review"/slug
        dest.mkdir(parents=True,exist_ok=True)
        if pw := shutil.which("powershell"):
            command=[pw,"-NoProfile","-NonInteractive","-ExecutionPolicy","Bypass","-File",
                     str(APP/"tools/render_pdf.ps1"),"-PdfPath",str(pdf),"-OutputDirectory",str(dest)]
        elif pp := shutil.which("pdftoppm"):
            command=[pp,"-r","108","-png",str(pdf),str(dest/"page")]
        else:
            return {}
        if not self.invoke(command,slug+"_raster",self.out):
            return {}
        evidence={}
        for f in sorted(dest.glob("page*.png")):
            with Image.open(f) as im:
                im.verify()
            evidence[f.relative_to(self.out).as_posix()]=sha256(f)
        return evidence

    def inspect(self,paths,figure_count,tokens):
        reports=[]
        for path,slug in zip(paths,("full","memo")):
            doc=Document(path)
            body=compact(report_text(doc))
            labels=[p.text for p in doc.paragraphs if p.text.startswith("Рисунок ")]
            matched={token:compact(token) in body for token in tokens}
            ordered_sections=all(any(p.text.startswith(f"{i}. ") for p in doc.paragraphs) for i in range(1,7))
            valid=(ordered_sections and len(doc.tables)>0 and all(matched.values()) and
                   len(doc.inline_shapes)==len(labels)==figure_count and "["+"ОБЪЕКТ" not in body)
            info=dict(file=path.name,docx_sha256=sha256(path),docx_status="PASS" if valid else "FAIL",
                      sections=ordered_sections,tables=len(doc.tables),figures=len(labels),metrics_match=matched,
                      pdf_status="PDF_NOT_GENERATED",visual_status="NOT_VERIFIED")
            if engine := self.convert(path,slug):
                pdf = path.with_suffix(".pdf")
                pages=list(PdfReader(pdf).pages)
                texts=[x.extract_text() or "" for x in pages]
                content=compact("".join(texts))
                render=self.render(pdf,slug)
                counts=[images_on_page(p) for p in pages]
                images=sum(counts)
                figure_pages_ok=(sum(x.count("Рисунок") for x in texts)==figure_count and
                                 all(n>=t.count("Рисунок") for n,t in zip(counts,texts)))
                nonempty=all(t.strip() and "\0" not in t for t in texts)
                pages_ok=slug!="memo" or 4<=len(pages)<=7
                pdf_match={token:compact(token) in content for token in tokens}
                valid_pdf=nonempty and pages_ok and figure_pages_ok and all(pdf_match.values()) and len(render)==len(pages)
                info.update(pdf=pdf.name,pdf_sha256=sha256(pdf),converter=engine,pages=len(pages),images=images,
                            nonempty_pages=nonempty,figure_pages_ok=figure_pages_ok,pdf_metrics_match=pdf_match,renders=render,
                            pdf_status="PASS" if valid_pdf else "FAIL")
            self.harness.append("artifacts",slug,info["docx_status"],metric=path.name)
            self.harness.append("artifacts",slug+"_pdf",info["pdf_status"],metric=info.get("pdf",slug))
            reports.append(info)
        return reports
