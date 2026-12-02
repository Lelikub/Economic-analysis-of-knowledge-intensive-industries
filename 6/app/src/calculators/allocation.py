from ..models import AllocationMethod, AllocationPool, AllocationResult


class AllocationCalculator:
    def __init__(self, scenario, cvp):
        self.inputs = scenario
        self.cvp = cvp

    def calculate(self):
        p, v = self.inputs.plant, self.cvp
        pools = []
        for name, capital in (("annuity", v.annuity), ("depreciation", v.depreciation)):
            gross = v.payables + p.variable + p.c0 + p.adr + (p.fixed + capital) / p.capacity
            pool = gross - v.side
            nrv_basis = v.revenues if v.metal_value else v.masses
            methods = (
                self.allocate("mass", "mass", v.masses, pool),
                self.allocate("nrv", "revenue" if v.metal_value else "mass", nrv_basis, pool),
                self.by_product(pool),
            )
            pools.append(AllocationPool(name, gross, v.side, pool, methods))
        return AllocationResult(tuple(pools))

    def allocate(self, name, basis, weights, pool):
        v = self.cvp
        total = sum(weights)
        if not total:
            missing = (None, None, None)
            return AllocationMethod(name, "N/A", missing, missing, missing, missing, 0,
                                    v.metal_value - pool, pool, "Нет массы для распределения")
        shares = tuple(w / total for w in weights)
        costs = tuple(pool * share for share in shares)
        unit = tuple(cost / (1000 * mass) if mass else None for cost, mass in zip(costs, v.masses))
        margin = tuple(rev - cost if mass else None for rev, cost, mass in zip(v.revenues, costs, v.masses))
        return AllocationMethod(name, basis, costs, unit, shares, margin, 0, v.metal_value - pool,
                                warning="Нулевой Σвыручки: распределение по массе" if name == "nrv" and basis == "mass" else "")

    def by_product(self, pool):
        v = self.cvp
        if not v.masses[1]:
            missing = (None, None, None)
            return AllocationMethod("by_product", "N/A", missing, missing, missing, missing, 0,
                                    v.metal_value - pool, pool, "Отсутствует масса главного продукта Co")
        credits = v.revenues[0] + v.revenues[2]
        residual = pool - credits
        return AllocationMethod(
            "by_product", "Co", (None, residual, None), (None, residual / (1000 * v.masses[1]), None),
            (None, residual / pool if pool else None, None), (None, v.revenues[1] - residual, None),
            credits, v.revenues[1] - residual,
            warning="Отрицательный остаточный пул — сигнал, требуется оценка запасов" if residual < 0 else "",
        )
