from ..models import DAYS_PER_YEAR, SupplyCost


def supply_cost(plant, scenario, row, candidates, allow_proxy=True, freeze_cost=False):
    banned = row.origin_country in scenario.export_ban_origins
    threshold = row.export_control_risk_flag and scenario.z_gpr > plant.z_crit
    trigger = "EXPORT_BAN" if banned else "RISK_THRESHOLD" if threshold else ""
    origin = row.origin_country
    status = "PRIMARY"
    if trigger:
        options = [c for c in candidates if c.origin_country != origin and
                   c.origin_country not in scenario.export_ban_origins]
        if not (options and allow_proxy):
            return SupplyCost(plant.code, row.material_id, origin, None, "SHORTAGE", trigger, 0,
                              0, 0, 0, 0, 0, 0, 0)
        origin = min(options, key=lambda x:(x.base_price_usd_per_kg_load,x.origin_country,x.target_plant)).origin_country
        status = "PROXY_ALTERNATIVE"
    premium = bool(trigger) and not freeze_cost
    cost_origin = row.origin_country if freeze_cost else origin
    cross_border = cost_origin != plant.code
    days = row.inbound_transit_days
    if cross_border:
        days += scenario.customs_delay_days
        if row.chokepoint_exposed:
            days += max(dict(scenario.detour_days_by_chokepoint).values(), default=0)
    price = row.base_price_usd_per_kg_load * (row.alt_supplier_price_mult if premium else 1)
    freight = row.inbound_freight_usd_per_kg_load * (scenario.freight_mult if cross_border else 1)
    duty = price * row.inbound_tariff_base if cross_border else 0
    capital = price * plant.wacc_annual * days / DAYS_PER_YEAR
    purification = row.alt_purification_usd_per_kg_load if premium else 0
    penalty = row.alt_yield_penalty if trigger else 0
    return SupplyCost(plant.code,row.material_id,row.origin_country,origin,status,trigger,days,price,
                      freight,duty,capital,purification,penalty,price+freight+duty+capital+purification)
