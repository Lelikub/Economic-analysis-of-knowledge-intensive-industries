import math

import numpy as np


def nonnegative(values, label):
    if not all(math.isfinite(value) and value >= 0 for value in values):
        raise ValueError(f"{label}: требуются конечные неотрицательные значения")


def fractions(values, label):
    if not all(0 <= value <= 1 for value in values):
        raise ValueError(f"{label}: доля должна лежать в [0, 1]")


def validate_input(data):
    p, m = data.plant, data.market
    warnings = []
    nonnegative((p.capex, p.fixed, p.variable, p.scrap, p.avoided, p.carbon_price, p.subsidy, p.c0, p.adr), "Параметры завода")
    nonnegative((*m.prices, m.fee, m.premium, *m.sigma), "Рынок")
    fractions((p.t, p.kappa, m.alpha, m.stress_q), "Налог, κ, α и стресс q")
    if not (-1 < p.r and math.isfinite(p.r) and p.waste > 0 and p.capacity > 0 and p.n > 0
            and m.dt > 0 and m.seed >= 0 and m.samples >= 2 and p.currency == "USD"):
        raise ValueError("Неверная размерность или диапазон W, Vcap, n, r, dt, N, seed, currency")
    if not math.isclose(m.volume, p.capacity, rel_tol=0, abs_tol=1e-9):
        raise ValueError("Объём Monte-Carlo должен совпадать с Vnom")
    if not all(0 < k * m.dt < 1 for k in m.k) or not all(map(math.isfinite, m.mu)):
        raise ValueError("OU требует конечные μ и 0 < k·dt < 1")
    for chem in data.chemistries:
        fractions((chem.beta, *chem.grades, *chem.yields), "Химический состав")
        ni, co, li = chem.factors
        if sum(chem.grades) > 1 or ni != 1 or co != 1 or not 5.3 <= li <= 5.35:
            raise ValueError("Сумма массовых долей или коэффициент единственной Li→LCE конверсии")
    for row in data.regulations:
        fractions((row.qmin, *row.recovery, *row.content), "Норматив")
        if row.qmin == 1 or row.year <= 0:
            raise ValueError("Норматив требует q < 1 и положительный год")
    if m.stress_q >= 1:
        raise ValueError("Стресс требует q < 1")
    r = np.asarray(m.correlation)
    if (r.shape != (3, 3) or not np.isfinite(r).all() or (abs(r) > 1).any()
        or not np.allclose(r, r.T, atol=1e-12, rtol=0)
        or not np.allclose(np.diag(r), 1, atol=1e-12, rtol=0)):
        raise ValueError("R: симметрия, единичная диагональ и допустимые корреляции обязательны")
    try:
        l = np.linalg.cholesky(r)
    except np.linalg.LinAlgError as err:
        raise ValueError("R: матрица должна быть положительно определённой") from err
    if not np.allclose(l @ l.T, r, rtol=0, atol=1e-12):
        raise ValueError("R: факторизация Холецкого не реконструирует вход")
    if any(price == 0 for price in m.prices):
        warnings.append("Нулевая цена допустима детерминированно. OU блокируется из-за ln(0).")
    if p.capacity > p.waste:
        warnings.append("Установленная мощность превышает доступный региональный поток.")
    if p.t == 1:
        warnings.append("При t=1 операционные пороги NPV могут отсутствовать.")
    return warnings
