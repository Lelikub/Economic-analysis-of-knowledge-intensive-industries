from types import MappingProxyType

import numpy as np
from scipy.special import ndtri

from ..models import RiskResult, RiskStats
from .cvp import CVPCalculator


class LogPriceUnavailable(ValueError):
    """Цена вне области логарифма, детерминированные блоки остаются доступны."""


def immutable(values):
    contiguous = np.ascontiguousarray(values, dtype=np.float64)
    return np.frombuffer(contiguous.tobytes(), dtype=np.float64).reshape(contiguous.shape)


def risk_stats(values, rng):
    size = values.size
    if np.all(values == values[0]):
        value = float(values[0])
        return RiskStats(value, value, 0.0, float(value < 0), value, value, size,
                         (value, value), (value, value))
    var = float(np.quantile(values, .05, method="linear"))
    tail = values[values <= var]
    # Distribution-free order-statistic band for VaR, bootstrap percentile band for CVaR.
    rank = .05 * size
    margin = ndtri(.975) * np.sqrt(size * .05 * .95)
    sorted_values = np.sort(values)
    low = max(0, int(np.floor(rank - margin)) - 1)
    high = min(size - 1, int(np.ceil(rank + margin)) - 1)
    boot_cvar = []
    for _ in range(400):
        replica = rng.choice(values, size=size, replace=True)
        edge = np.quantile(replica, .05, method="linear")
        boot_cvar.append(replica[replica <= edge].mean())
    return RiskStats(
        float(values.mean()), float(np.median(values)), float(values.std(ddof=1)),
        float(np.mean(values < 0)), var, float(tail.mean()), tail.size,
        (float(sorted_values[low]), float(sorted_values[high])),
        tuple(map(float, np.quantile(boot_cvar, [.025, .975]))),
    )


def simulate(base, cvp, seed):
    p, m = base.plant, base.market
    if min(m.prices) <= 0:
        raise LogPriceUnavailable("ln(spot) требует положительной цены")
    generator = np.random.default_rng(seed)
    normals = generator.standard_normal((m.samples, 3))
    r = np.asarray(m.correlation)
    k, mu, sigma = map(np.asarray, (m.k, m.mu, m.sigma))
    z = normals @ np.linalg.cholesky(r).T
    x0 = np.log(m.prices)
    euler = np.exp(x0 + k * (mu - x0) * m.dt + sigma * np.sqrt(m.dt) * z)
    exact_factor = np.sqrt(-np.expm1(-2 * k * m.dt) / (2 * k))
    exact_mean = mu + (x0 - mu) * np.exp(-k * m.dt)
    marginal = np.exp(exact_mean + sigma * exact_factor * z)
    rate = k[:, None] + k
    q = r * np.outer(sigma, sigma) * (-np.expm1(-rate * m.dt)) / rate
    active = sigma > 0
    strict_shocks = np.zeros_like(normals)
    if active.any():
        strict_shocks[:, active] = normals[:, active] @ np.linalg.cholesky(q[np.ix_(active, active)]).T
    strict = np.exp(exact_mean + strict_shocks)
    if not all(np.isfinite(x).all() and (x > 0).all() for x in (euler, marginal, strict)):
        raise ArithmeticError("OU: переполнение, потеря положительности или неконечные цены")
    volume = m.volume
    ebitdas = {}
    # Prescribed market-value hedge and shared operating perimeter.
    nonmetal = cvp.side - p.variable - p.c0 - p.adr
    for scheme, prices in (("euler", euler), ("marginal_exact", marginal), ("strict_exact", strict)):
        metal = (prices @ np.asarray(cvp.masses)) * (1 + m.premium)
        ebitdas[scheme] = immutable(((1 - m.alpha) * metal + nonmetal) * volume - p.fixed)
    toll = (m.fee + cvp.side - p.variable) * volume - p.fixed
    ebitdas["toll"] = immutable(np.full(m.samples, toll))
    rng_boot = np.random.default_rng(np.random.SeedSequence([seed, 1]))
    risks = {name: risk_stats(values, rng_boot) for name, values in ebitdas.items()}
    fee_cash = p.variable - cvp.side + p.fixed / volume
    fee_npv = None if p.t == 1 else fee_cash + (
        cvp.depreciation + (cvp.annuity - cvp.depreciation) / (1 - p.t)
    ) / volume
    toll_fcf = CVPCalculator.cash_flow(toll, cvp.depreciation, p.t)
    toll_npv = toll_fcf * cvp.af - p.capex
    return RiskResult(
        immutable(euler), immutable(marginal), immutable(strict), immutable(z),
        immutable(np.corrcoef(z, rowvar=False)), immutable(q),
        MappingProxyType(ebitdas), MappingProxyType(risks),
        tuple(map(float, np.sqrt(m.dt) / exact_factor - 1)),
        tuple(map(float, euler.min(axis=0))), tuple(map(float, euler.max(axis=0))),
        fee_cash, fee_npv, cvp.npv, toll_npv, toll_fcf, seed,
    )
