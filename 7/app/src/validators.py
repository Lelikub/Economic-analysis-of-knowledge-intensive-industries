from dataclasses import fields
from decimal import Decimal
from math import isfinite

from .models import BASELINE_CODE


class DataValidator:
    def check(self, data):
        rows = []

        def check(name, passed, detail="", failure="FAIL"):
            rows.append(dict(check=name, status="PASS" if passed else failure, detail=str(detail)))

        def unique(name, keys):
            check(name, len(set(keys)) == len(keys), f"{len(keys)} rows, {len(set(keys))} unique")

        def rate(value):
            return 0 <= value <= 1

        plants = {p.code for p in data.plants}
        markets = {m.market_code for m in data.markets}
        expected = {(p, m) for p in plants for m in markets}
        corridors = {f"{p}->{m}" for p,m in expected}
        routes = [(r.origin_plant, r.market_code) for r in data.routes]
        check("sites", plants == {"USA", "KOR", "VNM"}, sorted(plants))
        unique("plant_keys", [p.code for p in data.plants])
        unique("market_keys", [m.market_code for m in data.markets])
        unique("route_keys", routes)
        check("route_coverage", set(routes) == expected, f"missing {sorted(expected - set(routes))}; extra {sorted(set(routes) - expected)}")
        unique("supply_keys", [(r.target_plant,r.material_id) for r in data.supply])
        materials = {r.material_id for r in data.supply}
        check("supply_coverage", bool(materials) and {(r.target_plant,r.material_id) for r in data.supply}
              == {(p,m) for p in plants for m in materials}, sorted(materials))
        weights = [m.demand_share for m in data.markets]
        valid_weights = all(isfinite(x) and rate(x) for x in weights)
        weight = sum(map(lambda x: Decimal(str(x)), weights)) if valid_weights else "invalid"
        check("demand_weights", weight == Decimal("1.0"), weight)
        for p in data.plants:
            check(f"site:{p.code}", p.depreciation_years > 0 and
                  all(rate(v) for v in (p.grant_share_base,p.baseline_utilization,p.baseline_yield,p.energy_share_of_local_vc))
                  and all(isfinite(x) and x >= 0 for x in (p.capex_musd,p.fixed_opex_musd,p.nominal_capacity_kg,
                          p.local_processing_vc_usd_per_kg,p.alpha_u,p.alpha_y,p.beta_energy,p.z_crit,p.wacc_annual))
                  and isfinite(p.wgi_political_stability))
        for m in data.markets:
            check(f"market:{m.market_code}", 0 <= m.min_remaining_shelf_life_days <= m.total_shelf_life_days
                  and isfinite(m.market_price_usd_per_kg) and m.market_price_usd_per_kg >= 0)
        for x in data.supply:
            check(f"supply:{x.target_plant}:{x.material_id}",
                  rate(x.alt_yield_penalty) and isfinite(x.alt_supplier_price_mult) and x.alt_supplier_price_mult >= 1
                  and all(isfinite(v) and v >= 0 for v in (x.base_price_usd_per_kg_load,x.inbound_transit_days,
                          x.inbound_freight_usd_per_kg_load,x.inbound_tariff_base,x.alt_purification_usd_per_kg_load)))
        for x in data.routes:
            modes = ((x.sea_or_land_days,x.sea_or_land_freight_usd_per_kg),(x.air_days,x.air_freight_usd_per_kg))
            check(f"route:{x.origin_plant}:{x.market_code}", rate(x.base_insurance_rate) and
                  isfinite(x.base_bilateral_tariff) and x.base_bilateral_tariff >= 0 and
                  x.is_domestic == (x.origin_plant == x.market_code) and
                  all((d is None and f is None) or (d is not None and f is not None and isfinite(d) and isfinite(f)
                      and d >= 0 and f >= 0) for d,f in modes))
        unique("scenario_keys",[s.code for s in data.scenarios])
        by_code = {s.code: s for s in data.scenarios}
        base = by_code.get(BASELINE_CODE)
        check("baseline", base is not None and base.z_gpr == 0 and base.freight_mult == 1
              and base.customs_delay_days == 0 and base.war_risk_insurance_add == 0
              and not any((base.detour_days_by_chokepoint,base.export_ban_origins,base.roo_strict_enforcement,
                           base.blocked_chokepoints_sea,base.blocked_corridors_total,base.tariff_overrides))
              and base.subsidy_override_pct is None and base.yield_override is None)
        ports = {r.chokepoint_name for r in data.routes} - {"None"}
        origins = {r.origin_country for r in data.supply}
        for s in data.scenarios:
            check(f"scenario:{s.code}", all(isfinite(v) and v >= 0 for v in
                  (s.z_gpr,s.customs_delay_days,s.freight_mult,s.war_risk_insurance_add))
                  and s.freight_mult > 0 and s.war_risk_insurance_add + max((r.base_insurance_rate for r in data.routes),default=0) <= 1
                  and all(v is None or rate(v) for v in (s.yield_override,s.subsidy_override_pct))
                  and all(k in corridors and isfinite(v) and v >= 0 for k,v in s.tariff_overrides)
                  and all(k in ports and isfinite(v) and v >= 0 for k,v in s.detour_days_by_chokepoint)
                  and set(s.blocked_corridors_total) <= corridors and set(s.blocked_chokepoints_sea) <= ports
                  and set(s.export_ban_origins) <= origins
                  and all(len(set(a)) == len(a) for a in (s.export_ban_origins,s.blocked_chokepoints_sea,s.blocked_corridors_total)))
        roo = data.roo
        check("roo", rate(roo.foreign_content_threshold_share) and
              len(set(roo.restricted_material_origins)) == len(roo.restricted_material_origins)
              and set(roo.restricted_material_origins) <= origins
              and all(k in markets and isfinite(v) and v >= 0 for k,v in roo.punitive_origin_tariffs_by_market))
        dates = [g.date for g in data.gpr]
        unique("gpr_keys", dates)
        month_keys = [12*d.year+d.month for d in dates]
        check("gpr_dates", bool(dates) and dates == sorted(dates) and all(d.day == 1 for d in dates))
        gaps = [str(dates[i+1]) for i,(a,b) in enumerate(zip(month_keys,month_keys[1:])) if b-a>1]
        check("gpr_month_gaps", not gaps, ", ".join(gaps), "WARNING")
        check("gpr_values", all(isfinite(getattr(g,f.name)) and getattr(g,f.name) >= 0
                                for g in data.gpr for f in fields(g)[1:]))
        return rows
