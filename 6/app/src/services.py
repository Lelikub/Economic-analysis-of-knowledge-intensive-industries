from dataclasses import replace
from types import MappingProxyType

import numpy as np

from .calculators.allocation import AllocationCalculator
from .calculators.cvp import CVPCalculator
from .calculators.logistics import LogisticsCalculator
from .calculators.stochastic import LogPriceUnavailable, simulate
from .calculators.stress import calculate_stresses
from .models import ProjectResults, ScenarioInput


class CalculationService:
    def calculate(self, data, seed):
        base = ScenarioInput(data.plant, data.chemistries[0], data.market)
        cvp = CVPCalculator(base).calculate()
        allocation = AllocationCalculator(base, cvp).calculate()
        lg = LogisticsCalculator(data.plant, cvp.cm + data.plant.c0, cvp.crf)
        logistics = lg.calculate(data.regulations, base.chemistry)
        errors = {}
        try:
            risk = simulate(base, cvp, seed)
        except (LogPriceUnavailable, ArithmeticError) as err:
            risk = None
            errors["OU"] = str(err)
        stress = calculate_stresses(base, data.chemistries[1], cvp, seed)
        curves, points = self.curves(base, cvp, logistics, lg, risk)
        return ProjectResults(cvp, allocation, logistics, risk, stress, curves, points, MappingProxyType(errors))

    @staticmethod
    def curves(base, cvp, log_result, lg, risk):
        p = base.plant
        cash_curve = []
        points = []

        def point(series, name, x, y, residual, feasible, method, unit_x, unit_y, note=""):
            points.append(MappingProxyType({
                "series": series, "name": name, "x": x, "y": y, "residual": residual,
                "feasible": feasible, "method": method, "unit_x": unit_x, "unit_y": unit_y, "note": note,
            }))

        volumes = set(np.linspace(0, p.capacity, 121))
        for label, th in cvp.break_evens.items():
            point("cvp", label, th.value, 0 if th.value is not None else None, th.residual,
                  th.feasible, "Аналитический корень", "t/year", "USD/year" if label != "npv" else "USD",
                  th.note or ("В пределах мощности" if th.feasible else "Условная точка за мощностью"))
            if th.value is not None and th.value >= 0:
                volumes.add(th.value)
        for name, th in cvp.thresholds.items():
            point("threshold", name, th.value, 0 if th.value is not None else None, th.residual,
                  th.feasible, "NPV = 0 при Vnom", th.unit, "USD", th.note)
        for vol in sorted(volumes):
            ebitda = cvp.cm * vol - p.fixed
            fcf = CVPCalculator.cash_flow(ebitda, cvp.depreciation, p.t)
            refund_free = CVPCalculator.cash_flow(ebitda, cvp.depreciation, p.t, False)
            cash_curve.append({
                "volume": float(vol), "ebitda": ebitda, "full_profit": ebitda - cvp.annuity,
                "npv": fcf * cvp.af - p.capex, "npv_no_refund": refund_free * cvp.af - p.capex,
                "feasible": vol <= p.capacity,
            })
        for row, label in ((cash_curve[0], "zero"), (next(r for r in cash_curve if r["volume"] == p.capacity), "capacity")):
            point("npv", label, row["volume"], row["npv"], None, True,
                  "Граница мощности", "t/year", "USD")

        co_curve = []
        spot = base.market.prices[1]
        for price in sorted(set(np.linspace(0, max(1, 2 * spot), 100)) | {spot}):
            prices = (base.market.prices[0], float(price), base.market.prices[2])
            case = replace(base, market=replace(base.market, prices=prices))
            local_cvp = CVPCalculator(case).calculate(False)
            for pool in AllocationCalculator(case, local_cvp).calculate().pools:
                for method in pool.methods:
                    co_curve.append({"co_price": float(price), "pool": pool.name, "method": method.name,
                                     "co_cost": method.costs_per_kg[1], "unit": "USD/kg"})

        q_grid = set(np.linspace(0, .96, 241))
        for label, q in (("free", log_result.q_free), ("capacity", log_result.q_capacity),
                         *(("target_" + str(r.year), r.qmin) for r in log_result.regulations)):
            if q is not None and q < 1:
                q_grid.add(q)
                point("logistics", label, q, lg.profit(q), lg.derivative(q) if label == "free" else None,
                      q <= log_result.q_capacity, "Оптимум / ограничение", "fraction", "USD/year")
                point("collection_cost", label, q, lg.cost(q), None, q <= log_result.q_capacity,
                      "Гиперболическая стоимость", "fraction", "USD/t")
                point("shadow_price", label, q, max(0, -lg.derivative(q) / p.waste), None,
                      q <= log_result.q_capacity, "Условная цена по огибающей", "fraction", "USD/t")
        point("logistics", "lower_domain", 0, lg.profit(0), None, True, "Нижняя граница", "fraction", "USD/year")
        point("logistics", "asymptote", 1.0, None, None, False,
              "Граница q < 1", "fraction", "USD/year",
              "Вертикальная асимптота при c₀>0" if p.c0 else "Открытая граница, c₀=0")
        collect_curve = [{
            "q": float(q), "cost": lg.cost(q), "profit": lg.profit(q), "derivative": lg.derivative(q),
            "second": lg.second(q), "lambda_t_conditional": max(0, -lg.derivative(q) / p.waste),
            "feasible": q <= log_result.q_capacity,
        } for q in sorted(q_grid)]
        if risk:
            for scheme, stats in risk.risks.items():
                values = risk.ebitdas[scheme]
                for name, x in (("min", float(values.min())), ("max", float(values.max())),
                                ("VaR95", stats.var), ("CVaR95", stats.cvar)):
                    point("risk", f"{scheme}_{name}", x, None, None, True,
                          "Монте-Карло", "USD/year", "count")
        curves = {name: tuple(MappingProxyType(row) for row in rows) for name, rows in
                  (("cvp_curve", cash_curve), ("cobalt_curve", co_curve), ("logistics_curve", collect_curve))}
        return MappingProxyType(curves), tuple(points)
