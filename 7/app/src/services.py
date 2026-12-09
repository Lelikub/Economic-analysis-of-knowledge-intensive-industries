from dataclasses import asdict, replace
from itertools import combinations
from math import fsum, inf, isfinite, nextafter

from scipy.optimize import brentq

from .calculators.gpr import calibrate
from .models import BASELINE_CODE, DAYS_PER_YEAR, GRID_TENTHS, ProjectResults, RANK_TOL
from .network_model import PhotoresistNetworkModel


def find_pair_events(grid, evaluate, thresholds):
    def sign(value):
        return 0 if abs(value) <= RANK_TOL else (1 if value > 0 else -1)

    def event(kind, a=None, b=None, z=None, left=None, right=None, residual=None):
        return dict(kind=kind,z_left=a,z_right=b,z=z,left_difference=left,
                    right_difference=right,residual=residual)

    events = []
    boundaries = {t for t in thresholds if grid[0] <= t < grid[-1]}
    right_sides = {nextafter(t, inf) for t in boundaries}
    xs = sorted(set(grid) | boundaries | right_sides)
    observations = [evaluate(x) for x in xs]
    for i,(a,b) in enumerate(zip(xs,xs[1:])):
        va, sa = observations[i]
        vb, sb = observations[i+1]
        if va is None or vb is None:
            events.append(event("UNAVAILABLE",a,b,left=va,right=vb))
            continue
        if sa != sb:
            if sign(va)*sign(vb) < 0:
                known = a if a in boundaries and b == nextafter(a, inf) else None
                events.append(event("JUMP",a,b,z=known,left=va,right=vb))
            elif sign(va) != sign(vb):
                known = a if a in boundaries and b == nextafter(a, inf) else None
                events.append(event("DISCRETE_TIE_CHANGE",a,b,z=known,left=va,right=vb))
            continue
        if sign(va)*sign(vb) < 0:
            try:
                root = brentq(lambda z:evaluate(z)[0],a,b,xtol=1e-13)
                value, state = evaluate(root)
                verified = abs(value) <= RANK_TOL and state == sa
                events.append(event("ROOT" if verified else "UNRESOLVED",a,b,root,va,vb,value))
            except (TypeError, ValueError):
                events.append(event("UNRESOLVED",a,b,left=va,right=vb))
    equal = [v is not None and sign(v)==0 for v,_ in observations]
    i = 0
    while i < len(xs):
        if not equal[i]:
            i += 1
            continue
        start = i
        while i+1 < len(xs) and equal[i+1]:
            i += 1
        left = observations[start-1][0] if start else None
        right = observations[i+1][0] if i+1 < len(xs) else None
        if i > start:
            events.append(event("TIE_RANGE",xs[start],xs[i],left=left,right=right))
        elif left is not None and right is not None:
            states = [observations[j][1] for j in (start-1,start,start+1)]
            kind = ("DISCRETE_EQUALITY" if len(set(states)) > 1 else "ROOT" if sign(left)*sign(right)<0 else "TOUCH")
            events.append(event(kind,xs[start-1],xs[start+1],xs[start],left,right,observations[start][0]))
        else:
            events.append(event("EDGE_EQUALITY",xs[start],xs[i],xs[i],left,right,observations[i][0]))
        i += 1
    if not any(r["kind"] in {"ROOT","JUMP","UNRESOLVED"} for r in events):
        events.append(event("NO_INVERSION",xs[0],xs[-1]))
    return events


def common_landed(results):
    markets = [{m.market:m for m in r.markets if m.landed is not None and m.weight} for r in results]
    common = set.intersection(*(set(m) for m in markets))
    coverage = fsum(markets[0][m].weight for m in sorted(common))
    return coverage, [fsum(ms[m].weight*ms[m].landed for m in sorted(common))/coverage
                      if coverage else None for ms in markets]


