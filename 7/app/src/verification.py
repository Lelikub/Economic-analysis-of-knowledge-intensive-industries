from dataclasses import replace
from datetime import date
from decimal import Decimal
from math import isclose, isfinite
from statistics import mean, pstdev

from .models import BASELINE_CODE, DAYS_PER_YEAR, GPR_WINDOW, MUSD
from .serialization import write_csv

ABS_TOL = 1e-6
REL_TOL = 1e-10


def d(x):
    return Decimal(str(x))


def reference(data, plant, scenario):
    """Independent Decimal cash and material balance, starting from the original records."""
    code = plant.code
    inputs = [r for r in data.supply if r.target_plant == code]
    material = freight = duties = carry = cleanup = penalties = d(0)
    restricted = d(0)
    for x in inputs:
        origin = x.origin_country
        price = d(x.base_price_usd_per_kg_load)
        if origin in scenario.export_ban_origins or (x.export_control_risk_flag and scenario.z_gpr > plant.z_crit):
            choices = [(r.base_price_usd_per_kg_load,r.origin_country) for r in data.supply
                       if r.material_id == x.material_id and r.origin_country != origin and
                       r.origin_country not in scenario.export_ban_origins]
            if not choices:
                return None
            origin = sorted(choices)[0][1]
            price *= d(x.alt_supplier_price_mult)
            cleanup += d(x.alt_purification_usd_per_kg_load)
            penalties += d(x.alt_yield_penalty)
        material += price
        days = d(x.inbound_transit_days)
        f = d(x.inbound_freight_usd_per_kg_load)
        if origin != code:
            f *= d(scenario.freight_mult)
            days += d(scenario.customs_delay_days)
            if x.chokepoint_exposed:
                days += max((d(v) for _,v in scenario.detour_days_by_chokepoint), default=d(0))
            duties += price*d(x.inbound_tariff_base)
        freight += f
        carry += price*days*d(plant.wacc_annual)/DAYS_PER_YEAR
        if origin in data.roo.restricted_material_origins:
            restricted += price
    z = d(scenario.z_gpr)
    feed = max(d(0),d(plant.baseline_utilization)-z*d(plant.alpha_u))*d(plant.nominal_capacity_kg)
    y = (d(scenario.yield_override) if scenario.yield_override is not None else
         max(d(0),d(plant.baseline_yield)-max(d(0),z-d(plant.z_crit))*d(plant.alpha_y)-penalties))
    good = y*feed
    g = plant.grant_share_base if scenario.subsidy_override_pct is None else scenario.subsidy_override_pct
    fixed = d(plant.fixed_opex_musd)*MUSD
    dep = (1-d(g))*d(plant.capex_musd)*MUSD/plant.depreciation_years
    local = d(plant.local_processing_vc_usd_per_kg)
    energy = local*d(plant.energy_share_of_local_vc)
    local += energy*d(plant.beta_energy)*z
    cost = fixed + dep + feed*(local+material+freight+carry+cleanup+duties)
    result = dict(good=good,feed=feed,plant_cost=cost,depreciation=dep,yield_rate=y)
    if not good:
        return dict(result,profit=-cost,coverage=d(0),sold=d(0))
    ew = cost/good
    result.update(exworks=ew)
    weighted_lc = coverage = revenue = delivery = d(0)
    for market in data.markets:
        route = next(r for r in data.routes if r.origin_plant==code and r.market_code==market.market_code)
        key = f"{code}->{market.market_code}"
        if key in scenario.blocked_corridors_total:
            continue
        days, base_freight = route.sea_or_land_days,route.sea_or_land_freight_usd_per_kg
        port = route.chokepoint_name
        cross = code != market.market_code
        customs = scenario.customs_delay_days if cross else 0
        detour = dict(scenario.detour_days_by_chokepoint).get(port,0) if cross else 0
        latest = market.total_shelf_life_days-market.min_remaining_shelf_life_days
        war = d(scenario.war_risk_insurance_add) if cross and port != "None" else d(0)
        if (cross and port in scenario.blocked_chokepoints_sea) or days is None or d(days)+d(customs)+d(detour)>latest:
            days,base_freight = route.air_days,route.air_freight_usd_per_kg
            detour,war = 0,d(0)
        if days is None or d(days)+d(customs)+d(detour)>latest:
            continue
        tau = dict(scenario.tariff_overrides).get(key,route.base_bilateral_tariff)
        if (cross and scenario.roo_strict_enforcement and material and
            restricted > material*d(data.roo.foreign_content_threshold_share) and
            plant.local_synthesis_depth in data.roo.non_substantial_transformation_modes):
            tau = dict(data.roo.punitive_origin_tariffs_by_market).get(market.market_code,tau)
        price,w = d(market.market_price_usd_per_kg),d(market.demand_share)
        transit = d(days)+d(customs)+d(detour)
        shipping = (d(base_freight)*d(scenario.freight_mult if cross else 1) +
                    (d(route.base_insurance_rate)+war)*price + ew*d(tau) +
                    price*d(plant.wacc_annual)*transit/DAYS_PER_YEAR)
        weighted_lc += w*(ew+shipping)
        coverage += w
        revenue += w*good*price
        delivery += w*good*shipping
    return dict(result,landed=weighted_lc/coverage if coverage else None,coverage=coverage,
                sold=good*coverage,delivery=delivery,revenue=revenue,profit=revenue-delivery-cost)


