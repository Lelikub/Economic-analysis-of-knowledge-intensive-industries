from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

from .analysis import fmt, mln, pct
from .models import PRODUCTS

REPORTS = ("Отчет_ЭА_6_полный", "Доклад_руководству_ЭА_6")
LABELS = {"mass": "Массовый", "nrv": "По стоимости реализации", "by_product": "Попутной продукции"}
BE = {"cash": "Денежная", "full": "Полная", "npv": "Финансовая"}
THRESHOLDS = {
    "alpha": "Максимальная доля payables α", "subsidy": "Минимальная субсидия РОП",
    "premium": "Премия, включая в payables", "premium_sales_only": "Премия, только выручка",
    "capex": "CAPEX, алгебраический предел",
}
FIGURES = {
    1: ("01_cvp", "Безубыточность и NPV по объёму. Пунктир за мощностью обозначает условное продолжение."),
    2: ("02_cobalt", "Себестоимость Co по цене реализации, с аннуитетом и с амортизацией."),
    3: ("03_margins", "Маржа Ni, Co и LCE. В методе попутной продукции Ni и LCE учтены как кредиты."),
    4: ("04_logistics", "Затраты, прибыль и теневая цена сбора. В затенённой области цена условна и рассчитана без ограничения мощности."),
    5: ("05_risk", "Годовая EBITDA из OU. Толлинг показан вертикальным маркером фиксированного результата."),
    6: ("06_contracts", "Сопоставление контрактов по NPV и схем OU по VaR₉₅ и CVaR₉₅."),
}


