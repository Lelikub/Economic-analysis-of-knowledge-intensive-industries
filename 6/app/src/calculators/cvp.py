import math
from types import MappingProxyType

from ..models import CVPResult, ScenarioInput, Threshold


class CVPCalculator:
    def __init__(self, scenario: ScenarioInput):
        self.inputs = scenario

    @staticmethod
    def annuity_factor(rate, years):
        if rate == 0:
            return float(years)
        return -math.expm1(-years * math.log1p(rate)) / rate

    @staticmethod
    def cash_flow(ebitda, depreciation, tax, refund=True):
        taxable = ebitda - depreciation
        return ebitda - tax * (taxable if refund else max(taxable, 0))

    def calculate(self, include_thresholds=True):
        p, c, m = self.inputs.plant, self.inputs.chemistry, self.inputs.market
        elemental = tuple(c.beta * w * y for w, y in zip(c.grades, c.yields))
        masses = tuple(x * k for x, k in zip(elemental, c.factors))
        revenues = tuple(mass * price * (1 + m.premium) for mass, price in zip(masses, m.prices))
        metal_value = sum(revenues)
        payable = m.alpha * metal_value if self.inputs.fixed_payables is None else self.inputs.fixed_payables
        carbon = p.avoided * p.carbon_price * p.kappa
        side = p.scrap + carbon + p.subsidy
        cm = metal_value - payable + side - p.variable - p.c0 - p.adr
        af = self.annuity_factor(p.r, p.n)
        crf = 1 / af
        depreciation, annuity = p.capex / p.n, p.capex * crf
        ebitda = cm * p.capacity - p.fixed
        fcf = self.cash_flow(ebitda, depreciation, p.t)
        npv = fcf * af - p.capex
        npv_zero = self.cash_flow(-p.fixed, depreciation, p.t) * af - p.capex
        npv_no_refund = self.cash_flow(ebitda, depreciation, p.t, False) * af - p.capex
        needed_ebitda = depreciation + (annuity - depreciation) / (1 - p.t) if p.t < 1 else None

        def volume(target, residual):
            if cm <= 0 or target is None:
                return Threshold(None, None, False, None, "t/year", "Нет единственного положительного порога")
            v = target / cm
            return Threshold(v, v - p.capacity, 0 <= v <= p.capacity, residual(v), "t/year")

        be = {
            "cash": volume(p.fixed, lambda v: cm * v - p.fixed),
            "full": volume(p.fixed + annuity, lambda v: cm * v - p.fixed - annuity),
            "npv": volume(None if needed_ebitda is None else p.fixed + needed_ebitda,
                          lambda v: self.cash_flow(cm * v - p.fixed, depreciation, p.t) * af - p.capex),
        }
        thresholds = {}
        if include_thresholds:
            spot_value = sum(x * price for x, price in zip(masses, m.prices))
            needed_cm = None if needed_ebitda is None else (p.fixed + needed_ebitda) / p.capacity

            def cash_npv(unit_margin, capex=p.capex):
                return self.cash_flow(unit_margin * p.capacity - p.fixed, capex / p.n, p.t) * af - capex

            def threshold(value, current, unit, residual_fn, domain, note=""):
                if value is None:
                    return Threshold(None, None, False, None, unit, "Отсутствует уникальный корень")
                return Threshold(value, value - current, domain(value), residual_fn(value), unit, note)

            def margin_root(denominator, current):
                return current + (needed_cm - cm) / denominator if denominator and needed_cm is not None else None

            alpha = margin_root(-metal_value, m.alpha) if self.inputs.fixed_payables is None else None
            subsidy = margin_root(1, p.subsidy)
            base_premium_yield = spot_value * (1 - m.alpha) if self.inputs.fixed_payables is None else spot_value
            premium = margin_root(base_premium_yield, m.premium)
            premium_sell_only = margin_root(spot_value, m.premium)
            capex_slope = p.t * af / p.n - 1
            capex = p.capex - npv / capex_slope if not math.isclose(capex_slope, 0, abs_tol=1e-14) else None
            nonnegative = lambda x: x >= 0
            thresholds = {
                "alpha": threshold(alpha, m.alpha, "fraction",
                                   lambda x: cash_npv(cm - metal_value * (x - m.alpha)), lambda x: 0 <= x <= 1),
                "subsidy": threshold(subsidy, p.subsidy, "USD/t",
                                     lambda x: cash_npv(cm + x - p.subsidy), nonnegative),
                "premium": threshold(premium, m.premium, "fraction",
                                     lambda x: cash_npv(cm + base_premium_yield * (x - m.premium)), nonnegative,
                                     "Премия ко всем товарным ценам, входит в базу payables"),
                "premium_sales_only": threshold(premium_sell_only, m.premium, "fraction",
                                                lambda x: cash_npv(cm + spot_value * (x - m.premium)), nonnegative,
                                                "Прирост премии получает завод, исходные payables сохраняются"),
                "capex": threshold(capex, p.capex, "USD", lambda x: cash_npv(cm, x), nonnegative,
                                   "Предельный CAPEX при текущей волатильности условий" if capex_slope < 0
                                   else "Знак предельного влияния CAPEX меняется при заданном дисконте и налоге"),
            }
        return CVPResult(masses, elemental, revenues, metal_value, payable, carbon, side, cm, crf, af, depreciation,
                         annuity, ebitda, fcf, npv, npv_zero, npv_no_refund,
                         MappingProxyType(be), MappingProxyType(thresholds))
