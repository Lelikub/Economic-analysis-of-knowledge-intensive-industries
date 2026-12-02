from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from PIL import Image

from .serialization import read_csv, sha256, write_json

COLORS = ("#147d75", "#315b96", "#a34b26", "#775398")
METHODS = {"mass": "Массовый", "nrv": "По стоимости реализации", "by_product": "Попутная продукция"}
SCHEMES = {"euler": "Эйлер", "marginal_exact": "Точная, корр. R", "strict_exact": "Точная, ков. Q", "toll": "Толлинг"}
PLOT_FILES = ("01_cvp", "02_cobalt", "03_margins", "04_logistics", "05_risk", "06_contracts")


def num(rows, key, scale=1):
    return np.asarray([float(r[key]) / scale if r[key] != "" else np.nan for r in rows])


class PlotBuilder:
    def __init__(self, output: Path):
        self.output = output
        self.tables = output / "tables"
        self.figures = output / "figures"
        self.audit = {}
        self.figures.mkdir(exist_ok=True)
        plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 9,
                             "axes.spines.top": False, "axes.spines.right": False})

    def rows(self, name):
        return read_csv(self.tables / (name + ".csv"))

    def save(self, figure, key, title, sources, checks):
        figure.suptitle(title, fontsize=13, fontweight="bold")
        figure.supxlabel("Источник: расчёт по " + ", ".join(n + ".csv" for n in sources),
                         fontsize=7, color="#435469")
        for ax in figure.axes:
            ax.grid(alpha=.22, axis="y", zorder=0)
        figure.canvas.draw()
        series = []
        for ax in figure.axes:
            for line in ax.lines:
                x, y = np.asarray(line.get_xdata(), dtype=float), np.asarray(line.get_ydata(), dtype=float)
                series.append({"label": line.get_label(), "points": x.size,
                               "finite": bool(np.isfinite(x).all() and np.isfinite(y).all()),
                               "equal_lengths": x.size == y.size})
                if x.size > 2 and line.get_label() != "_nolegend_":
                    series[-1]["inside_x_axis"] = bool(x.min() >= ax.get_xlim()[0] - 1e-9 and x.max() <= ax.get_xlim()[1] + 1e-9)
                    series[-1]["inside_y_axis"] = bool(y.min() >= ax.get_ylim()[0] - 1e-9 and y.max() <= ax.get_ylim()[1] + 1e-9)
            checks.append(bool(ax.get_xlabel() and ax.get_ylabel()))
        good = all(checks) and all(s["finite"] and s["equal_lengths"]
                                   and s.get("inside_x_axis", True) and s.get("inside_y_axis", True) for s in series)
        path = self.figures / (key + ".png")
        figure.savefig(path, dpi=240, facecolor="white")
        plt.close(figure)
        with Image.open(path) as im:
            im.verify()
        with Image.open(path) as im:
            dimensions = im.size
            dpi = im.info.get("dpi", (0, 0))[0]
        self.audit[key] = {"status": "PASS" if good and dimensions[0] >= 1200 and 200 <= dpi <= 300 else "FAIL",
                           "sha256": sha256(path), "dimensions": dimensions, "dpi": dpi, "series": series,
                           "source_hashes": {n: sha256(self.tables / (n + ".csv")) for n in sources},
                           "visual_status": "NOT_VERIFIED"}

    def cvp(self):
        rows = self.rows("cvp_curve")
        th = {r["metric"]: r for r in self.rows("thresholds")}
        vol = num(rows, "volume", 1000)
        feasible = np.array([r["feasible"] == "True" for r in rows])
        capacity = vol[feasible].max()
        fig, axes = plt.subplots(1, 2, figsize=(8.1, 3.25), layout="constrained")
        for ax, keys, labels in zip(axes, (("ebitda", "full_profit"), ("npv", "npv_no_refund")),
                                    (("EBITDA", "После аннуитета"), ("NPV с налоговым щитом", "Без немедленного возмещения"))):
            for key, name, color in zip(keys, labels, COLORS):
                values = num(rows, key, 1e6)
                ax.plot(vol[feasible], values[feasible], color=color, label=name)
                if (~feasible).any():
                    mask = ~feasible | (vol == capacity)
                    ax.plot(vol[mask], values[mask], color=color, ls="--", lw=1)
            ax.axvline(capacity, color="#805444", ls=":", label="Мощность")
            ax.axhline(0, color="#2c3542", lw=.8)
            ax.set_xlabel("Объём, тыс. т/год")
            ax.legend(loc="lower right", fontsize=7)
        axes[0].set_ylabel("Результат, млн USD/год")
        axes[1].set_ylabel("NPV, млн USD")
        checks = [np.all(np.diff(vol) > 0)]
        for name, label, ax, key, color in (
            ("cash", "Денежная BE", axes[0], "ebitda", COLORS[0]),
            ("full", "Полная BE", axes[0], "full_profit", COLORS[1]),
            ("npv", "Финансовая BE", axes[1], "npv", COLORS[0]),
        ):
            if th[name]["value"] and float(th[name]["value"]) >= 0:
                x = float(th[name]["value"]) / 1000
                idx = np.argmin(abs(vol - x))
                y = num(rows, key, 1e6)[idx]
                checks.append(abs(vol[idx] - x) < 1e-10 and abs(y) < 1e-7)
                ax.scatter(x, y, edgecolor=color, facecolor="white" if x > capacity else color, zorder=5)
                ax.annotate(label, (x, y), xytext=(-4, 10 if name != "full" else -14),
                            textcoords="offset points", ha="right", fontsize=7)
        self.save(fig, "01_cvp", "1. Безубыточность и инвестиционная стоимость",
                  ("cvp_curve", "thresholds"), checks)

    def cobalt(self):
        rows = self.rows("cobalt_curve")
        spot = float(next(r for r in self.rows("material_balance") if r["product"] == "Co")["spot_usd_per_t_product"]) / 1000
        fig, axes = plt.subplots(1, 2, figsize=(8.1, 3.25), sharey=True, layout="constrained")
        checks = []
        for ax, (pool, name) in zip(axes, (("annuity", "Управленческий пул"), ("depreciation", "Пул с амортизацией"))):
            ax.set_title(name)
            for (key, label), color in zip(METHODS.items(), COLORS):
                series = [r for r in rows if r["pool"] == pool and r["method"] == key and r["co_cost"]]
                x, y = num(series, "co_price", 1000), num(series, "co_cost")
                if len(x):
                    ax.plot(x, y, color=color, label=label)
                    checks.append(bool(np.all(np.diff(x) > 0)))
            ax.axvline(spot, color="#51495c", ls=":", label="Базовая цена")
            ax.axhline(0, color="#2c3542", lw=.8)
            ax.set_xlabel("Цена Co, USD/кг")
            ax.set_ylabel("Себестоимость Co, USD/кг")
        handles, labels = axes[1].get_legend_handles_labels()
        axes[1].legend(handles, labels, loc="upper left", fontsize=7)
        self.save(fig, "02_cobalt", "2. Себестоимость кобальта при изменении цены",
                  ("cobalt_curve", "material_balance"), checks)

    def margins(self):
        rows = self.rows("allocation")
        fig, axes = plt.subplots(1, 2, figsize=(8.1, 3.0), sharey=True, layout="constrained")
        checks = []
        for ax, (pool, title) in zip(axes, (("annuity", "С аннуитетом"), ("depreciation", "С амортизацией"))):
            ax.set_title(title)
            for j, (key, label) in enumerate(METHODS.items()):
                selection = [r for r in rows if r["pool"] == pool and r["method"] == key]
                v = num(selection, "margin_usd_per_t_scrap")
                x = np.arange(3) + (j - 1) * .22
                valid = np.isfinite(v)
                rects = ax.bar(x[valid], v[valid], width=.2, color=COLORS[j], label=label)
                checks.append(all(np.isclose(bar.get_height(), value) for bar, value in zip(rects, v[valid])))
            ax.set_xticks(range(3), ("Ni", "Co", "LCE"))
            ax.axhline(0, lw=.8, color="#2c3542")
            ax.set_xlabel("Товарный продукт")
            ax.set_ylabel("Маржа, USD/т лома")
        axes[0].margins(y=.23)
        axes[1].margins(y=.23)
        axes[0].legend(fontsize=7, loc="upper right", framealpha=1)
        self.save(fig, "03_margins", "3. Маржа продукции после распределения", ("allocation",), checks)

    def logistics(self):
        rows, points = self.rows("logistics_curve"), self.rows("key_points")
        q = num(rows, "q", .01)
        fig, axes = plt.subplots(1, 3, figsize=(8.1, 3.1), layout="constrained")
        by_kind = {r["name"]: float(r["x"]) * 100 for r in points if r["series"] == "logistics" and r["x"]}
        cap, free = by_kind.get("capacity", 100), by_kind.get("free")
        targets = sorted({value for key, value in by_kind.items() if key.startswith("target")})
        checks = [np.all(np.diff(q) > 0), q.max() < 100]
        for ax, key, label, scale in zip(axes, ("cost", "profit", "lambda_t_conditional"),
                                        ("Сбор, тыс. USD/т", "Прибыль, млн USD/год", "Условная λ, тыс. USD/т"),
                                        (1000, 1e6, 1000)):
            ax.axvspan(cap, 100, color="#fce5da", alpha=.65)
            ax.plot(q, num(rows, key, scale), color=COLORS[0], lw=1.8)
            ax.axvline(cap, color="#805444", ls=":", label="Мощность")
            if free is not None:
                ax.axvline(free, color=COLORS[1], ls="--", label="Свободный оптимум")
            for t in targets:
                ax.axvline(t, color=COLORS[2], lw=1, alpha=.8, label=f"Норматив {t:.0f} %")
            ax.axvline(100, color="#252c38", ls=":", label="Граница q = 1")
            ax.set_xlim(0, 102)
            ax.set_xlabel("Доля сбора, %")
            ax.set_ylabel(label)
        axes[1].legend(fontsize=6.4, loc="lower left")
        self.save(fig, "04_logistics", "4. Нелинейная стоимость сбора и предел мощности",
                  ("logistics_curve", "key_points"), checks)

    def risk(self):
        hist, risk = self.rows("risk_histogram"), self.rows("risk")
        euler = next(r for r in risk if r["scheme"] == "euler")
        toll = next(r for r in risk if r["scheme"] == "toll")
        fig, ax = plt.subplots(figsize=(8.1, 3.1), layout="constrained")
        checks = []
        tail = ax.inset_axes([.58, .18, .39, .39])
        leftmost = min(float(row["left"]) for row in hist) / 1e6
        right_tail = min(0, float(euler["var"]) / 1e6 * .72)
        zoom = leftmost < right_tail
        if not zoom:
            tail.remove()
        for color, scheme in zip(COLORS, ("euler", "marginal_exact", "strict_exact")):
            rows = [h for h in hist if h["scheme"] == scheme]
            x = np.r_[num(rows, "left", 1e6), float(rows[-1]["right"]) / 1e6]
            counts = num(rows, "count")
            drawn = ax.stairs(counts, x, label=SCHEMES[scheme], color=color, lw=1.5)
            checks.append(bool((np.diff(x) > 0).all()
                               and np.array_equal(drawn.get_data().values, counts)
                               and np.array_equal(drawn.get_data().edges, x)))
            if zoom:
                mask = x[:-1] < right_tail
                tail.stairs(counts[mask], x[:int(sum(mask)) + 1], color=color, lw=1)
        for name, raw, color, style in (
            ("VaR₉₅ Эйлера", euler["var"], "#992633", "--"),
            ("CVaR₉₅ Эйлера", euler["cvar"], "#992633", ":"),
            ("Толлинг, фикс. EBITDA", toll["mean"], "#583692", "-."),
            ("Нулевой результат", "0", "#465365", "-"),
        ):
            ax.axvline(float(raw) / 1e6, color=color, ls=style, lw=1.25, label=name)
            if zoom and leftmost <= float(raw) / 1e6 <= right_tail:
                tail.axvline(float(raw) / 1e6, color=color, ls=style, lw=1)
        if zoom:
            tail.set_xlim(leftmost, right_tail)
            tail.set_title("Нижний хвост", fontsize=7)
            tail.tick_params(labelsize=6)
            tail.set_ylabel("Частота", fontsize=6)
            tail.grid(alpha=.2)
        ax.legend(ncol=2, fontsize=7)
        ax.set_xlabel("EBITDA, млн USD/год")
        ax.set_ylabel("Число сценариев")
        self.save(fig, "05_risk", "5. Распределение EBITDA и нижний хвост",
                  ("risk_histogram", "risk"), checks)

    def contracts(self):
        risk = self.rows("risk")
        cash = self.rows("cash_flows")
        fig, (a, b) = plt.subplots(1, 2, figsize=(8.1, 3.05), layout="constrained")
        npvs = [sum(num(cash, key, 1e6)) for key in ("pv_merchant", "pv_toll")]
        rects = a.bar(("Merchant", "Толлинг"), npvs, color=COLORS[:2])
        a.bar_label(rects, labels=[f"{x:.1f}".replace(".", ",").replace("-", "−") for x in npvs],
                    padding=2, fontsize=8)
        a.margins(y=.15)
        a.set_xlabel("Контракт")
        a.set_ylabel("NPV, млн USD")
        y = np.arange(len(risk))
        b.scatter(num(risk, "var", 1e6), y + .12, color=COLORS[0], marker="o", label="VaR₉₅")
        b.scatter(num(risk, "cvar", 1e6), y - .12, color=COLORS[2], marker="s", label="CVaR₉₅")
        b.set_yticks(y, [SCHEMES[r["scheme"]] for r in risk])
        b.axvline(0, color="#465365", lw=.8)
        b.set_xlabel("EBITDA, млн USD/год")
        b.set_ylabel("Схема")
        b.legend(fontsize=7)
        self.save(fig, "06_contracts", "6. Инвестиционная стоимость и хвостовой риск",
                  ("cash_flows", "risk"), [bool(np.all(num(risk, "cvar") <= num(risk, "var")))])

    def build(self, has_risk):
        self.cvp()
        self.cobalt()
        self.margins()
        self.logistics()
        if has_risk:
            self.risk()
            self.contracts()
        write_json(self.output / "plot_validation.json", self.audit)
        return self.audit