class ReportBuilder:
    def __init__(self, directory, template, data, results, analysis):
        self.directory = directory
        self.template = template
        self.p = data.plant
        self.m = data.market
        self.data = data
        self.c = results.cvp
        self.res = results
        self.a = analysis

    def start(self, memo):
        self.doc = Document(self.template)
        body = self.doc.element.body
        paragraphs = self.doc.paragraphs
        if memo:
            keep = set()
        else:
            # Preserve the template's cover and remove its instructional body.
            end = next(i for i, paragraph in enumerate(paragraphs) if paragraph.style.name == "Heading 1")
            keep = {p._p for p in paragraphs[:end]}
        for node in tuple(body):
            if node not in keep and node.tag != qn("w:sectPr"):
                body.remove(node)
        if not memo:
            substitutions = {"[N]": "6", "[НАЗВАНИЕ ПРАКТИЧЕСКОЙ РАБОТЫ]": "Экономика рециклинга и Monte-Carlo",
                             "[ОБЪЕКТ ИССЛЕДОВАНИЯ]": self.p.facility, "[ГОРОД], [ГОД]": "Москва, 2026"}
            for paragraph in self.doc.paragraphs:
                content = paragraph.text
                for old, new in substitutions.items():
                    content = content.replace(old, new)
                if content != paragraph.text:
                    if paragraph.runs:
                        paragraph.runs[0].text = content
                        for run in paragraph.runs[1:]:
                            run.text = ""
                    else:
                        paragraph.add_run(content)
        self.doc.core_properties.title = "Экономика рециклинга и Monte-Carlo"
        self.doc.core_properties.subject = "Практическая работа №6"
        self.doc.core_properties.author = "Экономический анализ наукоёмких производств"
        normal = self.doc.styles["Normal"]
        normal.font.name = "Arial"
        normal.font.size = Pt(10 if memo else 10.5)
        normal.paragraph_format.space_after = Pt(6)
        normal.paragraph_format.line_spacing = 1.12
        normal.paragraph_format.widow_control = True
        normal.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
        for name, size in (("Title", 24), ("Heading 1", 17), ("Heading 2", 12)):
            style = self.doc.styles[name]
            style.font.name = "Arial"
            style.font.size = Pt(size)
            style.font.color.rgb = RGBColor.from_string("163D55")
            style.paragraph_format.keep_with_next = True
            style.paragraph_format.space_after = Pt(7)
            style.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
        self.doc.styles["List Bullet"].paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
        self.tab_number = 0
        self.fig_number = 0

    def section(self, title, new_page=True):
        p = self.doc.add_heading(title, level=1)
        if new_page:
            p.paragraph_format.page_break_before = True

    def ptext(self, text):
        self.doc.add_paragraph(text)

    def table(self, title, columns, rows, widths=None):
        self.tab_number += 1
        caption = self.doc.add_paragraph(f"Таблица {self.tab_number}. {title}")
        caption.paragraph_format.keep_with_next = True
        caption.runs[0].bold = True
        table = self.doc.add_table(rows=1, cols=len(columns))
        table.style = "Table Grid"
        table.autofit = False
        if widths:
            for col, w in zip(table.columns, widths):
                col.width = Cm(w)
        trpr = table.rows[0]._tr.get_or_add_trPr()
        trpr.append(OxmlElement("w:tblHeader"))
        for i, values in enumerate((columns, *rows)):
            row = table.rows[0] if i == 0 else table.add_row()
            row._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
            for j, (cell, value) in enumerate(zip(row.cells, values)):
                if widths:
                    cell.width = Cm(widths[j])
                p = cell.paragraphs[0]
                p.paragraph_format.space_before = Pt(2)
                p.paragraph_format.space_after = Pt(2)
                p.paragraph_format.line_spacing = 1.0
                p.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
                run = p.add_run(str(value))
                run.font.name = "Arial"
                run.font.size = Pt(9.1)
                if not i:
                    run.bold = True
                    shade = OxmlElement("w:shd")
                    shade.set(qn("w:fill"), "DDEBF1")
                    cell._tc.get_or_add_tcPr().append(shade)
        self.doc.add_paragraph().paragraph_format.space_after = Pt(0)

    def figure(self, number, width=16.6):
        name, explanation = FIGURES[number]
        path = self.directory / "figures" / (name + ".png")
        if not path.is_file():
            return
        self.fig_number += 1
        p = self.doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_after = Pt(2)
        p.paragraph_format.keep_with_next = True
        p.add_run().add_picture(str(path), width=Cm(width))
        graph_ref = f" График {number} полного отчёта." if number != self.fig_number else ""
        p = self.doc.add_paragraph(f"Рисунок {self.fig_number}. {explanation}{graph_ref}")
        p.paragraph_format.keep_with_next = True
        p.runs[0].italic = True
        p.runs[0].font.size = Pt(9)

    def cvp_section(self, full):
        c, p = self.c, self.p
        if full:
            self.section("2. Маржа и инвестиционная безубыточность")
            self.table("Материальный баланс на 1 т входного лома",
                       ("Продукт", "Элемент, кг", "Товарный продукт, кг", "Цена, USD/т продукта", "Выручка, USD/т лома"),
                       [(metal, fmt(c.elemental_masses[i] * 1000, 3), fmt(c.masses[i] * 1000, 3),
                         fmt(self.m.prices[i], 0), fmt(c.revenues[i])) for i, metal in enumerate(PRODUCTS)],
                       (2.5, 2.8, 3.4, 4, 4.3))
            self.table("Удельный баланс и финансовый результат", ("Статья", "Значение", "Единица"),
                       [(name, fmt(value), "USD/т") for name, value in (
                        ("Металлы M", c.metal_value), ("Плата за лом", -c.payables),
                        ("Лом, РОП, углерод", c.side), ("Углерод в составе доходов", c.carbon),
                        ("Маржа cm", c.cm),
                       )] + [
                           ("Процесс / сбор / ADR", f"{fmt(p.variable,0)} / {fmt(p.c0,0)} / {fmt(p.adr,0)}", "USD/т"),
                           ("CRF / AF", f"{pct(c.crf,3)} / {fmt(c.af,4)}", "доля / годы"),
                           ("Амортизация D / аннуитет", f"{mln(c.depreciation)} / {mln(c.annuity)}", "млн USD/год"),
                           ("EBITDA / FCF", f"{mln(c.ebitda)} / {mln(c.fcf)}", "млн USD/год"),
                           ("NPV на номинале / при V=0", f"{mln(c.npv)} / {mln(c.npv_zero)}", "млн USD"),
                       ], (8.5, 4.8, 3.7))
            self.ptext("mᵢ = β × wᵢ × yᵢ × kᵢ. Масса лития пересчитана в LCE один раз. M = Σmᵢpᵢ. "
                       "cm = (1 − α)M + Rлом + Δe × pC × κ + s − v − c₀ − ADR.")
            self.ptext("D = CAPEX/n. FCF = (EBITDA − D)(1 − t) + D, с одинаковым FCF по годам при фиксированной загрузке. "
                       "NPV учитывает вложение в году 0 и дисконтированные FCF. Аннуитет используется для полного порога.")
            self.section("2.1. Пороги объёма и условий сделки")
        else:
            self.section("1. Пороги безубыточности")
        rows = [
            (BE[key], fmt(th.value, 0), pct(th.value / p.capacity) if th.value is not None else "н/д",
             "Достижима" if th.feasible else "За мощностью / нет корня" if th.value is None else "За мощностью")
            for key, th in c.break_evens.items()
        ]
        self.table("Безубыточность по загрузке", ("Критерий", "Объём, т/год", "К мощности", "Достижимость"),
                   rows, (4.2, 3.6, 3.2, 6))
        t = c.thresholds
        rows = []
        for name, th in t.items():
            if th.unit == "fraction":
                final, delta = pct(th.value, 2), pct(th.delta, 2).replace(" %", " п.п.")
            elif th.unit == "USD":
                final = mln(th.value) + " млн USD" if th.value is not None else "н/д"
                delta = mln(th.delta) + " млн USD" if th.delta is not None else "н/д"
            else:
                final, delta = fmt(th.value) + " USD/т", fmt(th.delta) + " USD/т"
            rows.append((THRESHOLDS[name], final, delta, "В области" if th.feasible else "Вне области"))
        self.table("Однофакторные условия NPV = 0 при номинальном объёме",
                   ("Рычаг", "Порог", "Изменение", "Область"), rows, (6.7, 3.6, 3.5, 3.2))
        self.figure(1)
        self.ptext(self.a.cvp)
        if t["capex"].value is not None and t["capex"].value < 0:
            self.ptext("Даже CAPEX = 0 при прочих исходных условиях не выводит merchant на NPV = 0. "
                       f"Алгебраически потребовалось бы снижение на {mln(-t['capex'].delta)} млн USD. "
                       "Премия показана для двух вариантов закупочного контракта.")
        if full:
            self.ptext("Vcash = F/cm. Vfull = (F + CAPEX × CRF)/cm. "
                       "VNPV = [F + D + (CAPEX × CRF − D)/(1 − t)]/cm. "
                       "Корни проверены численным методом Брента и подстановкой в дисконтированные потоки.")

    def allocation_section(self, full):
        self.section("3. Совместные затраты и IAS 2" if full else "2. Себестоимость и маржа продуктов")
        rows = [(("Аннуитет" if pool.name == "annuity" else "Амортизация"), LABELS[method.name],
                 fmt(pool.value), fmt(method.costs_per_kg[1]), fmt(method.profit))
                for pool in self.res.allocation.pools for method in pool.methods]
        self.table("Распределение при одинаковом периметре реализации",
                   ("Капитал", "Метод", "Пул, USD/т", "Co, USD/кг", "Итог, USD/т"), rows,
                   (3.2, 5.1, 2.9, 2.9, 2.9))
        self.figure(2)
        self.ptext(self.a.allocation)
        self.ptext("Для отчётности обоснован последовательный стоимостный базис. Переход от цены реализации к чистой цене "
                   "требует данных о расходах после разделения. Остатки запасов оцениваются по меньшей из себестоимости и NRV.")
        if full:
            self.section("3.1. Сверка пула и продуктовой маржи")
            rows = []
            for pool in self.res.allocation.pools:
                for method in pool.methods:
                    rows.append((
                        ("Аннуитет" if pool.name == "annuity" else "Амортизация") + " / " + LABELS[method.name],
                        " / ".join(fmt(x) for x in method.costs_per_kg),
                        " / ".join(pct(x) for x in method.shares),
                        fmt(method.credits),
                    ))
            self.table("Аллокация и мост попутной продукции", ("Пул / метод", "USD/кг Ni / Co / LCE",
                       "Доли Ni / Co / LCE", "Кредит Ni + LCE, USD/т"), rows, (6, 4, 4, 3))
            self.figure(3)
            self.ptext(self.a.margins)
            self.ptext("Валовой пул = payables + v + c₀ + ADR + (F + капитал)/Vном. Побочные доходы "
                       "однократно уменьшают пул. Для Co как главного продукта остаток Co + кредит Ni/LCE = чистый пул. "
                       "Значимые Ni и LCE ослабляют обоснованность классификации как попутных продуктов. "
                       "Отрицательный остаток требует пересмотра базы и проверки NRV.")
            self.ptext("При неполной реализации выбор базы меняет запас и момент признания расходов. "
                       "По § 5 EStG принцип Maßgeblichkeit связывает расчёт с правилами немецкого торгового учёта "
                       "с учётом налоговых исключений. Учебная аллокация IAS 2 сама по себе налоговую базу не определяет.")
        else:
            self.ptext(self.a.margins)
            self.ptext("При выборе продуктовой линейки оценивайте потерянную выручку, экономию устранимых затрат "
                       "и выполнение целей извлечения. При неполной продаже выбор аллокации меняет оценку "
                       "запасов и момент признания расходов.")

    def logistics_section(self, full):
        lg = self.res.logistics
        self.section("4. Реверсивная логистика и ограничения мощности" if full else "3. Сбор батарей и предел мощности")
        if full:
            self.ptext(f"m = cm + c₀ = {fmt(lg.m)} USD/т, FC = F + CAPEX × CRF = {mln(lg.fixed)} млн USD/год. "
                       "c(q) = c₀/(1−q), π = qW(m−c(q))−FC. "
                       "π′ = W[m−c₀/(1−q)²], π″ = −2Wc₀/(1−q)³.")
        rows = [(f"{row.year} / {pct(row.qmin, 0)}", fmt(row.volume, 0), pct(row.capacity_usage),
                 mln(row.conditional_profit), mln(row.burden), fmt(row.lambda_t))
                for row in lg.regulations]
        self.table("Норматив, годовая прибыль с аннуитетом и регуляторное бремя",
                   ("Год / сбор", "т/год", "Мощность", "π, млн USD/год", "Бремя, млн USD/год", "λ, USD/т*"),
                   rows, (2.8, 2.6, 2.6, 3.1, 3.3, 2.6))
        self.figure(4)
        self.ptext(self.a.logistics)
        self.ptext("* В таблице λ относится к действующей мощности. Для объёмов сверх мощности прибыль и бремя "
                   "рассчитаны условно, при возможности принять весь объём и до затрат на расширение.")
        first = lg.regulations[0]
        row = lg.regulations[-1]
        self.ptext(f"Расширение на {fmt(row.expansion_tons,0)} т/год требует {mln(row.expansion_capex)} млн USD "
                   f"по среднему CAPEX/мощность. Дополнительный аннуитет {mln(row.expansion_annuity)} млн USD/год. "
                   f"Прибыль при расширении {mln(row.expanded_profit)} млн USD/год.")
        if full:
            self.section("4.1. Теневые цены ограничений и проверка ККТ")
            self.ptext("Теневая цена показывает, как меняется максимальная годовая прибыль при малом изменении "
                       "границы ограничения. Для нормы сбора λq = −dΠ*/dqmin — предельная потеря прибыли "
                       "при ужесточении нормы. Для мощности μ = dΠ*/dVcap — предельный выигрыш от её увеличения "
                       "при фиксированных затратах. Если ограничение имеет запас, его множитель равен нулю.")
            self.table("Теневые цены действующих ограничений и численная проверка",
                       ("Год", "λq, млн USD/год на долю", "λ за п.п., USD/год", "λ за т, USD/т",
                        "μ мощности, USD/т", "Оценка λq по разности"),
                       [(row.year, mln(row.lambda_q, 6), fmt(row.lambda_pp), fmt(row.lambda_t),
                         fmt(row.mu_capacity), mln(row.finite_difference, 6)) for row in lg.regulations],
                       (2, 3.5, 2.9, 2.6, 3, 3))
            self.ptext("Условия ККТ дают −π′−λq+μW = 0. При активной норме и запасе мощности "
                       "λq = −π′(qmin). Перевод единиц даёт λп.п. = λq/100 и λт = λq/W. "
                       "Последний столбец проверяет λq конечной разностью в млн USD/год на единицу доли. "
                       "Допустимость и комплементарность проверены в табличном эталоне.")
            if first.lambda_pp is not None:
                self.ptext(f"При норме {pct(first.qmin, 0)} завод собирает {fmt(first.volume, 0)} т/год "
                           f"при мощности {fmt(self.p.capacity, 0)} т/год. Около этой точки прирост нормы на 1 п.п. "
                           f"({fmt(self.p.waste / 100, 0)} т/год) даёт линейную оценку потери "
                           f"{fmt(first.lambda_pp)} USD/год. Полное бремя {mln(first.burden)} млн USD/год "
                           "измерено от оптимума с учётом мощности как разность годовой прибыли.")
            if row.expanded_lambda_t is not None:
                self.ptext(f"При норме {pct(row.qmin, 0)} действующая мощность не даёт допустимого решения. "
                           f"Без ограничения мощности условная оценка составляет "
                           f"{mln(row.conditional_lambda_q)} млн USD/год на единицу доли, "
                           f"{fmt(row.conditional_lambda_pp)} USD/год за п.п. и "
                           f"{fmt(row.conditional_lambda_t)} USD/т. "
                           f"С аннуитетом расширения она возрастает до {fmt(row.expanded_lambda_t)} USD/т. "
                           "Эта оценка соответствует λт,услов + CRF × CAPEX/Vcap и служит ориентиром для переговоров "
                           "о компенсации за дополнительную тонну. Для всего перехода бюджет оценивается по разности прибыли "
                           "между сценариями с учётом затрат на расширение.")
            self.table("Проверка извлечения NMC 811, порядок Ni / Co / Li",
                       ("Год", "Порог извлечения", "Факт y", "Вторичное содержание"),
                       [(row.year, " / ".join(pct(x,0) for x in row.recovery),
                         " / ".join(pct(x,0) for x in self.data.chemistries[0].yields),
                         " / ".join(pct(x,0) for x in row.content)) for row in lg.regulations], (2.2, 4.4, 4.4, 6))
            self.ptext(f"Численный свободный оптимум {pct(lg.q_numeric, 6)}, аналитический {pct(lg.q_free, 6)}, "
                       f"оптимум с мощностью {pct(lg.q_opt, 6)}, qcap = {pct(lg.q_capacity, 4)}. "
                       f"Максимальная прибыль с мощностью {mln(lg.profit_opt)} млн USD/год.")
            self.ptext(self.recovery_finding() + " Проверка вторичного содержания "
                       "требует состава конечного продукта и подтверждения происхождения сырья. Нормы сбора "
                       "портативных батарей применены к EV-потоку как учебный сценарий.")
        else:
            self.doc.add_heading("Теневая цена сбора", level=2)
            self.ptext("Теневая цена показывает, сколько годовой прибыли теряет завод при небольшом "
                       "ужесточении обязательного норматива сбора.")
            if first.lambda_pp is not None and first.lambda_pp > 0:
                self.ptext(f"Около {pct(first.qmin, 0)} это {fmt(first.lambda_pp / 1_000, 1)} тыс. USD/год "
                           f"за 1 п.п., или {fmt(first.lambda_t)} USD за дополнительную тонну. "
                           "Переход от оптимального сбора без норматива к этой норме снижает "
                           f"годовую прибыль на {mln(first.burden)} млн USD.")
            if first.mu_capacity == 0 and first.capacity_usage < 1:
                self.ptext("При этом объёме остаётся запас мощности, поэтому теневая цена её увеличения равна нулю.")
            if row.expanded_lambda_t is not None:
                self.ptext(f"При {pct(row.qmin, 0)} текущей мощности недостаточно. Условная оценка без её учёта "
                           f"составляет {fmt(row.conditional_lambda_t)} USD/т, с аннуитетом расширения — "
                           f"{fmt(row.expanded_lambda_t)} USD/т. Последнюю величину используйте как ориентир "
                           "при обсуждении компенсации за дополнительную тонну. Бюджет на весь переход "
                           "считайте по разности прибыли сценариев, включая расширение.")
            self.ptext("Нормы сбора портативных батарей применены к EV-потоку как учебный сценарий. "
                       + self.recovery_finding() + " Для проверки вторичного содержания нужны данные "
                       "о составе конечных батарей и происхождении материала.")

    def recovery_finding(self):
        if all(ok is True for row in self.res.logistics.regulations for ok in row.recovery_ok):
            return "NMC 811 достигает файловых порогов извлечения по Ni, Co и Li."
        return "По части целей извлечения NMC 811 требуется дополнительная проверка показателей."

    def risk_section(self, full):
        self.section("5. Ценовой риск и давальческая модель" if full else "4. Контракты и хвост EBITDA")
        risk = self.res.risk
        if risk is None:
            self.ptext(self.a.risk)
            return
        labels = {"euler": "Merchant, Эйлер", "marginal_exact": "Точная, корр. R",
                  "strict_exact": "Точная, ков. Q", "toll": "Толлинг"}
        rows = [(labels[key], mln(x.mean), mln(x.median), mln(x.sigma), pct(x.probability_negative, 2),
                 mln(x.var), mln(x.cvar)) for key, x in risk.risks.items()]
        self.table("Риск EBITDA, млн USD/год, кроме вероятности",
                   ("Схема", "Среднее", "Медиана", "σ", "P(убытка)", "VaR₉₅", "CVaR₉₅"),
                   rows, (4.4, 2.15, 2.15, 1.7, 2.3, 2.15, 2.15))
        self.figure(5)
        self.ptext(self.a.risk)
        self.ptext(self.a.contracts)
        if full:
            self.section("5.1. Чувствительность OU и экономика контракта")
            self.table("Хвосты и 95%-е интервалы, млн USD/год",
                       ("Схема", "Хвост, строк", "Интервал VaR₉₅", "Интервал CVaR₉₅"),
                       [(labels[key], x.tail_count, f"{mln(x.var_ci[0])}…{mln(x.var_ci[1])}",
                         f"{mln(x.cvar_ci[0])}…{mln(x.cvar_ci[1])}") for key, x in risk.risks.items()],
                       (5, 3, 4.5, 4.5))
            self.figure(6)
            self.ptext(f"Эйлер завышает σ логарифмического шага по Ni / Co / LCE на "
                       f"{' / '.join(pct(x, 1) for x in risk.sigma_inflation)}. "
                       f"Точная маргинальная схема даёт CVaR₉₅ {mln(risk.risks['marginal_exact'].cvar)} млн USD/год, "
                       f"многомерная точная — {mln(risk.risks['strict_exact'].cvar)} млн USD/год.")
            self.ptext(f"X₀ = ln(spot), Zcorr = ZLᵀ, X₁ = X₀ + k(μ−X₀)Δt + σ√Δt Zcorr. N = {self.m.samples}, "
                       f"seed = {risk.seed}, Δt = {fmt(self.m.dt, 0)} год, объём {fmt(self.m.volume, 0)} т/год. "
                       "Маргинальная точная схема сохраняет R у стандартизованных инноваций. Q интегрирует "
                       "корреляцию диффузии при разных k. Для всех схем общие независимые случайные числа.")
            self.ptext("Квантиль вычислен линейной интерполяцией, CVaR усредняет все результаты ≤ VaR. "
                       "Интервал VaR получен по порядковым статистикам, интервал CVaR — бутстрэпом из 400 выборок. "
                       "Сравнение NPV использует постоянные spot и fee на общем горизонте. Распределение относится к годовой EBITDA.")
        else:
            self.ptext(f"Риск относится к EBITDA следующего года. NPV сравнивает {self.p.n}-летние потоки "
                       f"при постоянных spot или тарифе, WACC {pct(self.p.r)} и налоге {pct(self.p.t, 0)}. "
                       f"В точной многомерной схеме CVaR₉₅ merchant составляет "
                       f"{mln(risk.risks['strict_exact'].cvar)} млн USD/год. Вывод о существенном ценовом риске сохраняется.")
            self.ptext("Фиксированный тариф переносит ценовой риск на давца, который оплачивает сбор и ADR. "
                       "Положительная EBITDA толлинга зависит от сохранения побочных доходов, объёма и затрат передела.")

    def stress_section(self, full):
        self.section("6. Стресс-тесты и условия пересмотра" if full else "5. Стрессы и действия")
        s1, s2, s3, s4 = self.res.stress.values()
        self.table("База, стресс, изменение и действие",
                   ("Сценарий", "Базис", "Стресс / изменение", "Действие"),
                   [
                       ("TC-01. Цены ×0,4", f"cm {fmt(s1['base_cm'])} USD/т",
                        f"cm {fmt(s1['cm'])} USD/т, Δ {fmt(s1['cm_delta'])}. Дефицит {mln(s1['gap_nom'])} млн USD/год.",
                        "Сохранить формулу плавающей закупочной цены"),
                       ("TC-02. LFP", f"cm {fmt(s2['base_cm'])} USD/т",
                        f"cm {fmt(s2['cm'])} USD/т, Δ {fmt(s2['cm_delta'])}. РОП для EBITDA ≥ 0 — {fmt(s2['subsidy_ebitda'])} USD/т.",
                        "Пересчитать отдельный тариф LFP"),
                       ("TC-03. Сбор ×2,5", f"c₀ {fmt(s3['base_c0'],0)} USD/т",
                        f"c₀ {fmt(s3['c0'],0)} USD/т, Δπ {mln(s3['delta_direct'])} млн USD/год.",
                        "Оценить расширение и компенсацию вместе"),
                       ("TC-04. Нулевые цены", f"M {fmt(s4['base_metal_value'])} USD/т",
                        f"M {fmt(s4['metal_value'],0)}. NRV по массе, OU неприменим.",
                        "Использовать детерминированный стресс"),
                   ], (3.4, 3.2, 5.8, 4.6))
        for text in self.a.stresses:
            self.ptext(text)
        if full:
            self.ptext(f"TC-01. При фиксированной сумме payables операционный дефицит на номинале "
                       f"{mln(s1['fixed_payables_gap'])} млн USD/год. При нормативе вне мощности "
                       f"π с базовым аннуитетом {mln(s1['pi_q73'])} млн USD/год, "
                       f"с аннуитетом расширения {mln(s1['pi_expanded_q73'])} млн USD/год.")
            self.ptext(f"TC-02. Прирост РОП {fmt(s2['subsidy_cm_increment'])} и {fmt(s2['subsidy_ebitda_increment'])} USD/т. "
                       f"TC-03. Новый q* = {pct(s3['q_free'],2)}, дефицит мощности {fmt(s3['capacity_gap'],0)} т/год. "
                       "Δπ = −Δc₀ × W × q/(1−q) подтверждена прямым пересчётом. "
                       f"TC-04. При q = {pct(s4['near_q1'],2)} c(q) = {fmt(s4['near_q1_cost'],0)} USD/т.")
        self.ptext(self.a.recommendation)
        if not full:
            self.ptext(f"Ценность плавающих payables. При TC-01 на номинале годовой операционный дефицит "
                       f"составляет {mln(s1['gap_nom'])} млн USD с плавающей платой за лом и "
                       f"{mln(s1['fixed_payables_gap'])} млн USD с фиксированной суммой платы.")
            self.ptext("Вернуться к проекту после подтверждения тарифа и объёма, источника компенсации сбора "
                       "и отдельного периметра для LFP. При отрицательном NPV сохранить инвестиционный стоп.")

    def full(self, verification):
        self.start(False)
        cover_break = any(p._p.xpath(".//w:br[@w:type='page']") for p in self.doc.paragraphs)
        self.section("1. Цель, данные и контроль качества", new_page=not cover_break)
        self.table("Параметры модели и единицы",
                   ("Группа", "Значение", "Источник"),
                   [
                       ("Площадка", self.p.location, "plant_config.json"),
                       ("CAPEX / F", f"{mln(self.p.capex)} млн USD / {mln(self.p.fixed)} млн USD/год", "plant_config.json"),
                       ("Номинал / регион", f"{fmt(self.p.capacity,0)} / {fmt(self.p.waste,0)} т/год", "plant_config.json"),
                       ("WACC / налог / горизонт", f"{pct(self.p.r)} / {pct(self.p.t)} / {self.p.n} лет", "plant_config.json"),
                       ("Химия и коэффициенты", "NMC 811 и LFP, β, w, y, k", "chemistry_specs.json"),
                       ("Цены, α, тариф, OU", "USD/т продукта и USD/т входа, корреляция Ni / Co / LCE", "market_parameters.json"),
                       ("Горизонты регулирования", ", ".join(str(r.year) for r in self.data.regulations), "regulatory_scenarios.csv"),
                   ], (5.1, 7.2, 4.7))
        self.ptext("Цель — оценить экономику производства вторичных металлов, его ограничения по объёму и "
                   "устойчивость к ценовым, логистическим и технологическим шокам.")
        self.ptext("Структурный контроль проверяет схему, диапазоны, единицы, загрузку объёма и матрицу Холецкого. "
                   "CLI → Controller → Orchestrator → Loader/Validator → CalculationService → верификация → "
                   "таблицы → графики и два отчёта → аудит. Источники и версии зафиксированы хэшами.")
        self.ptext("Налог 30 % — приближение кейса. Углеродный доход с κ отражает условную монетизацию предотвращённых "
                   "выбросов. За предотвращение выбросов завод не получает квоты EUA. РОП и ADR соответствуют файловому периметру.")
        self.cvp_section(True)
        self.allocation_section(True)
        self.logistics_section(True)
        self.risk_section(True)
        self.stress_section(True)
        self.section("7. Верификация, ограничения и источники")
        self.table("Свидетельства расчётов", ("Проверка", "Результат или файл"), [
            ("Независимый эталон Decimal / Brent / CSV", f"{verification.get('PASS', 0)} числовых сверок PASS, "
             f"{verification.get('FAIL', 0)} FAIL. output/Ground_Truth.csv"),
            ("Автоматические тесты", "output/test_results.json, JUnit и stdout/stderr в logs"),
            ("Трассировка требований", "docs/REQUIREMENTS.md, docs/FORMULAS.md, docs/ASSUMPTIONS.md"),
            ("Верификация и целостность", "logs/HARNESS_LOG.csv, output/run_manifest.json"),
            ("Графики и документы", "output/plot_validation.json, output/report_validation.json"),
        ], (6.5, 10.5))
        self.ptext("Преподавательский Ground Truth в поставке отсутствовал. Табличный эталон построен независимо "
                   "по исходным данным. Числовые сверки используют абсолютные допуски в единицах каждой метрики.")
        self.ptext("Основные источники — задание ЭА №6, с. 1–9, лекция 11, слайды 8–10, 12–13, 15–25, "
                   "файлы 6/data и шаблон РХТУ. IAS 2, пп. 9 и 14, § 5 EStG и Regulation (EU) 2023/1542 "
                   "использованы как контекст. Ссылки и различия учебных и нормативных трактовок приведены в docs/ASSUMPTIONS.md.")
        self.ptext("Ограничения — фиксированный объём и годовые расходы, нет цен Fe/P, затрат после разделения, "
                   "учёта остатков и подтверждённого состава конечного продукта. Расширение оценено средним "
                   "CAPEX/мощность. NPV рассчитывается по стационарному контракту, а OU оценивает риск следующего года.")
        path = self.directory / (REPORTS[0] + ".docx")
        self.doc.save(path)
        return path

    def memo(self):
        self.start(True)
        self.doc.add_heading("Рециклинг батарей\nИнвестиционное решение", 0)
        self.ptext(f"{self.p.facility} · Практическая работа №6")
        lead = self.doc.add_paragraph(self.a.recommendation)
        lead.runs[0].bold = True
        r = self.res.risk
        self.table("Экономика на номинальной мощности",
                   ("Показатель", "Merchant", "Толлинг"),
                   [
                       ("NPV, млн USD", mln(self.c.npv), mln(r.toll_npv) if r else "н/д"),
                       ("EBITDA по файловым условиям, млн USD/год", mln(self.c.ebitda), mln(r.risks["toll"].mean) if r else "н/д"),
                       ("CVaR₉₅ EBITDA, млн USD/год", mln(r.risks["euler"].cvar) if r else "н/д", mln(r.risks["toll"].cvar) if r else "н/д"),
                       ("Мощность, т/год", fmt(self.p.capacity,0), fmt(self.p.capacity,0)),
                   ], (9, 4, 4))
        if r and r.toll_npv > self.c.npv and r.risks["toll"].cvar > r.risks["euler"].cvar:
            self.ptext("Толлинг имеет смысл первым вынести на переговоры. При заданных условиях он даёт "
                       "меньший инвестиционный убыток и более устойчивую годовую EBITDA.")
        self.ptext("Условия для инвестиционного комитета")
        alpha = self.c.thresholds["alpha"]
        expansion = max(self.res.logistics.regulations, key=lambda row: row.expansion_tons)
        lfp = self.res.stress["TC-02"]
        gates = []
        if r and r.fee_npv is not None:
            gates.append(f"Толлинг. Проверить возможность ставки от {fmt(r.fee_npv)} USD/т "
                         f"при гарантированных {fmt(self.p.capacity, 0)} т/год. Текущая ставка {fmt(self.m.fee)} USD/т.")
        if alpha.feasible:
            gates.append(f"Merchant. Проверить плату за лом до {pct(alpha.value, 2)} стоимости металлов "
                         f"при текущих {pct(self.m.alpha, 2)}. Альтернативные однофакторные пороги приведены в разделе 1.")
        if expansion.expansion_tons > 0:
            gates.append(f"Сбор. Для сценария {pct(expansion.qmin, 0)} учесть "
                         f"{fmt(expansion.expansion_tons, 0)} т/год дополнительной мощности "
                         "и подтвердить стоимость расширения коммерческой оценкой.")
        gates.append(f"LFP. Согласовать отдельный тариф или компенсацию. Порог РОП для EBITDA = 0 "
                     f"при номинальной загрузке составляет {fmt(lfp['subsidy_ebitda'])} USD/т.")
        for line in gates:
            self.doc.add_paragraph(line, style="List Bullet")
        self.cvp_section(False)
        self.allocation_section(False)
        self.logistics_section(False)
        self.risk_section(False)
        self.stress_section(False)
        path = self.directory / (REPORTS[1] + ".docx")
        self.doc.save(path)
        return path
