from math import fsum, inf

from ..models import DAYS_PER_YEAR, MUSD, Production


def produce(p, s, supply, freeze_yield=False):
    shortage = any(x.status == "SHORTAGE" for x in supply)
    u = 0.0 if shortage else max(0.0, p.baseline_utilization - p.alpha_u * s.z_gpr)
    yield_rate = max(0.0, p.baseline_yield - p.alpha_y * max(0.0, s.z_gpr - p.z_crit)
                     - fsum(x.yield_penalty for x in supply))
    if freeze_yield:
        yield_rate = p.baseline_yield
    elif s.yield_override is not None:
        yield_rate = s.yield_override
    local = p.local_processing_vc_usd_per_kg * (1 + p.energy_share_of_local_vc * p.beta_energy * s.z_gpr)
    feed = p.nominal_capacity_kg * u
    good = feed * yield_rate
    materials = feed * fsum(x.price for x in supply)
    logistics = feed * fsum(x.freight + x.capital for x in supply)
    duty = feed * fsum(x.duty for x in supply)
    clean = feed * fsum(x.purification for x in supply)
    variable = fsum((materials, logistics, duty, clean, feed * local))
    fixed = p.fixed_opex_musd * MUSD
    grant = p.grant_share_base if s.subsidy_override_pct is None else s.subsidy_override_pct
    depreciation = p.capex_musd * MUSD * (1 - grant) / p.depreciation_years
    cost = fsum((fixed, depreciation, variable))
    reason = "" if good else ("SHORTAGE" if shortage else "ZERO_FEED" if feed == 0 else "ZERO_YIELD")
    stopped = not good
    return Production(u,yield_rate,feed,good,local,materials,logistics,duty,clean,variable,fixed,depreciation,
                      cost,cost/good if good else inf,"STOPPED" if stopped else "OK",reason,
                      fixed/DAYS_PER_YEAR if stopped else 0,depreciation/DAYS_PER_YEAR if stopped else 0,
                      variable/DAYS_PER_YEAR if stopped else 0,cost/DAYS_PER_YEAR if stopped else 0)
