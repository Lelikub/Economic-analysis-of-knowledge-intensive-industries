from dataclasses import dataclass
from datetime import date

DAYS_PER_YEAR = 365
MUSD = 1_000_000
GPR_WINDOW = 36
GRID_TENTHS = 35
RANK_TOL = 1e-8
BASELINE_CODE = "1_baseline"


@dataclass(frozen=True)
class Jurisdiction:
    code: str
    country_name_ru: str
    site_cluster: str
    capex_musd: float
    grant_share_base: float
    depreciation_years: int
    fixed_opex_musd: float
    nominal_capacity_kg: float
    baseline_utilization: float
    baseline_yield: float
    local_processing_vc_usd_per_kg: float
    energy_share_of_local_vc: float
    alpha_u: float
    alpha_y: float
    beta_energy: float
    z_crit: float
    wacc_annual: float
    local_synthesis_depth: str
    wgi_political_stability: float


@dataclass(frozen=True)
class DemandMarket:
    market_code: str
    market_name_ru: str
    demand_share: float
    market_price_usd_per_kg: float
    total_shelf_life_days: int
    min_remaining_shelf_life_days: int


@dataclass(frozen=True)
class SupplyRecord:
    target_plant: str
    material_id: str
    material_name_ru: str
    origin_country: str
    base_price_usd_per_kg_load: float
    inbound_transit_days: float
    inbound_freight_usd_per_kg_load: float
    inbound_tariff_base: float
    chokepoint_exposed: bool
    export_control_risk_flag: bool
    alt_supplier_price_mult: float
    alt_purification_usd_per_kg_load: float
    alt_yield_penalty: float


@dataclass(frozen=True)
class LogisticsRoute:
    origin_plant: str
    market_code: str
    is_domestic: bool
    sea_or_land_days: float | None
    sea_or_land_freight_usd_per_kg: float | None
    air_days: float | None
    air_freight_usd_per_kg: float | None
    base_insurance_rate: float
    chokepoint_name: str
    base_bilateral_tariff: float


@dataclass(frozen=True)
class Scenario:
    code: str
    title_ru: str
    z_gpr: float
    detour_days_by_chokepoint: tuple[tuple[str, float], ...]
    customs_delay_days: float
    war_risk_insurance_add: float
    freight_mult: float
    export_ban_origins: tuple[str, ...]
    roo_strict_enforcement: bool
    blocked_chokepoints_sea: tuple[str, ...]
    blocked_corridors_total: tuple[str, ...]
    tariff_overrides: tuple[tuple[str, float], ...]
    subsidy_override_pct: float | None
    yield_override: float | None


@dataclass(frozen=True)
class RulesOfOrigin:
    restricted_material_origins: tuple[str, ...]
    foreign_content_threshold_share: float
    non_substantial_transformation_modes: tuple[str, ...]
    punitive_origin_tariffs_by_market: tuple[tuple[str, float], ...]


@dataclass(frozen=True)
class GPRObservation:
    date: date
    GPR_global: float
    GPRC_USA: float
    GPRC_KOR: float
    GPRC_CHN: float


@dataclass(frozen=True)
class ProjectInputData:
    plants: tuple[Jurisdiction, ...]
    markets: tuple[DemandMarket, ...]
    supply: tuple[SupplyRecord, ...]
    routes: tuple[LogisticsRoute, ...]
    scenarios: tuple[Scenario, ...]
    roo: RulesOfOrigin
    gpr: tuple[GPRObservation, ...]


@dataclass(frozen=True)
class SupplyCost:
    plant: str
    material: str
    original_origin: str
    origin: str | None
    status: str
    trigger: str
    days: float
    price: float
    freight: float
    duty: float
    capital: float
    purification: float
    yield_penalty: float
    total: float


@dataclass(frozen=True)
class Production:
    utilization: float
    yield_rate: float
    feed: float
    good: float
    local_vc: float
    materials: float
    inbound_freight_capital: float
    inbound_duty: float
    purification: float
    variable: float
    fixed: float
    depreciation: float
    cost: float
    exworks: float
    status: str
    reason: str
    cash_fixed_day: float
    depreciation_day: float
    variable_loss_day: float
    loss_day: float


@dataclass(frozen=True)
class MarketCost:
    market: str
    weight: float
    price: float
    mode: str
    reason: str
    days: float | None
    remaining_days: float | None
    exworks: float | None
    freight: float
    insurance: float
    duty: float
    capital: float
    bilateral_rate: float
    tariff_rate: float
    restricted_share: float | None
    roo_threshold: float
    roo_applied: bool
    roo_delta: float
    landed: float | None


@dataclass(frozen=True)
class SiteResult:
    scenario: str
    site: str
    z: float
    supply: tuple[SupplyCost, ...]
    production: Production
    markets: tuple[MarketCost, ...]
    coverage: float
    loss: float
    landed: float
    sold: float
    revenue: float
    delivery: float
    profit: float
    cost_groups: tuple[float, ...]


@dataclass(frozen=True)
class ProjectResults:
    base: tuple[SiteResult, ...]
    scenarios: tuple[SiteResult, ...]
    sensitivity: tuple[SiteResult, ...]
    gpr: tuple[dict, ...]
    episodes: tuple[dict, ...]
    tables: dict
