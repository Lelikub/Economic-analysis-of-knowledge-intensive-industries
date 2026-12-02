import math

import numpy as np
from scipy.optimize import minimize_scalar

from ..models import CollectionResult, LogisticsResult


class LogisticsCalculator:
    def __init__(self, plant, margin_before_collection, crf):
        self.p = plant
        self.m = margin_before_collection
        self.crf = crf
        self.fixed = plant.fixed + plant.capex * crf
        self.q_capacity = plant.capacity / plant.waste

    def cost(self, q):
        if not 0 <= q < 1:
            raise ValueError("q требует 0 ≤ q < 1")
        return self.p.c0 / (1 - q)

    def profit(self, q):
        return q * self.p.waste * (self.m - self.cost(q)) - self.fixed

    def derivative(self, q):
        return self.p.waste * (self.m - self.cost(q) / (1 - q))

    def second(self, q):
        return -2 * self.p.waste * self.cost(q) / (1 - q) ** 2

    def free(self):
        if self.m <= self.p.c0:
            return 0.0, self._numeric()
        if self.p.c0 == 0:
            return None, None
        return 1 - math.sqrt(self.p.c0 / self.m), self._numeric()

    def _numeric(self):
        hi = float(np.nextafter(1.0, 0.0))
        optimum = minimize_scalar(lambda q: -self.profit(q), bounds=(0, hi),
                                  method="bounded", options={"xatol": 1e-13})
        if not optimum.success:
            raise ArithmeticError(optimum.message)
        return max((0.0, float(optimum.x)), key=self.profit)

    def optimum(self, lower, upper):
        upper = min(1.0, upper)
        if lower > upper:
            return None
        if self.m <= self.p.c0:
            return lower
        if self.p.c0 == 0:
            return upper if upper < 1 else None
        return min(upper, max(lower, 1 - math.sqrt(self.p.c0 / self.m)))

    def burden(self, qa, qb):
        return self.p.waste * (self.cost(qb) * qb - self.cost(qa) * qa - self.m * (qb - qa))

    def regulation(self, regulatory, chem):
        q = regulatory.qmin
        p = self.p
        volume, cost = q * p.waste, self.cost(q)
        qfree = self.optimum(0, 1)
        capped = self.optimum(0, self.q_capacity)
        regulated = self.optimum(q, self.q_capacity)
        profit_target = self.profit(q)
        gap = max(0, volume - p.capacity)
        expansion = p.capex / p.capacity * gap
        annuity = expansion * self.crf
        cond_t = max(0.0, -self.derivative(q) / p.waste)
        profit = lam = mu = stationarity = primal = comp_lo = comp_hi = fd = None
        if regulated is not None:
            deriv = self.derivative(regulated)
            lam = max(0.0, -deriv) if regulated == q else 0.0
            mu = max(0.0, deriv) / p.waste if regulated == self.q_capacity else 0.0
            profit = self.profit(regulated)
            stationarity = -deriv - lam + mu * p.waste
            primal = max(0.0, q - regulated, regulated * p.waste - p.capacity)
            comp_lo, comp_hi = lam * (q - regulated), mu * (regulated * p.waste - p.capacity)
            step = min(1e-7, max(0, self.q_capacity - q) / 2, (1 - q) / 2)
            if step > 0:
                fd = (profit - self.profit(self.optimum(q + step, self.q_capacity))) / step
        if gap:
            comparison = qfree if qfree is not None else capped
            burden = self.burden(comparison, q) if comparison is not None else 0.0
        else:
            burden = self.burden(capped, regulated) if capped is not None and regulated is not None else 0.0
        recovery_ok = tuple(yield_ >= target if grade > 0 else None for yield_, target, grade
                            in zip(chem.yields, regulatory.recovery, chem.grades))
        return CollectionResult(
            regulatory.year, q, volume, cost, volume / p.capacity,
            "INFEASIBLE" if gap else "FEASIBLE" if regulated is not None else "NO_ATTAINED_MAXIMUM",
            regulated, profit, profit_target, burden,
            lam, lam / 100 if lam is not None else None, lam / p.waste if lam is not None else None,
            mu, stationarity, primal, comp_lo, comp_hi, fd, cond_t * p.waste, cond_t * p.waste / 100, cond_t,
            gap, expansion, annuity, profit_target - annuity if gap else None,
            (-self.derivative(q) / p.waste + self.crf * p.capex / p.capacity)
            if gap and self.derivative(q) < 0 else None, recovery_ok, regulatory.recovery, regulatory.content,
        )

    def calculate(self, regulations, chem):
        free, numeric = self.free()
        capped = self.optimum(0, self.q_capacity)
        regimes = ("q=1 вне области модели", "c''(q)>0 и π''(q)<0 при c₀>0")
        return LogisticsResult(self.m, self.fixed, free, numeric, self.q_capacity, capped,
                               None if capped is None else self.profit(capped), regimes,
                               tuple(self.regulation(row, chem) for row in regulations))
