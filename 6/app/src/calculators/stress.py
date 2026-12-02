from dataclasses import replace
from types import MappingProxyType

from .allocation import AllocationCalculator
from .cvp import CVPCalculator
from .logistics import LogisticsCalculator
from .stochastic import LogPriceUnavailable, simulate


def commodity_stress(base, cvp):
    p, m = base.plant, base.market
    q = m.stress_q
    target_volume = q * p.waste
    gap = max(0, target_volume - p.capacity)
    expansion_annuity = gap * p.capex / p.capacity * cvp.crf
    lg = LogisticsCalculator(p, cvp.cm + p.c0, cvp.crf)

    commodity = replace(base, market=replace(m, prices=tuple(price * .4 for price in m.prices)))
    shock = CVPCalculator(commodity).calculate(False)
    fixed = CVPCalculator(replace(commodity, fixed_payables=cvp.payables)).calculate(False)
    crash_log = LogisticsCalculator(p, shock.cm + p.c0, shock.crf)
    cash_q = crash_log.profit(q) + shock.annuity
    tc1 = {
        "base_cm": cvp.cm, "cm": shock.cm, "cm_delta": shock.cm - cvp.cm,
        "m": crash_log.m, "q_free": crash_log.free()[0], "q_ref": q, "ebitda_nom": shock.ebitda,
        "ebitda_q73": cash_q, "gap_nom": max(0, -shock.ebitda), "gap_q73": max(0, -cash_q),
        "base_ebitda_nom": cvp.ebitda, "base_ebitda_q73": lg.profit(q) + cvp.annuity,
        "pi_q73": crash_log.profit(q), "pi_expanded_q73": crash_log.profit(q) - expansion_annuity,
        "capacity_gap": gap, "expansion_annuity": expansion_annuity, "annuity": shock.annuity,
        "status_q73": "INFEASIBLE" if gap else "FEASIBLE",
        "metal_delta": shock.metal_value - cvp.metal_value, "payable_relief": cvp.payables - shock.payables,
        "fixed_payables_cm": fixed.cm, "fixed_payables_gap": max(0, -fixed.ebitda),
        "decision": "Пересмотреть договорные условия, сохранить связь payables с выручкой.",
    }

    return tc1, lg


def calculate_stresses(base, lfp, cvp, seed):
    tc1, lg = commodity_stress(base, cvp)
    p, m = base.plant, base.market
    q = m.stress_q
    lfp_case = replace(base, chemistry=lfp)
    lfp_cvp = CVPCalculator(lfp_case).calculate(False)
    lfp_alloc = AllocationCalculator(lfp_case, lfp_cvp).calculate().pools[1].methods[0]
    s_cm = max(0, p.subsidy - lfp_cvp.cm)
    s_ebitda = max(0, p.subsidy - lfp_cvp.ebitda / p.capacity)
    tc2 = {
        "base_cm": cvp.cm, "cm": lfp_cvp.cm, "cm_delta": lfp_cvp.cm - cvp.cm,
        "cm_delta_fraction": (lfp_cvp.cm - cvp.cm) / abs(cvp.cm) if cvp.cm else None,
        "subsidy_cm": s_cm, "subsidy_cm_increment": s_cm - p.subsidy,
        "subsidy_ebitda": s_ebitda, "subsidy_ebitda_increment": s_ebitda - p.subsidy,
        "ebitda_nom": lfp_cvp.ebitda, "ni_mass": lfp_cvp.masses[0], "co_mass": lfp_cvp.masses[1],
        "lce_mass": lfp_cvp.masses[2], "metal_value": lfp_cvp.metal_value,
        "ni_cost": lfp_alloc.costs_per_kg[0], "co_cost": lfp_alloc.costs_per_kg[1],
        "decision": "Увязать приём LFP с отдельным тарифом или подтверждённой компенсацией.",
    }

    collector = replace(base, plant=replace(p, c0=2.5 * p.c0))
    costly = CVPCalculator(collector).calculate(False)
    expensive_log = LogisticsCalculator(collector.plant, costly.cm + collector.plant.c0, costly.crf)
    ref = max(0, -expensive_log.derivative(q) / p.waste)
    direct = expensive_log.profit(q) - lg.profit(q)
    tc3 = {
        "base_c0": p.c0, "c0": collector.plant.c0, "q_ref": q, "q_free": expensive_log.free()[0],
        "m": expensive_log.m, "m_delta": expensive_log.m - lg.m,
        "base_profit_q": lg.profit(q), "profit_q": expensive_log.profit(q),
        "delta_formula": -(collector.plant.c0 - p.c0) * p.waste * q / (1 - q),
        "delta_direct": direct, "loss": max(0, -direct), "capacity_gap": tc1["capacity_gap"],
        "lambda_cond_t": ref, "lambda_cond_pp": ref * p.waste / 100, "lambda_cond_q": ref * p.waste,
        "lambda_full_t": ref + costly.crf * p.capex / p.capacity if tc1["capacity_gap"] and ref else None,
        "pi_expanded_q": expensive_log.profit(q) - tc1["expansion_annuity"],
        "status_q": tc1["status_q73"],
        "decision": "Оценить расширение вместе с контрактной компенсацией предельных затрат.",
    }

    zero = replace(base, market=replace(m, prices=(0.0, 0.0, 0.0)))
    depleted = CVPCalculator(zero).calculate(False)
    fallback = AllocationCalculator(zero, depleted).calculate().pools[1].methods[1]
    zero_mass_case = replace(zero, chemistry=replace(lfp, beta=0))
    zero_mass_cvp = CVPCalculator(zero_mass_case).calculate(False)
    zero_mass = AllocationCalculator(zero_mass_case, zero_mass_cvp).calculate().pools[1].methods[1]
    fail_log = LogisticsCalculator(p, depleted.cm + p.c0, depleted.crf)
    try:
        simulate(zero, depleted, seed)
    except LogPriceUnavailable:
        ou_status = "NOT_APPLICABLE"
    else:
        raise AssertionError("TC-04: логарифм нулевой цены прошёл без ошибки")
    try:
        fail_log.cost(1)
    except ValueError:
        singularity = True
    else:
        raise AssertionError("TC-04: q=1 прошёл без ошибки")
    tc4 = {
        "base_metal_value": cvp.metal_value, "metal_value": depleted.metal_value, "cm": depleted.cm,
        "fallback": fallback.basis, "warning": fallback.warning, "ou_status": ou_status,
        "zero_mass_method": zero_mass.basis, "q_free": fail_log.free()[0], "q1_guard": singularity,
        "near_q1": .9999, "near_q1_cost": fail_log.cost(.9999), "near_q1_profit": fail_log.profit(.9999),
        "decision": "Сохранить детерминированный стресс и пометить OU как неприменимый.",
    }
    return MappingProxyType({key: MappingProxyType(value) for key, value in
                             zip(("TC-01", "TC-02", "TC-03", "TC-04"), (tc1, tc2, tc3, tc4))})
