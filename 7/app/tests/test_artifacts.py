import csv
import json
import os
from pathlib import Path

import pytest
from docx import Document

OUT = Path(os.environ.get("EA7_ARTIFACTS", Path(__file__).resolve().parents[1]/"output"))


def obj(name):
    return json.loads((OUT/name).read_text(encoding="utf-8"))


def table(name):
    with (OUT/"tables"/f"{name}.csv").open(encoding="utf-8-sig",newline="") as f:
        return list(csv.DictReader(f))


def ready():
    if not (OUT/"metrics.json").is_file():
        pytest.skip("Run the end-to-end EA7 pipeline to generate real artifacts")


def test_scenario_product_and_grid():
    ready()
    m=obj("metrics.json")
    rows=table("scenario_summary")
    assert len({(x["scenario"],x["site"]) for x in rows})==len(rows)==m["scenario_count"]*3
    assert len(table("sensitivity"))==m["sensitivity_count"]==108
    assert sorted({float(x["z"]) for x in table("sensitivity")})==[i/10 for i in range(36)]
    assert len(table("scenario_market_details"))==len(rows)*7


def test_cost_stacks_and_balance():
    ready()
    for r in table("scenario_summary"):
        assert float(r["coverage"])+float(r["loss"])==pytest.approx(1)
        assert float(r["revenue"])-float(r["plant_cost"])-float(r["delivery"])==pytest.approx(float(r["profit"]))
        if r["landed"]!="inf":
            assert sum(float(r[k]) for k in ("materials_inbound","processing_capex","outbound","duties"))==pytest.approx(float(r["landed"]))


def test_reports_use_identical_ranking():
    ready()
    from src.reporting import FULL,MEMO
    docs=[Document(OUT/n) for n in (FULL,MEMO)]
    rankings=[next(t for t in d.tables if t.cell(0,0).text=="Сценарий" and t.cell(0,1).text=="Южная Корея") for d in docs]
    values=[[[c.text for c in r.cells] for r in t.rows] for t in rankings]
    assert values[0]==values[1]
    assert len(values[0])==obj("metrics.json")["scenario_count"]+1
    assert all(r["docx_status"]=="PASS" and r["pdf_status"]!="FAIL" for r in obj("report_validation.json"))


def test_figures_and_reference():
    ready()
    from src.serialization import sha256
    for p in obj("plot_validation.json"):
        assert p["data_status"]=="PASS" and sha256(OUT/"figures"/p["file"])==p["sha256"]
    with (OUT/"Ground_Truth.csv").open(encoding="utf-8-sig",newline="") as f:
        checks=list(csv.DictReader(f))
    assert len(checks)==obj("metrics.json")["checks"]
    assert all(x["status"]=="PASS" for x in checks)


def test_rows_reaggregate_from_market_details():
    ready()
    details=table("scenario_market_details")
    for s in table("scenario_summary"):
        served=[r for r in details if r["scenario"]==s["scenario"] and r["site"]==s["site"] and r["mode"]!="UNSERVED"]
        assert sum(float(r["sales_kg"]) for r in served)==pytest.approx(float(s["sold_kg"]))
        w=sum(float(r["weight"]) for r in served)
        assert w==pytest.approx(float(s["coverage"]))
        if w:
            assert sum(float(r["weight"])*float(r["landed"]) for r in served)/w==pytest.approx(float(s["landed"]))
