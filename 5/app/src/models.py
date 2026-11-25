from dataclasses import dataclass
from typing import Any

@dataclass(frozen=True)
class FleetSpecs:
    pumps: int
    cycles_per_pump: int
    annual_hours: float
    years: int

@dataclass(frozen=True)
class FinancialParams:
    wacc: float
    tax: float
    nwc_inflow: float

@dataclass(frozen=True)
class WeibullParams:
    beta: float
    eta: float
    annual_failures: int

@dataclass(frozen=True)
class EconomicParams:
    catastrophic: float
    false_positive: float
    planned: float
    recall: float
    fpr: float

@dataclass(frozen=True)
class CostItem:
    name: str
    value: float
    source: str
    unit: str

@dataclass(frozen=True)
class TelemetryObservation:
    timestamp_id: int
    pump_id: str
    hours: float
    vibration: float
    temperature: float
    vacuum: float
    hazard_supplied: float
    actual: int
    alarm: int

@dataclass(frozen=True)
class TelemetryDataset:
    observations: tuple[TelemetryObservation,...]
    columns: tuple[str,...]
    source: str

@dataclass(frozen=True)
class ProjectInputData:
    fleet: FleetSpecs
    financial: FinancialParams
    weibull: WeibullParams
    economics: EconomicParams
    capex: tuple[CostItem,...]
    opex: tuple[CostItem,...]
    telemetry: TelemetryDataset
    ground_truth: dict[str,str]
    provenance: dict[str,dict[str,Any]]
    metadata: dict[str,Any]

@dataclass(frozen=True)
class TCOBreakdown:
    capex: float
    annual_opex: float
    total: float
    nominal_total: float
    yearly: tuple[dict[str,float],...]
    capex_shares: dict[str,float]
    opex_shares: dict[str,float]

@dataclass(frozen=True)
class ReliabilityResult:
    hazard_4500: float
    survival_120_given_4500: float
    max_abs_residual: float
    mean_abs_residual: float
    max_rel_residual_pct: float
    curve: tuple[dict[str,float],...]

@dataclass(frozen=True)
class ClassifierMetrics:
    tp: int
    tn: int
    fp: int
    fn: int
    recall: float | None
    fpr: float | None
    precision: float | None
    f_beta: float | None
    beta_cost: float
    statuses: dict[str,str]

@dataclass(frozen=True)
class EconomicResult:
    recall: float
    fpr: float
    cycles: int
    normal_cycles: int
    expected_tp: float
    expected_fp: float
    expected_fn: float
    tp_cost: float
    fp_cost: float
    fn_cost: float
    reactive_cost: float
    avoided_cost: float
    opex: float
    annual_saving: float
    recall_star: float
    threshold_status: str

@dataclass(frozen=True)
class YearCashFlow:
    year: int
    benefit: float
    depreciation: float
    tax_on_benefit: float
    tax_shield: float
    delta_nwc: float
    fcf: float
    discount_factor: float
    discounted_fcf: float
    cumulative_discounted: float

@dataclass(frozen=True)
class InvestmentResult:
    flows: tuple[YearCashFlow,...]
    npv: float
    irr: float | None
    irr_status: str
    dpp: float | None
    dpp_status: str

@dataclass(frozen=True)
class DriftScenario:
    start_year: int
    annual_economics: tuple[EconomicResult,...]
    investment: InvestmentResult
    nominal_operating_damage: float
    nominal_after_tax_damage: float
    npv_damage: float
    npv_damage_pct: float
    budget_already_in_opex: float
    after_tax_budget_pv_affected: float
    required_recovery_fraction_for_45000_extra: float
    recovery_sensitivity: tuple[dict[str,float],...]

@dataclass(frozen=True)
class ProjectResults:
    tco: TCOBreakdown
    reliability: ReliabilityResult
    classifier: ClassifierMetrics
    baseline_economics: EconomicResult
    empirical_economics: EconomicResult | None
    investments: dict[str,InvestmentResult]
    drift: DriftScenario
    recall_npv_zero: float | None
    recall_sensitivity: tuple[dict[str,float],...]
    sensitivities: tuple[dict[str,Any],...]
    provenance: dict[str,dict[str,Any]]