def summary(r):
    p = r.production
    return dict(scenario=r.scenario,site=r.site,z=r.z,u=p.utilization,y=p.yield_rate,feed_kg=p.feed,good_kg=p.good,
                status=p.status,reason=p.reason,exworks=p.exworks,landed=r.landed,coverage=r.coverage,loss=r.loss,
                sold_kg=r.sold,revenue=r.revenue,plant_cost=p.cost,delivery=r.delivery,profit=r.profit,
                alternatives=sum(x.status == "PROXY_ALTERNATIVE" for x in r.supply),
                air=sum(x.mode == "AIR" for x in r.markets),roo=sum(x.roo_applied for x in r.markets),
                shutdown_fixed_per_day=p.cash_fixed_day,shutdown_depr_per_day=p.depreciation_day,
                shutdown_variable_per_day=p.variable_loss_day,shutdown_total_per_day=p.loss_day,
                unavailable_markets=";".join(f"{m.market}:{m.reason}" for m in r.markets if m.landed is None),
                switched_materials=";".join(f"{x.material}:{x.original_origin}->{x.origin}({x.trigger})"
                                            for x in r.supply if x.trigger),
                **dict(zip(("materials_inbound","processing_capex","outbound","duties"),
                           r.cost_groups or (None,)*4)))


def ranks(results, key, reverse=False):
    candidates = [(r.site,getattr(r,key)) for r in results if isfinite(getattr(r,key))]
    return {site:1+sum(v > value+RANK_TOL if reverse else v < value-RANK_TOL for _,v in candidates)
            for site,value in candidates}


