import csv
import hashlib
import io
import json
import math
from pathlib import Path

from .models import (
    ChemistrySpec, ELEMENTS, MarketParams, PlantConfig, PRODUCTS, ProjectInputData,
    RegulatoryScenario,
)

NAMES = ("plant_config.json", "chemistry_specs.json", "market_parameters.json", "regulatory_scenarios.csv")
REGULATION_FIELDS = (
    "horizon_year", "regulatory_framework", "collection_target_qmin",
    "lithium_recovery_target", "cobalt_recovery_target", "nickel_recovery_target",
    "co_recycled_content_target", "ni_recycled_content_target", "li_recycled_content_target",
)


def unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Дубликат ключа JSON: {key}")
        result[key] = value
    return result


def reject_constant(value):
    raise ValueError(f"Недопустимая числовая константа: {value}")


def field(obj, key, kind):
    if not isinstance(obj, dict) or key not in obj:
        raise ValueError(f"Отсутствующее поле: {key}")
    value = obj[key]
    if kind is float:
        if type(value) not in (int, float) or not math.isfinite(value):
            raise ValueError(f"{key}: ожидалось конечное число")
        return float(value)
    if type(value) is not kind or (kind is str and not value.strip()):
        raise ValueError(f"{key}: ожидалось {kind.__name__}")
    return value


def parse_plant(data):
    meta = field(data, "project_metadata", dict)
    fin = field(data, "financial_parameters", dict)
    op = field(data, "operational_unit_costs", dict)
    lg = field(data, "logistics_framework", dict)
    if (field(fin, "depreciation_method", str) != "straight_line"
        or field(fin, "salvage_value_usd", float) != 0
        or field(fin, "working_capital_usd", float) != 0
        or not field(lg, "block1_cm_includes_baseline_collection", bool)
        or not field(lg, "block3_fixed_costs_include_capital_annuity", bool)
        or field(lg, "collection_cost_model", str) != "c(q) = c0 / (1 - q)"):
        raise ValueError("Неподдерживаемая конвенция денежных потоков или логистики")
    return PlantConfig(
        field(meta, "facility_name", str), field(meta, "location", str), field(meta, "base_currency", str),
        *(field(fin, k, float) for k in ("capex_usd", "fixed_opex_annual_usd", "nominal_capacity_tpa", "wacc")),
        field(fin, "asset_lifetime_years", int), field(fin, "corporate_tax_rate", float),
        *(field(op, k, float) for k in (
            "variable_process_cost_usd_per_ton", "secondary_scrap_revenue_usd_per_ton",
            "avoided_ghg_emissions_tco2_per_ton", "carbon_price_usd_per_tco2",
            "carbon_monetization_factor", "epr_subsidy_usd_per_ton",
        )),
        *(field(lg, k, float) for k in (
            "c0_base_collection_cost_usd_per_ton", "baseline_adr_transport_usd_per_ton",
            "regional_waste_pool_tpa",
        )),
    )


def parse_chemistry(data, name):
    chem = field(data, name, dict)
    elements = field(chem, "elements", dict)
    if set(elements) != set(ELEMENTS):
        raise ValueError(f"{name}: ожидаются Ni, Co, Li, без повторной конверсии LCE")
    records = [field(elements, metal, dict) for metal in ELEMENTS]
    return ChemistrySpec(name, field(chem, "black_mass_yield_beta", float), *(
        tuple(field(record, key, float) for record in records)
        for key in ("grade_w", "yield_y", "stoichiometric_k")
    ))


def parse_market(data):
    spot = field(data, "baseline_spot_prices_usd", dict)
    commercial = field(data, "commercial_terms", dict)
    perimeter = field(commercial, "tolling_perimeter", dict)
    ou = field(data, "stochastic_ornstein_uhlenbeck", dict)
    parameters = field(ou, "parameters", dict)
    corr = field(ou, "correlation_matrix", dict)
    stress = field(data, "stress_test_conventions", dict)
    labels = field(corr, "labels", list)
    rows = field(corr, "data", list)
    if (tuple(labels) != PRODUCTS or len(rows) != 3
        or any(not isinstance(row, list) or len(row) != 3 for row in rows)):
        raise ValueError("R: требуются оси Ni, Co, LCE и размер 3 × 3")
    matrix = tuple(tuple(field({"R": item}, "R", float) for item in row) for row in rows)
    if field(perimeter, "logistics_borne_by", str) != "customer" or not field(perimeter, "side_revenues_to_plant", bool):
        raise ValueError("Неподдерживаемый периметр толлинга")
    if field(ou, "initial_state", str) != "ln(spot)" or not field(ou, "discretization_scheme", str).startswith("euler_maruyama"):
        raise ValueError("Неподдерживаемая начальная точка или схема OU")
    return MarketParams(
        tuple(field(spot, metal, float) for metal in PRODUCTS),
        field(commercial, "black_mass_payables_alpha", float),
        field(commercial, "tolling_service_fee_usd_per_ton", float),
        field(commercial, "recycled_content_premium", float),
        field(ou, "time_step_dt", float), field(ou, "random_seed", int),
        field(ou, "n_scenarios", int), field(ou, "mc_volume_tpa", float),
        *(tuple(field(field(parameters, metal, dict), key, float) for metal in PRODUCTS)
          for key in ("speed_k", "long_term_log_mean_mu", "volatility_sigma")),
        matrix, field(perimeter, "note", str), field(stress, "TC03_q_fixed", float),
    )


def parse_regulations(text):
    reader = csv.DictReader(io.StringIO(text), strict=True)
    if tuple(reader.fieldnames or ()) != REGULATION_FIELDS:
        raise ValueError("regulatory_scenarios.csv: неверный заголовок или дубликаты колонок")
    records = []
    for row in reader:
        if None in row or any(v is None or not v.strip() for v in row.values()):
            raise ValueError(f"regulatory_scenarios.csv: неполная строка {reader.line_num}")
        records.append(RegulatoryScenario(
            int(row["horizon_year"]), row["regulatory_framework"], float(row["collection_target_qmin"]),
            tuple(float(row[f"{m}_recovery_target"]) for m in ("nickel", "cobalt", "lithium")),
            tuple(float(row[f"{m}_recycled_content_target"]) for m in ("ni", "co", "li")),
        ))
    if not records or len({r.year for r in records}) != len(records):
        raise ValueError("regulatory_scenarios.csv: пустой список или дубликаты лет")
    return tuple(sorted(records, key=lambda x: x.year))


def load_project(directory: Path):
    sources = {}
    for name in NAMES:
        payload = (directory / name).read_bytes()
        sources[name] = (payload.decode("utf-8-sig"), hashlib.sha256(payload).hexdigest())
    plant, chem, market = [
        json.loads(sources[name][0], object_pairs_hook=unique_pairs, parse_constant=reject_constant)
        for name in NAMES[:3]
    ]
    project = ProjectInputData(
        field(plant, "schema_version", str), parse_plant(plant),
        tuple(parse_chemistry(chem, name) for name in ("NMC811", "LFP")),
        parse_market(market), parse_regulations(sources[NAMES[-1]][0]),
    )
    return project, {name: info[1] for name, info in sources.items()}
