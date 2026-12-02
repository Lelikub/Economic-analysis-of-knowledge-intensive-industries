from dataclasses import dataclass
from typing import Mapping

import numpy as np
from numpy.typing import NDArray

Triple = tuple[float, float, float]
OptionalTriple = tuple[float | None, float | None, float | None]
Array = NDArray[np.float64]
PRODUCTS = ("Ni", "Co", "LCE")
ELEMENTS = ("Ni", "Co", "Li")


@dataclass(frozen=True, slots=True)
class PlantConfig:
    facility: str
    location: str
    currency: str
    capex: float
    fixed: float
    capacity: float
    r: float
    n: int
    t: float
    variable: float
    scrap: float
    avoided: float
    carbon_price: float
    kappa: float
    subsidy: float
    c0: float
    adr: float
    waste: float


@dataclass(frozen=True, slots=True)
class ChemistrySpec:
    name: str
    beta: float
    grades: Triple
    yields: Triple
    factors: Triple


@dataclass(frozen=True, slots=True)
class MarketParams:
    prices: Triple
    alpha: float
    fee: float
    premium: float
    dt: float
    seed: int
    samples: int
    volume: float
    k: Triple
    mu: Triple
    sigma: Triple
    correlation: tuple[Triple, Triple, Triple]
    perimeter: str
    stress_q: float


@dataclass(frozen=True, slots=True)
class RegulatoryScenario:
    year: int
    framework: str
    qmin: float
    recovery: Triple
    content: Triple


@dataclass(frozen=True, slots=True)
class ProjectInputData:
    schema: str
    plant: PlantConfig
    chemistries: tuple[ChemistrySpec, ChemistrySpec]
    market: MarketParams
    regulations: tuple[RegulatoryScenario, ...]


@dataclass(frozen=True, slots=True)
class ScenarioInput:
    plant: PlantConfig
    chemistry: ChemistrySpec
    market: MarketParams
    fixed_payables: float | None = None


@dataclass(frozen=True, slots=True)
class Threshold:
    value: float | None
    delta: float | None
    feasible: bool
    residual: float | None
    unit: str
    note: str = ""


@dataclass(frozen=True, slots=True)
class CVPResult:
    masses: Triple
    elemental_masses: Triple
    revenues: Triple
    metal_value: float
    payables: float
    carbon: float
    side: float
    cm: float
    crf: float
    af: float
    depreciation: float
    annuity: float
    ebitda: float
    fcf: float
    npv: float
    npv_zero: float
    npv_no_refund: float
    break_evens: Mapping[str, Threshold]
    thresholds: Mapping[str, Threshold]


@dataclass(frozen=True, slots=True)
class AllocationMethod:
    name: str
    basis: str
    costs: OptionalTriple
    costs_per_kg: OptionalTriple
    shares: OptionalTriple
    margins: OptionalTriple
    credits: float
    profit: float
    unallocated: float = 0
    warning: str = ""


@dataclass(frozen=True, slots=True)
class AllocationPool:
    name: str
    gross: float
    side_credit: float
    value: float
    methods: tuple[AllocationMethod, ...]


@dataclass(frozen=True, slots=True)
class AllocationResult:
    pools: tuple[AllocationPool, ...]


@dataclass(frozen=True, slots=True)
class CollectionResult:
    year: int
    qmin: float
    volume: float
    collection_cost: float
    capacity_usage: float
    status: str
    optimal_q: float | None
    profit: float | None
    conditional_profit: float
    burden: float
    lambda_q: float | None
    lambda_pp: float | None
    lambda_t: float | None
    mu_capacity: float | None
    stationarity: float | None
    primal_violation: float | None
    complementarity_low: float | None
    complementarity_high: float | None
    finite_difference: float | None
    conditional_lambda_q: float
    conditional_lambda_pp: float
    conditional_lambda_t: float
    expansion_tons: float
    expansion_capex: float
    expansion_annuity: float
    expanded_profit: float | None
    expanded_lambda_t: float | None
    recovery_ok: tuple[bool | None, ...]
    recovery: Triple
    content: Triple


@dataclass(frozen=True, slots=True)
class LogisticsResult:
    m: float
    fixed: float
    q_free: float | None
    q_numeric: float | None
    q_capacity: float
    q_opt: float | None
    profit_opt: float | None
    regimes: tuple[str, ...]
    regulations: tuple[CollectionResult, ...]


@dataclass(frozen=True, slots=True)
class RiskStats:
    mean: float
    median: float
    sigma: float
    probability_negative: float
    var: float
    cvar: float
    tail_count: int
    var_ci: tuple[float, float]
    cvar_ci: tuple[float, float]


@dataclass(frozen=True, slots=True)
class RiskResult:
    euler: Array
    marginal_exact: Array
    strict_exact: Array
    shocks: Array
    sample_correlation: Array
    exact_covariance: Array
    ebitdas: Mapping[str, Array]
    risks: Mapping[str, RiskStats]
    sigma_inflation: Triple
    sample_price_min: Triple
    sample_price_max: Triple
    fee_cash: float
    fee_npv: float | None
    merchant_npv: float
    toll_npv: float
    toll_fcf: float
    seed: int


@dataclass(frozen=True, slots=True)
class ProjectResults:
    cvp: CVPResult
    allocation: AllocationResult
    logistics: LogisticsResult
    risk: RiskResult | None
    stress: Mapping[str, Mapping[str, float | str | bool | None]]
    curves: Mapping[str, tuple[Mapping[str, object], ...]]
    key_points: tuple[Mapping[str, object], ...]
    block_errors: Mapping[str, str]