class VerificationService:
    def verify(self, path, data, results, harness):
        rows = []

        def check(key,actual,expected,unit,source):
            expected = float(expected)
            status = "PASS" if isclose(actual,expected,abs_tol=ABS_TOL,rel_tol=REL_TOL) else "FAIL"
            delta = abs(actual-expected)
            row = dict(test_id=key,metric=key.rsplit(":",1)[-1],calculated=actual,reference=expected,
                       abs_delta=delta,rel_delta_pct=delta/abs(expected)*100 if expected else "N/A",
                       tolerance=max(ABS_TOL,REL_TOL*abs(expected)),unit=unit,source=source,status=status)
            rows.append(row)
            harness.append("verification",**row,severity="critical" if status=="FAIL" else "")

        plants,scenarios = {p.code:p for p in data.plants},{s.code:s for s in data.scenarios}
        for r in (*results.scenarios,*results.sensitivity):
            key = f"{r.scenario}:{r.site}:{r.z}"
            source = "Decimal from six inputs and lecture 13"
            p = r.production
            scenario = (replace(scenarios[BASELINE_CODE],z_gpr=r.z)
                        if r.scenario == "Z_GRID" else scenarios[r.scenario])
            ref = reference(data,plants[r.site],scenario)
            fields = dict(feed=p.feed,good=p.good,plant_cost=p.cost,depreciation=p.depreciation,yield_rate=p.yield_rate,
                          exworks=p.exworks,landed=r.landed,coverage=r.coverage,sold=r.sold,delivery=r.delivery,
                          revenue=r.revenue,profit=r.profit)
            units = dict(feed="kg/yr",good="kg/yr",sold="kg/yr",yield_rate="share",coverage="share",
                         exworks="USD/kg",landed="USD/kg")
            if ref is None:
                check(key+":shortage_good",p.good,0,"kg/yr","No admissible alternative")
            else:
                for metric, expected in ref.items():
                    if expected is not None:
                        check(f"{key}:{metric}",fields[metric],expected,units.get(metric,"USD/yr"),source)
                    else:
                        check(f"{key}:{metric}_unavailable",int(not isfinite(fields[metric])),1,"flag",source)
            if r.coverage:
                check(key+":stack",sum(r.cost_groups),r.landed,"USD/kg","Disjoint exhibit cost groups")
            for m in r.markets:
                if m.landed is not None:
                    check(f"{key}:{m.market}:tariff_base",m.duty,p.exworks*m.tariff_rate,"USD/kg","Lecture 13 slide 19")
        by_month = {o.date:o.GPR_global for o in data.gpr}
        for row in results.gpr:
            if row["z"] is None:
                continue
            t = date.fromisoformat(row["date"])
            idx = t.year*12+t.month-1
            prev = [by_month[date(m//12,m%12+1,1)] for m in range(idx-GPR_WINDOW,idx)]
            mu,sigma = mean(prev),pstdev(prev)
            for k,v in (("mean",mu),("sigma",sigma),("z",max(0,(by_month[t]-mu)/sigma))):
                check(f"GPR:{t}:{k}",row[k],v,"index" if k!="z" else "sigma","statistics / preceding 36 months")
        for r in results.tables["yield_loss_analysis"]:
            if r["full_delta"] is not None:
                check(f"purity:{r['scenario']}:{r['site']}:{r['metric']}",r["full_delta"],
                      r["yield_only"]+r["price_only"]+r["interaction"],"metric units","Four-state factorial identity")
        write_csv(path,rows)
        return rows