class CalculationService:
    def calculate_base(self, data):
        model = PhotoresistNetworkModel(data)
        s = next(s for s in data.scenarios if s.code == BASELINE_CODE)
        return tuple(model.run(p,s) for p in data.plants)

    def calculate(self, data):
        model = PhotoresistNetworkModel(data)
        base_s = next(s for s in data.scenarios if s.code == BASELINE_CODE)
        base = self.calculate_base(data)
        baseline = {r.site:r for r in base}
        scenarios = [model.run(p,s) for s in data.scenarios for p in data.plants]
        grid = tuple(i/10 for i in range(GRID_TENTHS+1))
        by_site = {p.code:p for p in data.plants}
        cache = {}

        def at(z,site):
            if (z,site) not in cache:
                cache[z,site] = model.run(by_site[site],replace(base_s,code="Z_GRID",z_gpr=z))
            return cache[z,site]

        sensitivity = tuple(at(z,p.code) for z in grid for p in data.plants)
        inversions = []
        for a,b in combinations(by_site,2):
            for key in ("landed","profit","coverage","common_landed"):
                def evaluate(z):
                    lhs,rhs = at(z,a),at(z,b)
                    state = tuple((tuple((x.status,x.origin) for x in r.supply),
                                   tuple((m.mode,m.roo_applied) for m in r.markets),r.production.status) for r in (lhs,rhs))
                    v,w = common_landed([lhs,rhs])[1] if key=="common_landed" else (getattr(lhs,key),getattr(rhs,key))
                    return (v-w if v is not None and w is not None and isfinite(v) and isfinite(w) else None,state)
                events = find_pair_events(grid,evaluate,(by_site[a].z_crit,by_site[b].z_crit))
                for row in events:
                    common,_ = common_landed([at(row["z"],a),at(row["z"],b)]) if row["z"] is not None else (None,None)
                    inversions.append(dict(site_a=a,site_b=b,metric=key,common_coverage_at_event=common,**row))

        gpr, episodes = calibrate(data.gpr,{p.code:p.z_crit for p in data.plants})
        tables = {
            "gpr_calibration": gpr,
            "gpr_episodes": episodes,
            "scenario_summary": [],
            "scenario_market_details": [],
            "scenario_supply_details": [],
            "sensitivity": [summary(r) for r in sensitivity],
            "ranking_inversions": inversions,
            "yield_loss_analysis": [],
            "yield_counterfactuals": [],
            "procurement_no_proxy": [],
            "comparable_markets": [],
            "scenario_production": [],
        }
        for s in data.scenarios:
            batch = [r for r in scenarios if r.scenario == s.code]
            lc, profit, coverage = (ranks(batch,metric,reverse) for metric,reverse in
                                    (("landed",False),("profit",True),("coverage",True)))
            for a,b in combinations(batch,2):
                cv,(x,y) = common_landed([a,b])
                tables["comparable_markets"].append(dict(scenario=s.code,site_a=a.site,site_b=b.site,coverage=cv,
                                                         landed_a=x,landed_b=y))
            for r in batch:
                b = baseline[r.site]
                p = by_site[r.site]
                delta_landed = r.landed-b.landed if isfinite(r.landed) and isfinite(b.landed) else None
                cv,(x,y) = common_landed([b,r])
                local = next((m for m in r.markets if m.market==r.site and m.landed is not None),None)
                row = summary(r)
                row.update(rank_lc=lc.get(r.site),rank_profit=profit[r.site],rank_coverage=coverage[r.site],
                           rank_lc_status="UNAVAILABLE" if r.site not in lc else
                           "TIE" if list(lc.values()).count(lc[r.site])>1 else "RANKED",
                           rank_profit_tie=list(profit.values()).count(profit[r.site])>1,
                           rank_coverage_tie=list(coverage.values()).count(coverage[r.site])>1,
                           delta_landed=delta_landed,delta_profit=r.profit-b.profit,delta_coverage=r.coverage-b.coverage,
                           baseline_common_coverage=cv,delta_landed_common=y-x if cv else None,
                           local_weight=local.weight if local else None,local_sales_kg=r.production.good*local.weight if local else 0,
                           lost_profit_vs_base_per_day=(b.profit-r.profit)/DAYS_PER_YEAR if r.production.status=="STOPPED" else None)
                tables["scenario_summary"].append(row)
                tables["scenario_production"].append(dict(scenario=r.scenario,site=r.site,**asdict(r.production)))
                tables["scenario_market_details"].extend(dict(scenario=r.scenario,site=r.site,**asdict(m),
                                                               sales_kg=r.production.good*m.weight if m.landed is not None else 0)
                                                         for m in r.markets)
                tables["scenario_supply_details"].extend(dict(scenario=r.scenario,**asdict(m)) for m in r.supply)
                conservative = model.run(p,s,allow_proxy=False)
                tables["procurement_no_proxy"].append(summary(conservative))
                if r.production.status=="OK":
                    self.yield_effect(model,p,s,r,tables)
        return ProjectResults(base,tuple(scenarios),sensitivity,tuple(gpr),tuple(episodes),tables)

    @staticmethod
    def yield_effect(model,p,s,full,tables):
        neutral = replace(s,yield_override=None)
        runs = {
            "NEITHER": model.run(p,neutral,freeze_yield=True,freeze_cost=True),
            "YIELD_ONLY": model.run(p,s,freeze_cost=True),
            "PRICE_ONLY": model.run(p,neutral,freeze_yield=True),
            "FULL": full,
            "IDEAL_YIELD": model.run(p,replace(s,yield_override=1.0)),
        }
        coverage, values = common_landed(list(runs.values()))
        rows = {}
        for (key,r),lc in zip(runs.items(),values):
            row = dict(exworks=r.production.exworks,landed_common=lc,good_kg=r.production.good,
                       profit=r.profit,coverage=r.coverage)
            rows[key] = row
            tables["yield_counterfactuals"].append(dict(scenario=s.code,site=p.code,state=key,
                                                        common_coverage=coverage,**row))
        for metric in rows["FULL"]:
            b,y,c,f,i = (rows[k][metric] for k in runs)
            if b is None or not isfinite(b) or any(v is None or not isfinite(v) for v in (y,c,f,i)):
                values = (None,)*5
            else:
                values = (y-b,c-b,f-b,f-y-c+b,i-f)
            tables["yield_loss_analysis"].append(dict(scenario=s.code,site=p.code,metric=metric,common_coverage=coverage,
                yield_only=values[0],price_only=values[1],full_delta=values[2],interaction=values[3],ideal_vs_full=values[4]))
