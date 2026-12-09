from math import fsum

from ..models import DAYS_PER_YEAR, MarketCost


def deliver(plant, scenario, roo, market, route, production, supply):
    code = market.market_code
    key = f"{plant.code}->{code}"
    bilateral = dict(scenario.tariff_overrides).get(key,route.base_bilateral_tariff)
    subtotal = fsum(x.price for x in supply)
    restricted = fsum(x.price for x in supply if x.origin in roo.restricted_material_origins)
    share = restricted / subtotal if subtotal else None
    threshold = roo.foreign_content_threshold_share
    origin_rate = dict(roo.punitive_origin_tariffs_by_market).get(code)
    fallback = "SURFACE_OK"
    def unavailable(reason):
        return MarketCost(code,market.demand_share,market.market_price_usd_per_kg,"UNSERVED",reason,
                          None,None,None,0,0,0,0,bilateral,bilateral,share,threshold,False,0,None)
    if production.status == "STOPPED":
        return unavailable(production.reason)
    if key in scenario.blocked_corridors_total:
        return unavailable("TOTAL_BLOCK")
    customs = 0 if route.is_domestic else scenario.customs_delay_days
    surface, air = route.sea_or_land_days, route.air_days
    port = route.chokepoint_name
    if surface is not None:
        surface += customs + (0 if route.is_domestic else dict(scenario.detour_days_by_chokepoint).get(port,0))
    if air is not None:
        air += customs
    limit = market.total_shelf_life_days - market.min_remaining_shelf_life_days
    if not route.is_domestic and port in scenario.blocked_chokepoints_sea:
        fallback = "SURFACE_BLOCK"
    elif surface is None:
        fallback = "SURFACE_UNAVAILABLE"
    elif surface > limit:
        fallback = "SHELF_LIFE"
    mode = "SURFACE" if fallback == "SURFACE_OK" else "AIR"
    if mode == "AIR" and (air is None or air > limit):
        return unavailable(f"{fallback}+{'AIR_UNAVAILABLE' if air is None else 'AIR_SHELF_LIFE'}")
    days = surface if mode == "SURFACE" else air
    freight = route.sea_or_land_freight_usd_per_kg if mode == "SURFACE" else route.air_freight_usd_per_kg
    freight *= 1 if route.is_domestic else scenario.freight_mult
    war = scenario.war_risk_insurance_add if mode == "SURFACE" and not route.is_domestic and port != "None" else 0
    insurance = market.market_price_usd_per_kg * (route.base_insurance_rate + war)
    capital = market.market_price_usd_per_kg * plant.wacc_annual * days / DAYS_PER_YEAR
    eligible = (not route.is_domestic and scenario.roo_strict_enforcement and share is not None and share > threshold
                and plant.local_synthesis_depth in roo.non_substantial_transformation_modes)
    applied = eligible and origin_rate is not None
    effective = origin_rate if applied else bilateral
    exworks = production.exworks
    duty = effective * exworks
    reason = fallback + ("+ROO_NO_SPECIAL_RATE" if eligible and origin_rate is None else "")
    return MarketCost(code,market.demand_share,market.market_price_usd_per_kg,mode,reason,
                      days,market.total_shelf_life_days-days,exworks,freight,insurance,duty,capital,bilateral,effective,
                      share,threshold,applied,(effective-bilateral)*exworks,fsum((exworks,freight,insurance,duty,capital)))
