from dataclasses import replace
from math import fsum, isfinite
from statistics import median

from .models import BASELINE_CODE
from .network_model import PhotoresistNetworkModel


class AnalysisBuilder:
    def build(self,data,results):
        t = results.tables
        peak = max((x for x in results.gpr if x["z"] is not None),key=lambda x:x["z"])
        sites = {}
        for p in data.plants:
            rows = [r for r in t["scenario_summary"] if r["site"]==p.code]
            tests = [s.code for s in data.scenarios if s.subsidy_override_pct is not None or s.yield_override is not None]
            operational = [r for r in rows if r["scenario"] not in tests]
            conservative = [r for r in t["procurement_no_proxy"] if r["site"]==p.code and r["scenario"] not in tests]
            sites[p.code] = dict(min_coverage=min(r["coverage"] for r in operational),
                min_profit=min(r["profit"] for r in operational),
                min_conservative_coverage=min(r["coverage"] for r in conservative),
                min_conservative_profit=min(r["profit"] for r in conservative),
                lc_wins=sum(r["rank_lc"]==1 for r in operational),
                profit_wins=sum(r["rank_profit"]==1 for r in operational),
                base=next(r for r in rows if r["scenario"]==BASELINE_CODE))
        primary = max(sites,key=lambda k:(sites[k]["min_conservative_coverage"],sites[k]["min_conservative_profit"]))
        model = PhotoresistNetworkModel(data)
        base = next(s for s in data.scenarios if s.code == BASELINE_CODE)
        strict = replace(base,roo_strict_enforcement=True)
        mode = next(p.local_synthesis_depth for p in data.plants
                    if p.local_synthesis_depth not in data.roo.non_substantial_transformation_modes)
        diagnostic = []
        diversification = []
        for p in data.plants:
            bare, deep = model.run(p,strict), model.run(replace(p,local_synthesis_depth=mode),strict)
            diagnostic.append(dict(site=p.code,landed_delta=bare.landed-deep.landed,
                affected=[dict(market=r.market,share=r.restricted_share,rate=r.tariff_rate,delta=r.roo_delta)
                          for r in bare.markets if r.roo_applied],profit_delta=deep.profit-bare.profit))
        for s in data.scenarios:
            pairs = [model.run(p,s,allow_proxy=False) for p in data.plants]
            a = next(r for r in pairs if r.site==primary)
            present = {r.market:r.weight for r in a.markets if r.landed is not None}
            for b in (r for r in pairs if r.site!=primary):
                other = {r.market:r.weight for r in b.markets if r.landed is not None}
                diversification.append(dict(scenario=s.code,primary=primary,backup=b.site,
                    primary_coverage=a.coverage,coverage_union=fsum((present | other).values()),
                    additional_network_share=fsum(w for m,w in other.items() if m not in present)))
        sensitivity = {}
        for p in data.plants:
            series = [r for r in t["sensitivity"] if r["site"] == p.code]
            values = [r["landed"] for r in series if isfinite(r["landed"])]
            sensitivity[p.code]=dict(first=series[0]["landed"],last=series[-1]["landed"],
                min_lc=min(values,default=None),max_lc=max(values,default=None),
                min_coverage=min(r["coverage"] for r in series),first_profit=series[0]["profit"],
                last_profit=series[-1]["profit"])
        thresholds = []
        for p in data.plants:
            entry = dict(site=p.code,threshold=p.z_crit)
            for key in ("z","z_ddof1","z_inclusive"):
                entry[key] = sum(x[key] is not None and x[key]>p.z_crit for x in results.gpr)
            thresholds.append(entry)
        contrasts = [r for r in t["yield_loss_analysis"] if r["metric"]=="landed_common" and r["full_delta"] is not None]
        worst = max(contrasts,key=lambda r:r["full_delta"],default=None)
        return dict(peak=peak,episodes=len(results.episodes),outliers=sum(r["outlier"] for r in results.gpr),
            median_gpr=median(r["gpr"] for r in results.gpr if r["gpr"] is not None),thresholds=thresholds,
            sites=sites,primary=primary,roo_diagnostic=diagnostic,diversification=diversification,
            sensitivity=sensitivity,worst_purity=worst,
            inversions=[r for r in t["ranking_inversions"] if r["kind"] in {"JUMP","ROOT"}])

def fmt(value, digits=1):
    if value is None:
        return "н/д"
    if not isfinite(value):
        return "∞"
    return f"{value:,.{digits}f}".replace(",","\u202f").replace(".",",").replace("-","−")


def pct(value):
    return fmt(value*100,0)+"%" if value is not None else "н/д"
