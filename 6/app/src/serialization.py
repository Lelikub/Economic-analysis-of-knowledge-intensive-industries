import csv
import hashlib
import json
from collections.abc import Mapping
from dataclasses import fields, is_dataclass
from pathlib import Path

import numpy as np

from .models import PRODUCTS


def sha256(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def plain(value):
    if is_dataclass(value):
        return {f.name: plain(getattr(value, f.name)) for f in fields(value)}
    if isinstance(value, Mapping):
        return {k: plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [plain(x) for x in value]
    if isinstance(value, np.ndarray):
        return value.tolist()
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, Path):
        return str(value)
    return value


def write_json(path, data):
    path.write_text(json.dumps(plain(data), ensure_ascii=False, allow_nan=False, indent=2) + "\n", encoding="utf-8")


def write_csv(path, rows, header=None):
    rows = iter(rows)
    first = next(rows, None)
    keys = header if header is not None else tuple(first or ())
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, keys)
        writer.writeheader()
        if first is not None:
            writer.writerow(first)
        writer.writerows(rows)


def read_csv(path):
    with path.open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def export_results(out, inputs, result):
    tables = out / "tables"
    tables.mkdir(exist_ok=True)
    cvp, risk = result.cvp, result.risk
    metrics = {
        "input": inputs, "cvp": cvp, "allocation": result.allocation, "logistics": result.logistics,
        "stress": result.stress, "block_errors": result.block_errors,
        "risk": None if risk is None else {
            name: getattr(risk, name) for name in (
                "risks", "sigma_inflation", "sample_correlation", "exact_covariance", "sample_price_min",
                "sample_price_max", "fee_cash", "fee_npv", "merchant_npv", "toll_npv", "toll_fcf", "seed",
            )
        },
    }
    write_json(out / "metrics.json", metrics)
    for name, curve in result.curves.items():
        write_csv(tables / f"{name}.csv", curve)
    write_csv(tables / "key_points.csv", result.key_points)
    write_csv(tables / "material_balance.csv", ({
        "product": metal, "elemental_t_per_t": cvp.elemental_masses[i], "product_t_per_t": cvp.masses[i],
        "spot_usd_per_t_product": inputs.market.prices[i], "revenue_usd_per_t_scrap": cvp.revenues[i],
    } for i, metal in enumerate(PRODUCTS)))
    write_csv(tables / "thresholds.csv", (
        {"metric": name, **plain(th)} for name, th in (*cvp.break_evens.items(), *cvp.thresholds.items())
    ))
    write_csv(tables / "allocation.csv", ({
        "pool": pool.name, "method": method.name, "basis": method.basis, "product": metal,
        "pool_net_usd_per_t": pool.value, "cost_usd_per_t_scrap": method.costs[i],
        "cost_usd_per_kg_product": method.costs_per_kg[i], "cost_share": method.shares[i],
        "margin_usd_per_t_scrap": method.margins[i], "credits_usd_per_t_scrap": method.credits,
        "profit_usd_per_t_scrap": method.profit, "warning": method.warning,
    } for pool in result.allocation.pools for method in pool.methods for i, metal in enumerate(PRODUCTS)))
    write_csv(tables / "regulatory.csv", (plain(row) for row in result.logistics.regulations))
    write_csv(tables / "stress.csv", ({"test": tc, "metric": key, "value": val}
              for tc, block in result.stress.items() for key, val in block.items()))
    p = inputs.plant
    rows = [{"year": 0, "ebitda": None, "depreciation": None, "fcf": -p.capex,
             "pv_merchant": -p.capex, "fcf_toll": None, "pv_toll": -p.capex if risk else None}]
    toll_fcf = risk.toll_fcf if risk else None
    for year in range(1, p.n + 1):
        divisor = (1 + p.r) ** year
        rows.append({"year": year, "ebitda": cvp.ebitda, "depreciation": cvp.depreciation,
                     "fcf": cvp.fcf, "pv_merchant": cvp.fcf / divisor,
                     "fcf_toll": toll_fcf, "pv_toll": toll_fcf / divisor if risk else None})
    write_csv(tables / "cash_flows.csv", rows)
    if risk is not None:
        export_simulation(tables, risk)
    return metrics


def export_simulation(tables, risk):
    prices = (("euler", risk.euler), ("marginal_exact", risk.marginal_exact), ("strict_exact", risk.strict_exact))
    write_csv(tables / "mc_scenarios.csv", (
        {
            "scenario": index + 1,
            **{f"price_{scheme}_{metal}": matrix[index, j] for scheme, matrix in prices
               for j, metal in enumerate(PRODUCTS)},
            **{f"z_{metal}": risk.shocks[index, j] for j, metal in enumerate(PRODUCTS)},
            **{f"ebitda_{key}": values[index] for key, values in risk.ebitdas.items()},
        }
        for index in range(risk.euler.shape[0])
    ))
    write_csv(tables / "risk.csv", ({"scheme": name, **plain(stat)} for name, stat in risk.risks.items()))
    hist = []
    # Shared bins across the stochastic curves, spanning every one of their observations.
    simulations = {k: v for k, v in risk.ebitdas.items() if k != "toll"}
    edges = np.histogram_bin_edges(np.concatenate(tuple(simulations.values())), bins=65)
    for key, values in simulations.items():
        counts, _ = np.histogram(values, bins=edges)
        hist.extend({"scheme": key, "left": left, "right": right, "count": int(count)}
                    for left, right, count in zip(edges[:-1], edges[1:], counts))
    write_csv(tables / "risk_histogram.csv", hist)
