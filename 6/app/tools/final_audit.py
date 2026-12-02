"""Закрепляет уже выполненный визуальный просмотр конкретных выходов по SHA-256."""

import argparse
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))

from src.harness import Harness, timestamp
from src.reporting import REPORTS
from src.serialization import sha256, write_json

VISUAL_BLOCKER = "Визуальный просмотр текущих хэшей ожидает подтверждения"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def check_source_hashes(base, entries):
    for name, expected in entries.items():
        path = (base / name).resolve()
        if not path.is_file() or sha256(path) != expected:
            raise ValueError(f"Изменился файл: {name}")


def audit(out, evidence_path):
    manifest_path = out / "run_manifest.json"
    manifest = read(manifest_path)
    evidence = read(evidence_path)
    if evidence["run_id"] != manifest["run_id"] or not evidence.get("reviewer"):
        raise ValueError("Укажите run_id текущего запуска и автора просмотра")
    if manifest["status"] == "FAIL":
        raise ValueError("Расчётный запуск содержит FAIL")
    blockers = [message for message in manifest["blockers"] if message != VISUAL_BLOCKER]
    if blockers:
        raise ValueError("Иные блокеры: " + ", ".join(blockers))
    check_source_hashes(out, manifest["artifacts"])
    check_source_hashes(APP, manifest["code_hashes"])
    check_source_hashes(APP, manifest["source_hashes"])
    plot_path = out / "plot_validation.json"
    report_path = out / "report_validation.json"
    plots, reports = read(plot_path), read(report_path)
    expected = {f"figures/{name}.png": plot["sha256"] for name, plot in plots.items()}
    for name, report in zip(REPORTS, reports.values()):
        if report.get("render_status") != "PASS" or report["pdf_status"] != "PASS":
            raise ValueError("Для документа нет подтверждённого рендера")
        expected[f"{name}.docx"] = report["sha256"]
        expected[f"{name}.pdf"] = report["pdf_sha256"]
        expected.update(report["rendered_pages"])
    observed = evidence["viewed"]
    if set(expected) != set(observed):
        raise ValueError("Свидетельство не совпадает с полным перечнем графиков, документов и страниц")
    for key, value in expected.items():
        if observed[key].get("sha256") != value or not observed[key].get("note"):
            raise ValueError(f"Требуется содержательная отметка просмотра и совпадающий хэш: {key}")

    harness = Harness(APP / "logs", manifest["run_id"])
    for filename in expected:
        harness.record("visual", filename, source=f"SHA-256 {expected[filename]}", corrective_action=observed[filename]["note"])
    for item in (*plots.values(), *reports.values()):
        item["visual_status"] = "PASS"
    write_json(plot_path, plots)
    write_json(report_path, reports)
    for path in (plot_path, report_path):
        manifest["artifacts"][path.name] = sha256(path)
    manifest["blockers"] = []
    manifest["status"] = "PASS"
    manifest["visual_review"] = {"timestamp": timestamp(), "path": str(evidence_path), "sha256": sha256(evidence_path),
                                 "reviewed_files": len(expected), "reviewer": evidence["reviewer"]}
    manifest["stages"]["visual_review"] = {"status": "PASS"}
    write_json(manifest_path, manifest)
    harness.record("visual", "visual_review", status="PASS", source=evidence_path.name,
                   retest_status="FIXED_AND_RETESTED" if evidence.get("retest") else "")
    print(f"PASS · {manifest['run_id']} · {len(expected)} графиков, документов и растров страниц")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=APP / "output")
    parser.add_argument("--evidence", type=Path, required=True)
    args = parser.parse_args()
    out = args.output.resolve()
    if out == APP or not out.is_relative_to(APP):
        parser.error("--output должен находиться внутри 6/app")
    audit(out, args.evidence.resolve())


if __name__ == "__main__":
    main()
