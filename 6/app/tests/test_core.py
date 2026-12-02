from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from src.calculators.allocation import AllocationCalculator
from src.calculators.cvp import CVPCalculator
from src.calculators.logistics import LogisticsCalculator
from src.calculators.stochastic import simulate
from src.loaders import load_project
from src.models import ScenarioInput
from src.services import CalculationService
from src.validators import validate_input

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def project():
    p, _ = load_project(ROOT / "data")
    validate_input(p)
    return p


@pytest.fixture(scope="module")
def result(project):
    return CalculationService().calculate(project, 42)


def test_product_balance_and_premia(result):
    c = result.cvp
    assert c.masses[2] == pytest.approx(.44 * .04 * .82 * 5.323)
    assert c.metal_value == pytest.approx(sum(c.revenues))
    assert c.npv < 0 and c.ebitda == pytest.approx(-1_535_720.26032)
    assert not c.break_evens["cash"].feasible
    assert not c.break_evens["npv"].feasible
    assert all(abs(th.residual) < .01 for th in c.thresholds.values())


def test_financial_limits(project):
    base = ScenarioInput(project.plant, project.chemistries[0], project.market)
    c = CVPCalculator(replace(base, plant=replace(base.plant, r=0))).calculate()
    assert c.crf == pytest.approx(1 / base.plant.n)
    assert c.break_evens["full"].value == pytest.approx(c.break_evens["npv"].value)
    full_tax = CVPCalculator(replace(base, plant=replace(base.plant, t=1))).calculate()
    assert full_tax.break_evens["npv"].value is None
    assert full_tax.thresholds["alpha"].value is None


def test_allocation(result):
    for pool in result.allocation.pools:
        assert len(pool.methods) == 3
        assert max(x.profit for x in pool.methods) == pytest.approx(min(x.profit for x in pool.methods))
        assert pool.methods[-1].costs[1] + pool.methods[-1].credits == pytest.approx(pool.value)


def test_kkt(result):
    a, b, _ = result.logistics.regulations
    assert a.volume == 44100 and b.volume == 51100
    assert abs(a.stationarity) < 1e-6
    assert a.lambda_q > 0
    assert b.lambda_q is None and b.expansion_tons == 6100
    assert b.expanded_profit < b.conditional_profit
    assert abs(result.logistics.q_free - result.logistics.q_numeric) < 1e-6


def test_zero_collection(project):
    p = replace(project.plant, c0=0)
    model = LogisticsCalculator(p, 200, .1)
    assert model.free()[0] is None
    assert model.optimum(0, .5) == .5
    with pytest.raises(ValueError, match="q"):
        model.profit(1)


def test_binding_capacity_and_coincident_bounds(project):
    p = replace(project.plant, capacity=35_000)
    model = LogisticsCalculator(p, 2_000, .1)
    regular = replace(project.regulations[0], qmin=.4)
    for case in (regular, replace(regular, qmin=.5)):
        row = model.regulation(case, project.chemistries[0])
        assert row.optimal_q == .5 and row.mu_capacity > 0 and row.lambda_q == 0
        assert row.stationarity == pytest.approx(0, abs=1e-6)
        assert row.complementarity_high == 0
    assert model.regulation(replace(regular, qmin=.5), project.chemistries[0]).finite_difference is None


def test_project_zero_spot_keeps_independent_blocks(project):
    case = replace(project, market=replace(project.market, prices=(0, *project.market.prices[1:])))
    assert validate_input(case)
    result = CalculationService().calculate(case, 42)
    assert not result.risk and "ln(spot)" in result.block_errors["OU"]
    assert result.cvp.revenues[0] == 0 and len(result.logistics.regulations) == 3


def test_mc_reproducible(project, result):
    base = ScenarioInput(project.plant, project.chemistries[0], project.market)
    a = result.risk
    b = simulate(base, result.cvp, 42)
    np.testing.assert_array_equal(a.euler, b.euler)
    assert a.euler.shape == (10000, 3)
    assert not a.euler.flags.writeable
    with pytest.raises(ValueError):
        a.euler.setflags(write=True)
    np.testing.assert_allclose(a.sample_correlation, project.market.correlation, atol=.035)
    assert a.risks["euler"].cvar <= a.risks["euler"].var
    assert a.risks["toll"].sigma == 0


def test_tc01(project, result):
    s = result.stress["TC-01"]
    assert s["cm"] < 0 and s["q_free"] == 0
    assert s["gap_nom"] > 0 and s["gap_q73"] > s["gap_nom"]
    assert s["payable_relief"] > 0 and s["fixed_payables_cm"] < s["cm"]
    assert project.market.prices == (16800, 32500, 12800)


def test_tc02(result):
    s = result.stress["TC-02"]
    assert s["ni_cost"] is None and s["co_cost"] is None
    assert s["subsidy_ebitda"] > s["subsidy_cm"] > 0


def test_tc03(result):
    s = result.stress["TC-03"]
    assert s["delta_formula"] == pytest.approx(s["delta_direct"], abs=.01)
    assert s["delta_direct"] < 0 and s["capacity_gap"] == 6100
    assert s["lambda_full_t"] > s["lambda_cond_t"] and s["m_delta"] == pytest.approx(0, abs=1e-10)


def test_tc04(result):
    s = result.stress["TC-04"]
    assert s["fallback"] == "mass" and s["ou_status"] == "NOT_APPLICABLE"
    assert s["q_free"] == 0 and s["q1_guard"]
    assert s["near_q1_profit"] < 0
    assert s["zero_mass_method"] == "N/A"


@pytest.mark.parametrize("matrix", [
    ((1, .2, 0), (0, 1, 0), (0, 0, 1)),
    ((1, 1, 1), (1, 1, 1), (1, 1, 1)),
    ((2, 0, 0), (0, 2, 0), (0, 0, 2)),
])
def test_bad_correlation(project, matrix):
    with pytest.raises(ValueError, match="R"):
        validate_input(replace(project, market=replace(project.market, correlation=matrix)))


def test_missing_field(tmp_path, project):
    import json
    import shutil

    for f in (ROOT / "data").glob("*"):
        shutil.copyfile(f, tmp_path / f.name)
    f = tmp_path / "plant_config.json"
    data = json.loads(f.read_text(encoding="utf-8"))
    del data["financial_parameters"]["wacc"]
    f.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="wacc"):
        load_project(tmp_path)


def test_all_zero_mass(project):
    chem = replace(project.chemistries[0], beta=0)
    base = ScenarioInput(project.plant, chem, project.market)
    cvp = CVPCalculator(base).calculate()
    alloc = AllocationCalculator(base, cvp).calculate()
    assert alloc.pools[0].methods[1].basis == "N/A"
    assert alloc.pools[0].methods[1].costs_per_kg == (None, None, None)
