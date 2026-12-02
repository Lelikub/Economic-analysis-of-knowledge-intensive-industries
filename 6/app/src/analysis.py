from dataclasses import dataclass


def fmt(value, decimals=2):
    if value is None:
        return "н/д"
    return f"{value:,.{decimals}f}".replace(",", " ").replace(".", ",").replace("-", "−")


def pct(value, decimals=1):
    return "н/д" if value is None else fmt(100 * value, decimals) + " %"


def mln(value, decimals=2):
    return "н/д" if value is None else fmt(value / 1_000_000, decimals)


@dataclass(frozen=True, slots=True)
class Analysis:
    recommendation: str
    cvp: str
    allocation: str
    margins: str
    logistics: str
    risk: str
    contracts: str
    stresses: tuple[str, ...]


class AnalysisBuilder:
    def build(self, data, result):
        c, lg, risk = result.cvp, result.logistics, result.risk
        p, m = data.plant, data.market
        if risk is None:
            recommendation = "Инвестиционное решение требует оценки товарного риска."
        elif c.npv < 0 and risk.toll_npv < 0:
            recommendation = "Отложить инвестиционное решение. При исходных условиях NPV отрицательна для обеих моделей."
        else:
            recommendation = "Вынести модель с неотрицательной NPV на рассмотрение с учётом хвоста EBITDA и ограничений мощности."
        cash = c.break_evens["cash"]
        finance = c.break_evens["npv"]
        cvp = (
            f"На номинале EBITDA NMC 811 равна {mln(c.ebitda)} млн USD/год, NPV — {mln(c.npv)} млн USD. "
            f"Удельная маржа {fmt(c.cm)} USD/т покрывает {pct((c.cm * p.capacity) / p.fixed) if p.fixed else 'н/д'} постоянных затрат. "
            f"Денежный порог — {fmt(cash.value, 0)} т/год, финансовый — {fmt(finance.value, 0)} т/год. "
            f"Мощность {fmt(p.capacity, 0)} т/год {'ниже денежного порога' if cash.value is not None and not cash.feasible else 'сопоставлена с порогами в таблице'}. "
            f"Без немедленного налогового возмещения NPV составляет {mln(c.npv_no_refund)} млн USD."
        )
        pool = result.allocation.pools[1]
        methods = pool.methods
        allocation = (
            f"В учебной версии с амортизацией себестоимость Co равна {fmt(methods[0].costs_per_kg[1])}, "
            f"{fmt(methods[1].costs_per_kg[1])} и {fmt(methods[2].costs_per_kg[1])} USD/кг по трём методам. "
            "Массовая база даёт одинаковую стоимость килограмма. Стоимостная база перераспределяет пул "
            "по ценности продуктов. При методе попутной продукции выручка Ni и LCE уменьшает остаток Co."
        )
        margins = (
            f"Массовый метод даёт маржу LCE {fmt(methods[0].margins[2])} USD/т входа при марже Co "
            f"{fmt(methods[0].margins[1])} USD/т. Внутри каждого пула метод меняет оценку продукта, "
            f"а совокупный результат при полной продаже остаётся {fmt(methods[0].profit)} USD/т "
            f"в учётном пуле и {fmt(result.allocation.pools[0].methods[0].profit)} USD/т в управленческом."
        )
        first, last = lg.regulations[0], lg.regulations[-1]
        logistics = (
            f"Свободный максимум при q = {pct(lg.q_free, 2)}. При q = {pct(first.qmin, 0)} нормативное "
            f"бремя равно {mln(first.burden)} млн USD/год, локальная цена — {fmt(first.lambda_t)} USD/т. "
            f"В последнем горизонте требуется {fmt(last.volume, 0)} т/год при дефиците мощности {fmt(last.expansion_tons, 0)} т/год. "
            f"При модельном расширении предельная цена составит {fmt(last.expanded_lambda_t)} USD/т. "
            "Рост затрат сбора делает принуждение всё дороже по мере приближения к q = 1."
        )
        if risk is None:
            risk_text = "OU недоступен для этих входов. Подробности в журнале верификации."
            contracts = "Сравнение хвостовых рисков требует положительных начальных цен."
        else:
            e, t = risk.risks["euler"], risk.risks["toll"]
            risk_text = (
                f"В Euler-OU вероятность отрицательной EBITDA — {pct(e.probability_negative, 2)}, "
                f"VaR₉₅ — {mln(e.var)} млн, CVaR₉₅ — {mln(e.cvar)} млн USD/год "
                f"по {e.tail_count} наблюдениям. 95%-й интервал VaR — {mln(e.var_ci[0])}…{mln(e.var_ci[1])} млн USD/год. "
                "Плавающие payables смягчают ценовой шок. Толлинг с фиксированными входами даёт одно значение EBITDA."
            )
            contracts = (
                f"При ставке {fmt(m.fee, 0)} USD/т толлинг даёт EBITDA и CVaR₉₅ "
                f"{mln(t.mean)} млн USD/год, NPV {mln(risk.toll_npv)} млн USD. "
                f"Ставка EBITDA = 0 равна {fmt(risk.fee_cash)} USD/т, финансовый порог — {fmt(risk.fee_npv)} USD/т. "
                f"Условия пересмотра — закрепить тариф и объём, проверить собираемость сырья и "
                f"повторить NPV на подтверждённом периметре затрат."
            )
        a, b, e, z = (result.stress["TC-0" + str(i)] for i in range(1, 5))
        stress = (
            f"При падении цен на 60 % cm = {fmt(a['cm'])} USD/т и q* = {pct(a['q_free'], 0)}. "
            f"Операционный дефицит на номинале {mln(a['gap_nom'])} млн USD/год, при условном сборе "
            f"{pct(a['q_ref'], 0)} — {mln(a['gap_q73'])} млн USD/год. "
            f"Плавающие payables компенсируют {fmt(a['payable_relief'])} USD/т падения выручки.",
            f"При LFP cm = {fmt(b['cm'])} USD/т. Минимальная РОП {fmt(b['subsidy_cm'])} USD/т "
            f"для cm ≥ 0 и {fmt(b['subsidy_ebitda'])} USD/т для EBITDA ≥ 0 на номинале. Себестоимость Ni и Co н/д.",
            f"При росте c₀ до {fmt(e['c0'], 0)} USD/т и фиксированном q потери "
            f"{mln(e['loss'])} млн USD/год. Условная предельная цена "
            f"{fmt(e['lambda_cond_t'])} USD/т, с расширением — {fmt(e['lambda_full_t'])} USD/т.",
            f"При M = {fmt(z['metal_value'], 0)} USD/т и наличии масс аллокация NRV переходит на массу. "
            "Для нулевых масс удельная себестоимость н/д. Нулевая цена блокирует логарифм OU, q = 1 исключён из области.",
        )
        return Analysis(recommendation, cvp, allocation, margins, logistics, risk_text, contracts, stress)
