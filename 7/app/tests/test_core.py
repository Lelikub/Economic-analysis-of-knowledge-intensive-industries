from dataclasses import replace
from datetime import date
from math import isinf

import pytest

@pytest.mark.parametrize("factor", ["baseline_utilization", "baseline_yield"])
def test_a_stopped(case, factor):
    from src.serialization import plain
    data, model = case
    p = replace(data.plants[0], **{factor: 0.0})
    result = model.run(p, data.scenarios[0])
    x = result.production
    assert isinf(x.exworks) and x.status == "STOPPED"
    assert x.loss_day == pytest.approx((x.fixed + x.depreciation + x.variable) / 365)
    assert (x.variable > 0) == (factor == "baseline_yield")
    assert result.coverage == 0 and result.profit == -x.cost
    assert plain(x)["exworks"] == {"value": None, "status": "INFINITE"}


@pytest.mark.parametrize("sea_days, air_days, mode", [(60, 2, "SURFACE"), (61, 2, "AIR"), (61, 61, "UNSERVED")])
def test_b_shelf_life(case, sea_days, air_days, mode):
    from src.calculators.outbound import deliver
    data, model = case
    p, s = data.plants[0], data.scenarios[0]
    route = next(r for r in data.routes if r.origin_plant == p.code and r.market_code == "CHN")
    market = next(m for m in data.markets if m.market_code == route.market_code)
    result = model.run(p, s)
    row = deliver(p, s, data.roo, market, replace(route, sea_or_land_days=sea_days, air_days=air_days),
                  result.production, result.supply)
    assert row.mode == mode
    if mode == "AIR":
        assert row.freight == route.air_freight_usd_per_kg
        assert row.remaining_days == 118
    if mode == "UNSERVED":
        assert row.landed is None


def test_c_roo_and_replacement(case):
    data, model = case
    from src.network_model import PhotoresistNetworkModel
    p = next(p for p in data.plants if p.code == "VNM")
    baseline = data.scenarios[0]
    strict = replace(baseline, roo_strict_enforcement=True)
    def usa(res):
        return next(r for r in res.markets if r.market == "USA")
    before, after = usa(model.run(p, baseline)), usa(model.run(p, strict))
    assert before.tariff_rate == 0 and after.tariff_rate == 0.5 and after.roo_applied
    assert after.duty == pytest.approx(after.exworks * 0.5)
    equal = replace(data, roo=replace(data.roo, foreign_content_threshold_share=after.restricted_share))
    assert not usa(PhotoresistNetworkModel(equal).run(p, strict)).roo_applied
    replacement = model.run(p, replace(strict, export_ban_origins=("CHN",)))
    assert usa(replacement).restricted_share == 0 and not usa(replacement).roo_applied
    assert all(r.origin != "CHN" for r in replacement.supply)
    assert model.run(p, replace(strict, export_ban_origins=("CHN",)), allow_proxy=False).production.status == "STOPPED"


def test_d_full_grant(case):
    data, model = case
    p, s = data.plants[0], data.scenarios[0]
    base = model.run(p, s).production
    grant = model.run(p, replace(s, subsidy_override_pct=1.0)).production
    assert grant.depreciation == 0 and grant.fixed == base.fixed > 0
    assert grant.exworks > grant.fixed / grant.good
    assert base.exworks - grant.exworks == pytest.approx(base.depreciation / grant.good)


