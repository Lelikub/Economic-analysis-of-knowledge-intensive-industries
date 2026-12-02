import importlib.metadata
import logging
import os
from pathlib import Path
import platform
import subprocess
import sys
import time
import traceback
from uuid import uuid4
from xml.etree import ElementTree

from .analysis import AnalysisBuilder
from .artifact_review import ArtifactAudit
from .harness import Harness, timestamp
from .loaders import NAMES, load_project
from .plotting import PlotBuilder
from .reporting import ReportBuilder
from .serialization import export_results, sha256, write_json
from .services import CalculationService
from .validators import validate_input
from .verification import VerificationService

APP = Path(__file__).resolve().parents[1]
ROOT = APP.parents[1]
PACKAGES = ("numpy", "scipy", "matplotlib", "Pillow", "python-docx", "pypdf", "pytest")


def git(*args):
    proc = subprocess.run(["git", "-c", "core.quotepath=false", *args], cwd=ROOT,
                          capture_output=True, encoding="utf-8", errors="replace", timeout=10)
    if proc.returncode:
        return {"status": "NOT_VERIFIED", "error": proc.stderr.strip()}
    return proc.stdout.strip()


class Orchestrator:
    def __init__(self, options):
        self.options = options
        self.logs = APP / "logs"
        self.run_id = timestamp()[:19].replace("-", "").replace(":", "") + "_" + uuid4().hex[:8]
        self.h = Harness(self.logs, self.run_id)
        self.out = self.logs / ("run_" + self.run_id)
        self.out.mkdir()
        self.sources = {}
        self.verifier = VerificationService(self.h)
        self.manifest = {"run_id": self.run_id, "started": timestamp(), "status": "RUNNING", "seed": options.seed,
                         "data": str(options.data), "template": str(options.template), "output": str(options.output),
                         "stages": {}, "blockers": [], "test_summaries": {}}
        self.log = logging.getLogger("ea6." + self.run_id)
        self.log.setLevel(logging.INFO)
        self.log.propagate = False
        handler = logging.FileHandler(self.logs / "execution.log", encoding="utf-8")
        handler.setFormatter(logging.Formatter(f"%(asctime)s | {self.run_id} | %(levelname)s | %(message)s"))
        self.log.addHandler(handler)

    def stage(self, name, fn, allowed=True):
        if not allowed:
            self.manifest["stages"][name] = {"status": "BLOCKED", "duration_seconds": 0}
            self.h.record(name, "dependency", status="BLOCKED", severity="BLOCKER", probable_cause="Ошибка предшествующей стадии")
            self.log.warning("%s BLOCKED", name)
            return None
        start = time.perf_counter()
        self.log.info("%s START", name)
        try:
            value = fn()
        except Exception as err:
            trace = self.logs / (self.run_id + "_" + name + ".traceback.txt")
            trace.write_text(traceback.format_exc(), encoding="utf-8")
            self.log.exception("%s: %s", name, err)
            self.h.record(name, "exception", status="FAIL", severity="BLOCKER", error=str(err),
                          traceback_path=trace.name, probable_cause=type(err).__name__)
            self.manifest["blockers"].append(f"{name}: {err}")
            self.manifest["stages"][name] = {"status": "FAIL", "duration_seconds": time.perf_counter() - start}
            return None
        self.manifest["stages"][name] = {"status": "PASS", "duration_seconds": time.perf_counter() - start}
        self.log.info("%s END PASS in %.3f s", name, time.perf_counter() - start)
        return value

    def load(self):
        self.manifest["git_start"] = {"branch": git("branch", "--show-current"), "head": git("rev-parse", "HEAD"),
                                     "status": git("status", "--short", "--untracked-files=normal")}
        self.manifest["versions"] = {"python": platform.python_version(), "platform": platform.platform(),
                                     **{name: importlib.metadata.version(name) for name in PACKAGES}}
        self.manifest["code_hashes"] = {
            p.relative_to(APP).as_posix(): sha256(p) for p in sorted(APP.glob("**/*"))
            if p.is_file() and (p.suffix in (".py", ".ps1") or p.name == "requirements.txt")
            and p.relative_to(APP).parts[0] not in ("logs", "output")
        }
        contexts = [
            self.options.template, ROOT / "lection/Лекция 11 ЭА слайды.pdf", ROOT / "Дополнительно.md",
            ROOT / "5/app/ARCHITECTURE.md", ROOT / "5/app/README.md", ROOT / "5/app/logs/HARNESS_LOG.csv",
            ROOT / "6/task/Промт_ЭА_6_оптимизированный.md",
            *(self.options.data.glob("*.pdf")),
        ]
        self.sources = {p: sha256(p) for p in contexts if p.is_file()}
        found = [p for p in self.options.data.rglob("*") if p.is_file() and
                 ("ground_truth" in p.stem.lower() or "ground truth" in p.stem.lower() or "эталон" in p.stem.lower())]
        self.sources.update({p: sha256(p) for p in found})
        quality = {"status": "BLOCKED", "warnings": [], "missing": [], "schema_version": None,
                   "input_directory": str(self.options.data), "external_ground_truth": [str(p) for p in found],
                   "reference": "Независимый табличный эталон Decimal, численные методы, сверка CSV", "source_hashes": {}}
        try:
            quality["missing"] = [name for name in NAMES if not (self.options.data / name).is_file()]
            inputs, hashes = load_project(self.options.data)
            self.sources.update({self.options.data / name: h for name, h in hashes.items()})
            quality["schema_version"] = inputs.schema
            quality["warnings"] = validate_input(inputs)
            if found:
                quality["warnings"].append("Внешний эталон обнаружен. Независимый эталон рассчитан, формат внешнего проверяется отдельно.")
                self.manifest["blockers"].append("Схема внешнего Ground Truth отличается или не задана")
            quality["status"] = "WARNING" if quality["warnings"] else "PASS"
            self.manifest["seed"] = inputs.market.seed if self.options.seed is None else self.options.seed
            quality["units"] = {"currency": "USD", "input": "т лома", "output_price": "USD/т продукта",
                                "time": "год", "chemistry": "Ni, Co, Li→LCE", "rates": "доли"}
            quality["stress_classification"] = "TC-01–04 — намеренные сценарии"
        except Exception as err:
            quality["error"] = str(err)
            raise
        finally:
            quality["source_hashes"] = {str(path): h for path, h in self.sources.items()}
            write_json(self.out / "data_quality.json", quality)
        self.h.record("load", "data_quality", status=quality["status"], source="data_quality.json")
        self.log.info("Sources=%s, schema=%s, seed=%s, WACC=%s, N=%s",
                      list(quality["source_hashes"]), inputs.schema, self.manifest["seed"], inputs.plant.r, inputs.market.samples)
        return inputs

    def calculate(self, inputs):
        result = CalculationService().calculate(inputs, self.manifest["seed"])
        self.log.info("M=%.6f cm=%.6f EBITDA=%.2f NPV=%.2f q_opt=%s",
                      result.cvp.metal_value, result.cvp.cm, result.cvp.ebitda, result.cvp.npv, result.logistics.q_opt)
        for block, error in result.block_errors.items():
            self.manifest["blockers"].append(f"{block}: {error}")
            self.h.record("calculate", block, status="BLOCKED", severity="BLOCKER", error=error)
        return result

    def pytest(self, stage_name, name):
        junit = self.logs / f"{self.run_id}_{stage_name}.xml"
        output = self.logs / f"{self.run_id}_{stage_name}.txt"
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8",
                   EA6_OUTPUT=str(self.out))
        cmd = [sys.executable, "-m", "pytest", str(APP / "tests" / name), "-q", "-p", "no:cacheprovider",
               "--junitxml=" + str(junit), "--basetemp=" + str(self.logs / (self.run_id + "_tmp_" + stage_name))]
        process = subprocess.run(cmd, cwd=ROOT, capture_output=True, encoding="utf-8", errors="replace",
                                 env=env, timeout=55)
        output.write_text(process.stdout + "\n" + process.stderr, encoding="utf-8")
        if not junit.exists():
            raise RuntimeError(f"pytest не сформировал JUnit, см. {output.name}")
        cases = ElementTree.parse(junit).findall(".//testcase")
        counts = {"total": len(cases), "passed": 0, "failed": 0, "skipped": 0}
        for case in cases:
            failed = case.find("./failure")
            if failed is None:
                failed = case.find("./error")
            skipped = case.find("./skipped") is not None
            status = "FAIL" if failed is not None else "NOT_VERIFIED" if skipped else "PASS"
            message = failed.get("message", "") if failed is not None else ""
            counts["failed" if failed is not None else "skipped" if skipped else "passed"] += 1
            self.h.record(stage_name, case.get("name"), status=status, source=junit.name, error=message,
                          traceback_path=output.name if status != "PASS" else "")
        status = "FAIL" if process.returncode or not cases or counts["failed"] else "PARTIAL" if counts["skipped"] else "PASS"
        self.manifest["test_summaries"][stage_name] = dict(counts, status=status, junit=junit.name, output=output.name)
        write_json(self.out / "test_results.json", self.manifest["test_summaries"])
        if status == "FAIL":
            raise RuntimeError(f"pytest обнаружил ошибку, см. {output.name}")
        if status == "PARTIAL":
            self.manifest["blockers"].append(f"{stage_name}: часть тестов пропущена")
        return True

    def verification(self, inputs, result, *, after_export=False):
        if after_export:
            self.verifier.verify_csv(self.out, inputs, result)
        else:
            self.verifier.calculate(inputs, result)
        totals = self.verifier.export(self.out)
        self.manifest["verification"] = totals
        if totals["FAIL"]:
            raise RuntimeError("Независимая сверка обнаружила расхождение, см. Ground_Truth.csv")
        return totals

    def run(self):
        inputs = self.stage("load", self.load)
        result = self.stage("calculate", lambda: self.calculate(inputs), inputs is not None)
        checked = self.stage("verification", lambda: self.verification(inputs, result), result is not None)
        core = self.stage("core_tests", lambda: self.pytest("core_tests", "test_core.py"))
        exported = self.stage("export", lambda: export_results(self.out, inputs, result), result is not None)
        verified = self.stage("csv_verification", lambda: self.verification(inputs, result, after_export=True),
                              exported is not None and checked is not None)
        analysis = self.stage("analysis", lambda: self.analysis(inputs, result), result is not None)
        plots = self.stage("plots", lambda: self.plots(result), exported is not None)
        paths = self.stage("reports", lambda: self.reports(inputs, result, analysis, verified),
                           all(v is not None for v in (analysis, plots, verified, core)))
        reports = self.stage("render", lambda: self.audit(paths, result), paths is not None)
        self.stage("artifact_tests", lambda: self.pytest("artifact_tests", "test_artifacts.py"),
                   reports is not None)
        self.finish()
        self.publish()
        return self.manifest

    def analysis(self, inputs, result):
        structured = AnalysisBuilder().build(inputs, result)
        write_json(self.out / "analysis.json", structured)
        return structured

    def plots(self, result):
        audit = PlotBuilder(self.out).build(result.risk is not None)
        for name, chart in audit.items():
            self.h.record("plots", name, status=chart["status"], source="plot_validation.json")
        if any(x["status"] != "PASS" for x in audit.values()):
            raise RuntimeError("Машинный контроль графиков обнаружил ошибку")
        return audit

    def reports(self, inputs, result, analysis, verified):
        builder = ReportBuilder(self.out, self.options.template, inputs, result, analysis)
        return builder.full(verified), builder.memo()

    def audit(self, paths, result):
        audit = ArtifactAudit(self.out, self.logs, self.h).build(paths, result)
        for key, check in audit.items():
            if check["docx_status"] == "FAIL" or check["pdf_status"] == "FAIL":
                raise RuntimeError(f"{key}: нарушена целостность отчёта или пагинация")
            if check["pdf_status"] != "PASS" or check.get("render_status") != "PASS":
                self.manifest["blockers"].append(f"{key}: рендер документа не подтверждён")
        return audit

    def finish(self):
        m = self.manifest
        m["source_hashes"] = {str(path): h for path, h in self.sources.items()}
        m["source_unchanged"] = all(p.is_file() and sha256(p) == h for p, h in self.sources.items())
        m["git_end"] = {"head": git("rev-parse", "HEAD"), "status": git("status", "--short", "--untracked-files=normal"),
                        "tracked_diff_stat": git("diff", "--stat")}
        git_ok = isinstance(m.get("git_start", {}).get("head"), str) and m["git_end"]["head"] == m["git_start"]["head"]
        self.h.record("manifest", "sources_unchanged", status="PASS" if m["source_unchanged"] else "FAIL", source="SHA-256")
        if not m["source_unchanged"]:
            m["blockers"].append("Изменился исходный файл")
        if not git_ok:
            m["blockers"].append("HEAD не подтверждён")
        if m["stages"].get("render", {}).get("status") == "PASS":
            m["blockers"].append("Визуальный просмотр текущих хэшей ожидает подтверждения")
            self.h.record("artifacts", "visual_review", status="NOT_VERIFIED",
                          source="Отдельное подтверждение текущих хэшей после просмотра")
        fail = not m["source_unchanged"] or any(s["status"] == "FAIL" for s in m["stages"].values())
        m["status"] = "FAIL" if fail else "PARTIAL" if m["blockers"] else "PASS"
        m["finished"] = timestamp()
        m["artifacts"] = {p.relative_to(self.out).as_posix(): sha256(p) for p in sorted(self.out.rglob("*")) if p.is_file()}
        write_json(self.out / "run_manifest.json", m)
        self.log.info("FINISH %s %s", m["status"], m["blockers"])

    def publish(self):
        target = self.options.output
        target.parent.mkdir(parents=True, exist_ok=True)
        previous = self.logs / ("previous_output_" + self.run_id)
        if target.exists():
            if any(target.iterdir()) and not (target / "run_manifest.json").is_file() and target != APP / "output":
                raise ValueError("Заданный --output уже занят и не содержит manifest этого приложения")
            target.rename(previous)
        try:
            self.out.rename(target)
        except OSError:
            if previous.exists() and not target.exists():
                previous.rename(target)
            raise
