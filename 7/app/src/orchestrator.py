import importlib.metadata
import os
import shutil
import subprocess
import sys
import uuid
from datetime import datetime
from pathlib import Path

from .analysis import AnalysisBuilder, fmt
from .artifact_review import ArtifactAudit
from .harness import Harness, junit, stamp
from .loaders import InputLoader
from .plotting import PlotBuilder
from .reporting import ReportBuilder
from .serialization import sha256, write_csv, write_json
from .services import CalculationService
from .validators import DataValidator
from .verification import VerificationService

APP = Path(__file__).resolve().parents[1]
ROOT = APP.parents[1]
LOGS = APP/"logs"
SOURCE_LIMITS = [
    "Условные альтернативные поставщики и входящие плечи. Фактическая квалификация и доступность не установлены.",
    "Абсолютный спрос, массовая рецептура и затраты на меры отсутствуют. Оптимум локального спроса и запасов недоступен.",
]


class Orchestrator:
    def tests(self,run_id,slug,filename,artifact_path=None):
        output = LOGS/f"{run_id}_{slug}.txt"
        xml = LOGS/f"{run_id}_{slug}.xml"
        env = dict(os.environ,PYTHONIOENCODING="utf-8")
        if artifact_path:
            env["EA7_ARTIFACTS"]=str(artifact_path)
        cmd=[sys.executable,"-m","pytest",str(APP/"tests"/filename),"-q","-p","no:cacheprovider",
             f"--junitxml={xml}",f"--basetemp={LOGS/(run_id+'_'+slug+'_tmp')}"]
        r=subprocess.run(cmd,cwd=ROOT,env=env,capture_output=True,timeout=80)
        output.write_bytes(r.stdout+b"\n--- stderr ---\n"+r.stderr)
        return xml,dict(junit(xml),exit_code=r.returncode,stdout_stderr=output.name,junit=xml.name)

    def run(self,data_dir,template,output,strict):
        run_id = datetime.now().astimezone().strftime("%Y%m%dT%H%M%S")+"_"+uuid.uuid4().hex[:8]
        h=Harness(LOGS,run_id)
        h.event("start","orchestrator",f"data={data_dir} template={template} output={output} strict={strict}")
        if output.exists() and (not output.is_dir() or
                (any(output.iterdir()) and not (output/"run_manifest.json").is_file())):
            msg=f"Каталог вывода содержит посторонние файлы: {output}"
            h.append("start","output_destination","BLOCKED",error=msg)
            return dict(run_id=run_id,status="BLOCKED",output=str(output),blockers=[msg])
        output.parent.mkdir(exist_ok=True,parents=True)
        staging=output.parent/f".{output.name}_{run_id}"
        staging.mkdir()
        git=subprocess.run(["git","rev-parse","HEAD"],cwd=ROOT,capture_output=True,text=True,check=False) if shutil.which("git") else None
        manifest=dict(run_id=run_id,started=stamp(),commit=git.stdout.strip() if git and git.returncode==0 else None,
                      parameters=dict(data=data_dir,template=template,output=output,strict=strict),
                      python=sys.version,versions={p:importlib.metadata.version(p) for p in
                          ("numpy","pandas","scipy","pytest","python-docx","matplotlib","pypdf","pillow")},
                      inputs={},stages={},blockers=[],limitations=SOURCE_LIMITS,output=str(output))
        stage="inputs"
        loader=InputLoader()
        audit_template = Path(template).resolve() if template is not None else None
        references=(*sorted((APP.parent/"data").glob("*.pdf")), *sorted((ROOT/"lection").glob("*13*.pdf")),
                    APP.parent/"task"/"Promt_7.md", ROOT/"Дополнительно.md")
        manifest["references"]={p.relative_to(ROOT).as_posix():sha256(p) for p in references if p.is_file()}
        try:
            folder,hashes=loader.paths(data_dir)
            manifest.update(input_dir=folder,inputs=hashes)
            d=loader.read(folder)
            quality=DataValidator().check(d)
            write_json(staging/"data_quality.json",quality)
            write_csv(staging/"data_quality.csv",quality)
            counts={name:len(getattr(d,name)) for name in ("plants","markets","supply","routes","scenarios","gpr")}
            h.event(stage,"validation",f"{counts}; SHA256 {hashes}")
            for r in quality:
                h.append(stage,r["check"],r["status"],metric=r["detail"])
            if any(r["status"]=="FAIL" for r in quality):
                raise ValueError("Invalid input data, see data_quality.csv")
            manifest["stages"][stage]="PASS"
            stage="baseline"
            service=CalculationService()
            base=service.calculate_base(d)
            h.event(stage,"network",str([(r.site,r.coverage,r.landed) for r in base]))
            manifest["stages"][stage]="PASS"
            stage="core_tests"
            xml,tests=self.tests(run_id,"core","test_core.py")
            h.tests(stage,xml)
            write_json(staging/"test_results.json",{"core":tests})
            if tests["exit_code"] or tests["skipped"]:
                raise RuntimeError(f"Core pytest returned {tests}")
            manifest["stages"][stage]="PASS"
            stage="calculation"
            results=service.calculate(d)
            manifest["stages"][stage]="PASS"
            for row in results.tables["scenario_summary"]:
                h.event(stage,"network",f"{row['scenario']} {row['site']} {row['status']} {row['switched_materials']} "
                         f"air={row['air']} roo={row['roo']} unserved={row['unavailable_markets']}")
            stage="verification"
            refs=VerificationService().verify(staging/"Ground_Truth.csv",d,results,h)
            if any(r["status"]=="FAIL" for r in refs):
                raise ArithmeticError("Independent verification failed")
            manifest["stages"][stage]="PASS"
            stage="exports"
            (staging/"tables").mkdir()
            for name,rows in results.tables.items():
                write_csv(staging/"tables"/f"{name}.csv",rows)
            a=AnalysisBuilder().build(d,results)
            write_json(staging/"analysis.json",a)
            write_csv(staging/"tables"/"diversification.csv",a["diversification"])
            write_json(staging/"metrics.json",dict(run_id=run_id,scenario_count=len(d.scenarios),site_count=len(d.plants),
                sensitivity_count=len(results.sensitivity),checks=len(refs),baseline=base,scenarios=results.scenarios,
                limited_by=SOURCE_LIMITS))
            manifest["stages"][stage]="PASS"
            stage="plots"
            images,plot_validation=PlotBuilder().build(staging,results,a)
            write_json(staging/"plot_validation.json",plot_validation)
            h.event(stage,"plotting",", ".join(images))
            if any(x["data_status"]!="PASS" for x in plot_validation):
                raise RuntimeError("Plot validation failed")
            manifest["stages"][stage]="NOT_VERIFIED"
            stage="reports"
            if audit_template is None or not audit_template.is_file():
                raise FileNotFoundError("DOCX template absent")
            manifest["template_sha256"]=sha256(audit_template)
            builder=ReportBuilder(audit_template,d,results,a,images,refs,tests)
            paths=builder.build(staging)
            tokens=[fmt(r.landed) for r in base]
            if a["worst_purity"]:
                tokens.append(fmt(a["worst_purity"]["full_delta"]))
            reports=ArtifactAudit(staging,LOGS,h).inspect(paths,len(images),tokens)
            write_json(staging/"report_validation.json",reports)
            manifest["stages"][stage]="NOT_VERIFIED"
            if any(x["docx_status"]!="PASS" or x["pdf_status"]=="FAIL" for x in reports):
                raise RuntimeError("Report validation failed")
            stage="artifact_tests"
            xml,extra=self.tests(run_id,"artifact","test_artifacts.py",staging)
            h.tests(stage,xml)
            write_json(staging/"test_results.json",dict(core=tests,artifacts=extra))
            if extra["exit_code"] or extra["skipped"]:
                raise RuntimeError(f"Artifact pytest returned {extra}")
            manifest["stages"][stage]="PASS"
            stage="integrity"
            references_unchanged=all(sha256(ROOT/name)==digest for name,digest in manifest["references"].items())
            if (hashes!={name:sha256(folder/name) for name in hashes}
                    or manifest["template_sha256"]!=sha256(audit_template) or not references_unchanged):
                raise RuntimeError("Input file content changed")
            manifest["stages"][stage]="PASS"
            manifest["status"]="PARTIAL"
            manifest["blockers"]=[*SOURCE_LIMITS,"Визуальная проверка текущих PNG и страниц PDF ожидается."]
            if any(x["pdf_status"]=="PDF_NOT_GENERATED" for x in reports):
                manifest["blockers"].append("PDF не сформирован. Конвертер недоступен или завершился ошибкой.")
        except Exception as error:
            h.failure(stage,"orchestrator",error)
            manifest["status"]="BLOCKED" if isinstance(error,FileNotFoundError) else "FAIL"
            manifest["stages"][stage]=manifest["status"]
            manifest["blockers"].append(f"{stage}: {error}")
        manifest["finished"]=stamp()
        manifest["code"]={p.relative_to(APP).as_posix():sha256(p) for p in sorted(APP.rglob("*"))
                          if p.is_file() and p.suffix in {".py",".ps1"} and
                          p.relative_to(APP).parts[0] in {"src","tests","tools","main.py"}}
        good=(staging/"report_validation.json").is_file() and manifest["status"]=="PARTIAL"
        if not good and output.exists():
            actual=LOGS/f"rejected_{run_id}"
        else:
            actual=output
            if output.exists():
                archive=LOGS if output.parent==APP else output.parent
                output.rename(archive/f"previous_{output.name}_{run_id}")
        manifest["output"]=str(actual)
        manifest["artifacts"]={p.relative_to(staging).as_posix():sha256(p) for p in sorted(staging.rglob("*")) if p.is_file()}
        write_json(staging/"run_manifest.json",manifest)
        staging.rename(actual)
        h.event("finish","orchestrator",f"{manifest['status']} | {actual}")
        return manifest