def test_gpr_causal_windows():
    from src.calculators.gpr import calibrate
    from src.models import GPRObservation
    obs = tuple(GPRObservation(date(2019+i//12, 1+i%12, 1), 10.0 if i < 36 else 20.0, 0, 0, 0) for i in range(38))
    rows, _ = calibrate(obs, {"X": 1.0})
    assert rows[35]["status"] == "INCOMPLETE"
    assert rows[36]["status"] == "ZERO_VARIANCE" and rows[36]["z"] is None
    assert rows[37]["z"] is not None
    _, ep = calibrate(obs[:37] + (replace(obs[37], date=date(2022, 3, 1)),), {"X": 1.0})
    assert ep == []


def test_repeatability_and_order(case):
    from src.network_model import PhotoresistNetworkModel
    data, model = case
    p, s = data.plants[-1], data.scenarios[0]
    base = model.run(p, s)
    for scenario in data.scenarios:
        model.run(p, scenario)
    other = replace(data, supply=data.supply[::-1], routes=data.routes[::-1], markets=data.markets[::-1])
    assert base == model.run(p, s) == PhotoresistNetworkModel(other).run(p, s)


def test_unit_yield_and_utilization(case):
    data, model = case
    p = replace(data.plants[0], baseline_utilization=1, baseline_yield=1)
    result = model.run(p, data.scenarios[0])
    assert result.production.good == result.production.feed == p.nominal_capacity_kg
    assert result.coverage == pytest.approx(1)


def test_zero_weight_and_blocked_market(case):
    from src.network_model import PhotoresistNetworkModel
    data, _ = case
    p = data.plants[0]
    s = replace(data.scenarios[0], blocked_corridors_total=(f"{p.code}->CHN",))
    markets = tuple(replace(m, demand_share=1.0 if m.market_code == "CHN" else 0.0) for m in data.markets)
    r = PhotoresistNetworkModel(replace(data, markets=markets)).run(p, s)
    assert r.coverage == 0 and r.sold == 0 and isinf(r.landed)


def test_wrong_weights_duplicate_and_missing_route(case):
    from src.validators import DataValidator
    data, _ = case
    bad = replace(data, markets=(replace(data.markets[0], demand_share=0), *data.markets[1:]),
                  routes=(*data.routes[1:], data.routes[-1]))
    failed = {x["check"] for x in DataValidator().check(bad) if x["status"] == "FAIL"}
    assert {"demand_weights", "route_coverage", "route_keys"} <= failed


def test_invalid_schema(tmp_path):
    from src.loaders import InputLoader
    (tmp_path / "geopolitics_scenarios.json").write_text('{"scenarios": {}, "rules_of_origin_config": {}}',encoding="utf-8")
    (tmp_path / "jurisdictions.json").write_text("{}",encoding="utf-8")
    (tmp_path / "demand_markets.csv").write_text("market_code,market_name_ru,demand_share,market_price_usd_per_kg,"
                                               "total_shelf_life_days,min_remaining_shelf_life_days\n",encoding="utf-8")
    (tmp_path / "inbound_supply.csv").write_text("target_plant,material_id,material_name_ru,origin_country,"
        "base_price_usd_per_kg_load,inbound_transit_days,inbound_freight_usd_per_kg_load,inbound_tariff_base,"
        "chokepoint_exposed,export_control_risk_flag,alt_supplier_price_mult,alt_purification_usd_per_kg_load,"
        "alt_yield_penalty\n",encoding="utf-8")
    (tmp_path / "logistics_matrix.csv").write_text("wrong_header\n1\n", encoding="utf-8")
    with pytest.raises(ValueError, match="schema"):
        InputLoader().read(tmp_path)


def test_inversions():
    from src.services import find_pair_events
    grid = (0., 1., 2., 3.)
    roots = find_pair_events(grid, lambda z: (z - 0.5, ()), ())
    assert [r["kind"] for r in roots].count("ROOT") == 1
    assert next(r["z"] for r in roots if r["kind"] == "ROOT") == pytest.approx(0.5)
    jumps = find_pair_events(grid, lambda z: (-1, ("low",)) if z <= 1 else (1, ("high",)), (1.,))
    jump = next(r for r in jumps if r["kind"] == "JUMP")
    assert jump["z"] == 1 and jump["left_difference"] == -1 and jump["right_difference"] == 1
    assert not any(r["kind"] == "ROOT" for r in jumps)
    assert any(r["kind"] == "TOUCH" for r in find_pair_events(grid, lambda z: ((z-1)**2, ()), ()))
