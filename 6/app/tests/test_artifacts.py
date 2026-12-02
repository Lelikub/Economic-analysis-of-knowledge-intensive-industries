import csv
import hashlib
import json
import os
from pathlib import Path

import pytest
from docx import Document
from PIL import Image
from pypdf import PdfReader

from src.artifact_review import compact, report_text
from src.analysis import fmt, mln
from src.reporting import REPORTS

OUT = Path(os.environ.get("EA6_OUTPUT", Path(__file__).resolve().parents[1] / "output"))
pytestmark = pytest.mark.skipif(not (OUT / "metrics.json").is_file(), reason="Сначала выполните pipeline")


def load(name):
    return json.loads((OUT / name).read_text(encoding="utf-8"))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_csv_reference_has_no_failures():
    with (OUT / "Ground_Truth.csv").open(encoding="utf-8", newline="") as file:
        cases = list(csv.DictReader(file))
    assert len(cases) >= 25
    assert all(case["status"] == "PASS" for case in cases)
    assert all(case["source"] and case["inputs"] and case["method"] for case in cases)


def test_scenario_rows_and_toll_perimeter():
    metrics = load("metrics.json")
    if metrics["risk"] is None:
        assert "OU" in metrics["block_errors"]
        return
    with (OUT / "tables/mc_scenarios.csv").open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))
    assert len(rows) == metrics["input"]["market"]["samples"]
    assert len({float(row["ebitda_toll"]) for row in rows}) == 1
    assert all(float(row["price_euler_LCE"]) > 0 for row in rows)


@pytest.mark.parametrize("name", REPORTS)
def test_docx_uses_project_values(name):
    metrics = load("metrics.json")
    doc = Document(OUT / (name + ".docx"))
    assert len(doc.tables) >= 6
    assert sum(p.text.startswith("Рисунок ") for p in doc.paragraphs) == len(doc.inline_shapes)
    cvp = metrics["cvp"]
    claims = [mln(cvp["npv"]), mln(cvp["ebitda"]), fmt(cvp["break_evens"]["cash"]["value"], 0)]
    if risk := metrics["risk"]:
        claims += [mln(risk["toll_npv"]), mln(risk["risks"]["euler"]["cvar"]), fmt(risk["fee_npv"])]
    tokens = compact(report_text(doc))
    assert all(compact(claim) in tokens for claim in claims if claim != "н/д")


def test_plot_integrity_and_source_hashes():
    plots = load("plot_validation.json")
    assert len(plots) == (6 if load("metrics.json")["risk"] else 4)
    for key, item in plots.items():
        assert item["status"] == "PASS"
        path = OUT / "figures" / (key + ".png")
        assert sha(path) == item["sha256"]
        with Image.open(path) as image:
            assert 200 <= image.info["dpi"][0] <= 300
            assert image.size[0] >= 1200
        for source, hash_value in item["source_hashes"].items():
            assert sha(OUT / "tables" / (source + ".csv")) == hash_value


def test_report_audit():
    results = load("report_validation.json")
    for i, (key, name) in enumerate(zip(("full", "memo"), REPORTS)):
        item = results[key]
        assert item["docx_status"] == "PASS" and all(item["metrics_match"].values())
        assert item["sha256"] == sha(OUT / (name + ".docx"))
        assert item["pdf_status"] in ("PASS", "NOT_VERIFIED")
        if item["pdf_status"] == "PASS":
            pdf = OUT / (name + ".pdf")
            assert item["pdf_sha256"] == sha(pdf)
            assert item["pages"] == len(PdfReader(pdf).pages)
            if i:
                assert 4 <= item["pages"] <= 7
            assert item["nonempty_pages"] and item["figure_caption_same_page"]
            assert all(sha(OUT / path) == hash_ for path, hash_ in item["rendered_pages"].items())
