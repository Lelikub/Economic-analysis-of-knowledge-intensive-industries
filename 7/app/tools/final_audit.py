import argparse
import json
import sys
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(APP))

from src.harness import Harness, stamp
from src.serialization import sha256, write_json


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def audit(out,evidence_path):
    evidence=read(evidence_path)
    manifest_path=out/"run_manifest.json"
    manifest=read(manifest_path)
    if evidence["run_id"]!=manifest["run_id"] or manifest["status"] in {"BLOCKED","FAIL"}:
        raise ValueError("Visual evidence must refer to a complete current run")
    tracked={r:sha256(out/r) for r in manifest["artifacts"]}
    if tracked!=manifest["artifacts"]:
        raise ValueError("An output file changed since the pipeline")
    for p,digest in manifest["code"].items():
        if sha256(APP/p)!=digest:
            raise ValueError(f"Code changed: {p}")
    for p,digest in manifest["inputs"].items():
        if sha256(Path(manifest["input_dir"])/p)!=digest:
            raise ValueError(f"Input changed: {p}")
    plots_path=out/"plot_validation.json"
    reports_path=out/"report_validation.json"
    plots,reports=read(plots_path),read(reports_path)
    expected={f'figures/{p["file"]}':p["sha256"] for p in plots}
    for r in reports:
        if r["docx_status"]!="PASS" or r["pdf_status"]!="PASS":
            raise ValueError("Reports must have passed structural tests and PDF conversion")
        expected.update({r["file"]:r["docx_sha256"],r["pdf"]:r["pdf_sha256"],**r["renders"]})
    if set(expected)!=set(evidence["items"]):
        raise ValueError("Visual evidence does not cover all graphs and document pages")
    for f,digest in expected.items():
        e=evidence["items"][f]
        if e["sha256"]!=digest or e["status"]!="PASS" or not e["comment"] or tracked.get(f)!=digest:
            raise ValueError(f"Visual evidence did not match {f}")
    for r in (*plots,*reports):
        r.update(visual_status="PASS",visual_evidence=evidence_path.name)
    write_json(plots_path,plots)
    write_json(reports_path,reports)
    write_json(out/"visual_review.json",evidence)
    manifest["stages"].update(plots="PASS",reports="PASS",visual_review="PASS")
    manifest["audited"]=stamp()
    manifest["blockers"]=[b for b in manifest["blockers"] if not b.startswith("Визуальная проверка")]
    manifest["status"]="PARTIAL" if manifest["blockers"] else "PASS"
    for p in (plots_path,reports_path,out/"visual_review.json"):
        manifest["artifacts"][p.name]=sha256(p)
    write_json(manifest_path,manifest)
    h=Harness(APP/"logs",manifest["run_id"])
    h.event("visual_review","final_audit",f"{len(expected)} reviewed artifacts; {manifest['status']}")
    h.append("visual_review","hash_bound_evidence","PASS",calculated=len(expected),reference=len(expected),source=evidence_path.name)
    print(f'{manifest["status"]} | {len(expected)} reviewed artifacts | {manifest["run_id"]}')


if __name__=="__main__":
    cli=argparse.ArgumentParser()
    cli.add_argument("output",type=Path)
    cli.add_argument("evidence",type=Path)
    args=cli.parse_args()
    audit(args.output.resolve(),args.evidence.resolve())
