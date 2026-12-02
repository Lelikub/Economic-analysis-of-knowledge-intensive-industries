from collections import Counter
from decimal import Decimal, localcontext
from math import exp, isfinite, log, sqrt
from statistics import covariance, mean, median, stdev

from scipy.optimize import brentq, minimize_scalar

from .serialization import read_csv, write_csv


def d(x):
    return Decimal(str(x))


class VerificationService:
    def __init__(self, harness):
        self.harness = harness
        self.rows = []

    def check(self, key, val, ref, tol, unit, method, inputs="Входы JSON/CSV, см. data_quality.json"):
        status = "PASS" if all(isfinite(v) for v in (val, ref)) and abs(val - ref) <= tol else "FAIL"
        self.rows.append({
            "metric": key, "reference": ref, "unit": unit, "method": method,
            "inputs": inputs, "source": "Независимое вычисление, не преподавательский эталон",
            "calculated": val, "abs_delta": abs(val - ref), "tolerance": tol, "status": status,
        })
        self.harness.record("verification", key, key, val, ref, tolerance=tol, unit=unit,
                            source=method, status=status, severity="INFO" if status == "PASS" else "BLOCKER")

    def calculate(self, data, result):
        p, m = data.plant, data.market
        chemistry = data.chemistries[0]
        c, lg = result.cvp, result.logistics
        with localcontext() as ctx:
            ctx.prec = 45
            masses = [d(chemistry.beta) * d(w) * d(y) * d(k) for w, y, k in
                      zip(chemistry.grades, chemistry.yields, chemistry.factors)]
            gross = sum(mass * d(price) for mass, price in zip(masses, m.prices))
            carbon = d(p.avoided) * d(p.carbon_price) * d(p.kappa)
            side = carbon + d(p.scrap) + d(p.subsidy)
            variable = d(p.variable) + d(p.c0) + d(p.adr)
            cash = (1 - d(m.alpha)) * gross * (1 + d(m.premium)) + side - variable
            af = sum((1 + d(p.r)) ** -year for year in range(1, p.n + 1))

            def npv(volume=p.capacity, capex=p.capex, alpha=m.alpha, subsidy=p.subsidy, premium=m.premium,
                    sales_only=False, toll_fee=None, tax_refund=True):
                capex, vol = d(capex), d(volume)
                dep = capex / p.n
                gross_sale = gross * (1 + d(premium))
                buy = d(alpha) * (gross * (1 + d(m.premium)) if sales_only else gross_sale)
                net = (gross_sale - buy + side - d(p.subsidy) + d(subsidy) - variable if toll_fee is None
                       else d(toll_fee) + side - d(p.variable))
                ebitda = net * vol - d(p.fixed)
                taxable = ebitda - dep
                if not tax_refund:
                    taxable = max(taxable, Decimal(0))
                tax = d(p.t) * taxable
                return float(sum((ebitda - tax) / (1 + d(p.r)) ** year for year in range(1, p.n + 1)) - capex)

            raw = f"β={chemistry.beta}; w={chemistry.grades}; y={chemistry.yields}; k={chemistry.factors}; p={m.prices}"
            for index, (actual, ref) in enumerate(zip(c.masses, masses)):
                self.check(f"mass_{index}", actual, float(ref), 1e-12, "t/t", "Decimal: β×w×y×k", raw)
            self.check("metal_value", c.metal_value, float(gross * (1 + d(m.premium))), 1e-8, "USD/t", "Decimal: Σmp", raw)
            self.check("cm", c.cm, float(cash), 1e-8, "USD/t", "Decimal: баланс выручки и расходов", raw)
            self.check("AF", c.af, float(af), 1e-10, "year", "Decimal: сумма коэффициентов дисконтирования",
                       f"WACC={p.r}; N={p.n}")
            self.check("EBITDA", c.ebitda, float(cash * d(p.capacity) - d(p.fixed)), .01, "USD/year", "Decimal")
            self.check("NPV_nom", c.npv, npv(), .01, "USD", "Decimal: 12 отдельных дисконтированных потоков")
            self.check("NPV_zero", c.npv_zero, npv(0), .01, "USD", "Decimal: поток при V=0")
            self.check("NPV_no_refund", c.npv_no_refund, npv(tax_refund=False), .01, "USD", "Decimal: налог с max(EBIT,0)")
            funcs = {
                "cash": lambda v: float(cash * d(v) - d(p.fixed)),
                "full": lambda v: float(cash * d(v) - d(p.fixed) - d(p.capex) / af),
                "npv": lambda v: npv(v),
            }
            for name, th in c.break_evens.items():
                if th.value is not None:
                    fn = funcs[name]
                    upper = max(p.capacity, 2 * abs(th.value), 1)
                    lower = -upper if th.value < 0 else 0
                    root = brentq(fn, lower, upper)
                    self.check(f"root_{name}", th.value, root, 1e-6, "t/year", "Brent + Decimal")
                    self.check(f"residual_{name}", fn(th.value), 0, .01,
                               "USD" if name == "npv" else "USD/year", "Подстановка Decimal")
            fn = {
                "alpha": lambda x: npv(alpha=x), "subsidy": lambda x: npv(subsidy=x),
                "premium": lambda x: npv(premium=x), "premium_sales_only": lambda x: npv(premium=x, sales_only=True),
                "capex": lambda x: npv(capex=x),
            }
            for name, th in c.thresholds.items():
                if th.value is not None:
                    scale = max(abs(th.value) * .01, 1)
                    root = brentq(fn[name], th.value - scale, th.value + scale)
                    self.check(f"threshold_{name}", th.value, root, 1e-5, th.unit, "Brent + Decimal")
                    self.check(f"threshold_resid_{name}", fn[name](th.value), 0, .01, "USD", "Decimal: подстановка в отдельные годовые потоки")
            if result.risk:
                self.check("NPV_tolling", result.risk.toll_npv, npv(toll_fee=m.fee), .01, "USD", "Decimal: толлинговый поток")
                if result.risk.fee_npv is not None:
                    self.check("fee_financial_residual", npv(toll_fee=result.risk.fee_npv), 0, .01, "USD", "Decimal: финансовый fee")

        for pool in result.allocation.pools:
            for method in pool.methods:
                recorded = sum(x for x in method.costs if x is not None) + method.credits + method.unallocated
                name = pool.name + "_" + method.name
                self.check("pool_" + name, recorded, pool.value, 1e-8, "USD/t", "Сумма аллокаций и кредитов")
                self.check("profit_" + name, method.profit, c.metal_value - pool.value, 1e-8, "USD/t", "Выручка − чистый пул")

        def pi(q, c0=p.c0):
            return p.waste * (lg.m * q - c0 * q / (1 - q)) - lg.fixed

        if lg.q_free is not None:
            free = minimize_scalar(lambda x: -pi(x), bounds=(0, 1 - 1e-13), method="bounded",
                                   options={"xatol": 1e-13}).x
            ref = max((float(free), 0), key=pi)
            self.check("q_free", lg.q_free, ref, 1e-6, "fraction", "bounded: альтернативная запись π")
        for row in lg.regulations:
            status = row.status
            self.check(f"volume_{row.year}", row.volume, row.qmin * p.waste, .01, "t/year", "CSV: qmin×W")
            self.check(f"profit_at_target_{row.year}", row.conditional_profit, pi(row.qmin), .01, "USD/year", "Перегруппированная π(q)")
            if row.optimal_q is not None:
                self.check(f"burden_{row.year}", row.burden, pi(lg.q_opt) - pi(row.optimal_q),
                           .01, "USD/year", "Вычитание двух уровней прибыли")
                for key in ("stationarity", "primal_violation", "complementarity_low", "complementarity_high"):
                    self.check(f"kkt_{key}_{row.year}", getattr(row, key), 0, 1e-5, "KKT", "Остаток ККТ")
                if row.finite_difference is not None:
                    self.check(f"lambda_fd_{row.year}", row.lambda_q, row.finite_difference,
                               max(8, abs(row.lambda_q) * 1e-6), "USD/year per fraction", "Разностная огибающая")
            elif status == "INFEASIBLE":
                self.harness.record("verification", f"kkt_{row.year}", status="NOT_APPLICABLE",
                                    source="qmin·W > Vcap, допустимое множество пусто")
                if lg.q_free is not None:
                    self.check(f"conditional_burden_{row.year}", row.burden, pi(lg.q_free) - pi(row.qmin),
                               .01, "USD/year", "Разность прибыли без ограничения мощности")
        s = result.stress
        self.check("TC01_price_payables_bridge", s["TC-01"]["cm_delta"],
                   s["TC-01"]["metal_delta"] + s["TC-01"]["payable_relief"], 1e-8, "USD/t", "Баланс плавающих payables")
        short = p.subsidy - s["TC-02"]["cm"]
        self.check("TC02_subsidy_bridge", s["TC-02"]["subsidy_ebitda"] - s["TC-02"]["subsidy_cm"],
                   max(0, short + p.fixed / p.capacity) - max(0, short),
                   1e-8, "USD/t", "Разница порогов с ограничением РОП ≥ 0",
                   f"F={p.fixed}; Vnom={p.capacity}; s={p.subsidy}")
        self.check("TC03_envelope", s["TC-03"]["delta_direct"], s["TC-03"]["delta_formula"],
                   .01, "USD/year", "Точная огибающая при фиксированном q")
        self.harness.record("verification", "TC04_guard", source="NRV → масса, OU → N/A, q=1 → контролируемая ошибка",
                            status="WARNING", severity="WARNING", error=s["TC-04"]["warning"])
        if result.risk:
            for i, j in ((0, 1), (0, 2), (1, 2)):
                rho = m.correlation[i][j]
                self.check(f"correlation_{i}_{j}", result.risk.sample_correlation[i, j], rho,
                           min(1, 4 / sqrt(m.samples - 1)), "correlation", "Консервативный допуск 4/√(N−1)")

    def verify_csv(self, out, data, result):
        risk = result.risk
        if risk is None:
            return
        rows = read_csv(out / "tables/mc_scenarios.csv")
        self.check("scenario_count", len(rows), data.market.samples, 0, "count", "CSV: число строк")
        for scheme, stats in risk.risks.items():
            values = sorted(float(row["ebitda_" + scheme]) for row in rows)
            low, fraction = divmod((len(values) - 1) * .05, 1)
            i = int(low)
            quantile = values[i] + fraction * (values[i + 1] - values[i])
            tail = [v for v in values if v <= quantile]
            data_checks = (
                ("mean", stats.mean, mean(values), .01), ("median", stats.median, median(values), .01),
                ("std", stats.sigma, stdev(values), .01), ("var", stats.var, quantile, .01),
                ("cvar", stats.cvar, mean(tail), .01), ("tail_count", stats.tail_count, len(tail), 0),
                ("p_loss", stats.probability_negative, sum(v < 0 for v in values) / len(values), 1e-12),
            )
            for name, value, expected, tolerance in data_checks:
                unit = "count" if name == "tail_count" else "fraction" if name == "p_loss" else "USD/year"
                self.check(f"{scheme}_{name}", value, expected, tolerance, unit, "CSV: сортировка и statistics")
        counts = Counter()
        for row in read_csv(out / "tables/risk_histogram.csv"):
            counts[row["scheme"]] += int(row["count"])
        for key, count in counts.items():
            self.check(f"histogram_{key}", count, len(rows), 0, "count", "CSV: сумма частот по всем интервалам")
        m = data.market
        strict_logs = []
        for i, metal in enumerate(("Ni", "Co", "LCE")):
            k, sigma, mu, x = m.k[i], m.sigma[i], m.mu[i], log(m.prices[i])
            euler_mean = x + k * (mu - x) * m.dt
            exact_mean = mu + (x - mu) * exp(-k * m.dt)
            exact_sigma = sigma * sqrt((1 - exp(-2 * k * m.dt)) / (2 * k))
            for scheme, mu_expected, sd_expected in (
                ("euler", euler_mean, sigma * sqrt(m.dt)),
                ("marginal_exact", exact_mean, exact_sigma),
                ("strict_exact", exact_mean, exact_sigma),
            ):
                values = [log(float(row[f"price_{scheme}_{metal}"])) for row in rows]
                n = len(values)
                self.check(f"mean_log_{scheme}_{metal}", mean(values), mu_expected,
                           max(1e-10, 4 * sd_expected / sqrt(n)), "log price",
                           "CSV: среднее лог-цены и 4 стандартные ошибки OU")
                self.check(f"sigma_log_{scheme}_{metal}", stdev(values), sd_expected,
                           max(1e-10, 4 * sd_expected / sqrt(2 * (n - 1))), "log price",
                           "CSV: σ лог-цены и 4 стандартные ошибки OU")
                if scheme == "strict_exact":
                    strict_logs.append(values)
        for i, j in ((0, 1), (0, 2), (1, 2)):
            q = risk.exact_covariance
            tolerance = max(1e-10, 4 * sqrt((q[i, i] * q[j, j] + q[i, j] ** 2) / (len(rows) - 1)))
            self.check(f"exact_covariance_{i}_{j}", covariance(strict_logs[i], strict_logs[j]), q[i, j],
                       tolerance, "log price squared", "CSV: ковариация лог-цен и 4 стандартные ошибки")

    def export(self, out):
        write_csv(out / "Ground_Truth.csv", self.rows)
        return Counter(row["status"] for row in self.rows)
