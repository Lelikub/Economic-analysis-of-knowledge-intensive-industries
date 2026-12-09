from copy import deepcopy
from math import isfinite

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt

from .analysis import fmt, pct
from .models import BASELINE_CODE

FULL = "Отчет_ЭА_7_полный.docx"
MEMO = "Доклад_руководству_ЭА_7.docx"
SHORT_SCENARIOS = ("Мирный","Эскалация","Блокада","Запрет сырья","Грант 100%","Выход 100%")


def title_of(s):
    k = s.code.split("_")[0]
    return SHORT_SCENARIOS[int(k)-1] if k.isdecimal() and 1<=int(k)<=len(SHORT_SCENARIOS) else s.title_ru


class ReportBuilder:
    def __init__(self,template,data,results,analysis,figures,checks,tests):
        self.template,self.data,self.results,self.a = template,data,results,analysis
        self.figures,self.checks,self.tests = figures,checks,tests
        self.t = results.tables
        self.scenarios = {s.code:s for s in data.scenarios}
        self.sites = {p.code:p.country_name_ru for p in data.plants}
        self.figure_count = 0

    def summary_rows(self):
        for s in self.data.scenarios:
            rows = {r["site"]:r for r in self.t["scenario_summary"] if r["scenario"]==s.code}
            def cell(r):
                rank = "н/д" if r["rank_lc"] is None else str(r["rank_lc"])
                return f'{rank} / {r["rank_profit"]} / {r["rank_coverage"]} · {pct(r["coverage"])}'
            yield (title_of(s),*(cell(rows[k]) for k in self.sites))

    def build(self,out):
        paths = []
        for memo in (False,True):
            self.figure_count = 0
            self.doc = Document(self.template)
            body = self.doc._element.body
            for el in list(body):
                if el.tag != qn("w:sectPr"):
                    body.remove(el)
            normal = self.doc.styles["Normal"]
            normal.font.name = "Arial"
            normal.font.size = Pt(10.5)
            normal.paragraph_format.space_after = Pt(5)
            normal.paragraph_format.line_spacing = 1.15
            self.doc.core_properties.title = "Операционный стресс-тест геополитических сценариев"
            self.doc.core_properties.author = "ЭА № 7"
            if memo:
                self.heading("Операционный стресс-тест",0)
                self.par("ЭА № 7 · Управленческое резюме · Завод DUV-фоторезистов")
                self.executive()
                self.doc.add_page_break()
            else:
                self.cover()
            self.sources(memo)
            if not memo:
                self.doc.add_page_break()
            self.method(memo)
            self.doc.add_page_break()
            self.gpr_base(memo)
            self.doc.add_page_break()
            self.verification(memo)
            if not memo:
                self.doc.add_page_break()
            self.stress(memo)
            self.doc.add_page_break()
            self.sensitivity()
            self.doc.add_page_break()
            self.purity(memo)
            self.doc.add_page_break()
            self.decisions(memo)
            path = out/(MEMO if memo else FULL)
            self.doc.save(path)
            paths.append(path)
        self.executive_md(out)
        return paths

    def par(self,text):
        return self.doc.add_paragraph(text)

    def heading(self,text,level=1):
        self.doc.add_heading(text,level)

    def table(self, headers, rows):
        table = self.doc.add_table(rows=1,cols=len(headers))
        table.style = "Table Grid"
        table.rows[0]._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
        for values,row in zip([headers,*list(rows)],table_rows(table)):
            row._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
            for c,value in zip(row.cells,values):
                c.text = str(value)
                for p in c.paragraphs:
                    p.paragraph_format.space_after = Pt(2)
                    p.paragraph_format.space_before = Pt(2)
                    p.paragraph_format.line_spacing = 1.04
                    for run in p.runs:
                        run.font.name="Arial"
                        run.font.size=Pt(9)
                        run.bold = row._tr is table.rows[0]._tr
        return table

    def figure(self,key,title,source,width=15.4):
        if key not in self.figures:
            return
        self.figure_count += 1
        self.doc.add_picture(str(self.figures[key]),width=Cm(width))
        caption = self.doc.add_paragraph(f"Рисунок {self.figure_count}. {title}. Источник: {source}.",style="Caption")
        caption.paragraph_format.keep_with_next = True

    def cover(self):
        template = Document(self.template)
        replacements = {"[N]":"7","[НАЗВАНИЕ ПРАКТИЧЕСКОЙ РАБОТЫ]":"Операционный стресс-тест геополитических сценариев",
                        "[ОБЪЕКТ ИССЛЕДОВАНИЯ]":"завод фоторезистов для глубокой ультрафиолетовой литографии",
                        "[ГОРОД]":"Москва","[ГОД]":"2026"}
        for para in template.paragraphs[:15]:
            new = deepcopy(para._p)
            for tag in new.iter(qn("w:t")):
                for key,value in replacements.items():
                    tag.text = (tag.text or "").replace(key,value)
            self.doc._element.body.insert(len(self.doc._element.body)-1,new)
        self.doc.add_page_break()

    def executive_sentences(self):
        a = self.a
        primary = a["primary"]
        x = a["sites"][primary]
        worst = a["worst_purity"]
        text = []
        if worst:
            text.append(f'Скрытая цена в самом дорогом из сопоставимых кейсов — {fmt(worst["full_delta"])} долл. США/кг '
                        f'({self.sites[worst["site"]]}, {title_of(self.scenarios[worst["scenario"]]).lower()}). '
                        f'Вклад выхода {fmt(worst["yield_only"])}, цены и очистки {fmt(worst["price_only"])}, '
                        f'взаимодействия {fmt(worst["interaction"])} долл. США/кг.')
        text.append(f'Основное производство — {self.sites[primary]} при приоритете доступности и отсутствии квалифицированных замен. '
                    f'В проверенных операционных сценариях минимальное покрытие без условных замен — '
                    f'{pct(x["min_conservative_coverage"])}. Минимальный годовой операционный результат — '
                    f'{fmt(x["min_conservative_profit"]/1e6,2)} млн долл. США.')
        local = x["base"]
        text.append(f'Для национального сегмента площадки в мирном сценарии зарезервировать {fmt(local["local_sales_kg"],0)} кг/год '
                    f'на условном базисе распределения ({pct(local["local_weight"])} её выпуска). Для фактической мировой '
                    'доли нужен абсолютный спрос. Первоочередные действия — квалификация прекурсоров, '
                    'проверка глубины синтеза и проектирование резервных мощностей.')
        return text

    def executive(self):
        self.heading("Операционные рейтинги",2)
        self.par("В ячейках — места по стоимости доставки, прибыли и покрытию, затем покрытие. Одинаковые места означают равенство.")
        self.table(("Сценарий",*self.sites.values()),self.summary_rows())
        for s in self.executive_sentences():
            self.par(s)

    def executive_md(self,out):
        header = ("Сценарий",*self.sites.values())
        lines = ["# ЭА № 7. Управленческое резюме","","Места по стоимости доставки, прибыли и покрытию, затем покрытие. Одинаковые места означают равенство.","",
                 "| "+" | ".join(header)+" |","| "+" | ".join("---" for _ in header)+" |"]
        lines.extend("| "+" | ".join(row)+" |" for row in self.summary_rows())
        lines.extend(s for p in self.executive_sentences() for s in ("",p))
        lines.extend(("", "Источник: шесть локальных входов, лекция 13, таблицы scenario_summary и yield_loss_analysis."))
        (out/"Executive_Summary.md").write_text("\n".join(lines)+"\n",encoding="utf-8")

    def sources(self,memo):
        self.heading("1. Валидация входных данных")
        self.par("Объект — завод фоторезистов DUV (глубокий ультрафиолет) для полупроводниковой литографии. "
                 "Задание, с. 1–6, и лекция 13 задают учебную модель трёх площадок.")
        d = self.data
        self.table(("Вход","Содержимое","Записей"),(
            ("jurisdictions.json","Параметры площадок",len(d.plants)),
            ("demand_markets.csv","Веса, цены, срок годности",len(d.markets)),
            ("inbound_supply.csv","Компоненты и замена сырья",len(d.supply)),
            ("logistics_matrix.csv","Коридоры и тарифы",len(d.routes)),
            ("geopolitics_scenarios.json","Стресс-режимы и правила происхождения",len(d.scenarios)),
            ("gpr_timeseries.csv","Месячный индекс напряжённости",len(d.gpr))))
        self.par("Вес рынка проверен десятичной арифметикой. Сопоставлены ключи площадок, материальные позиции и все коридоры. "
                 "Числа, интервалы дат и доли проверены до расчётов. Хэши входов записаны в run_manifest.json.")
        if not memo:
            self.par("Ведомость data_quality содержит результаты каждой проверки. Цены компонентов заданы на килограмм загрузки. "
                     "Рецептурные массы и температурно-климатические параметры в наборах отсутствуют.")

    def method(self,memo):
        self.heading("2. Расчётное ядро сети")
        self.table(("Контур","Действия модели"),(
            ("Вход","Закупка, фрахт, импортная пошлина, капитал в пути, доочистка. По запрету или порогу проверяется замена."),
            ("Завод","Спрос на загрузку, выход годного продукта, переработка, амортизация и постоянные расходы."),
            ("Выход","Доставка с допустимым остатком срока годности, страхование, пошлина по правилам происхождения."),
            ("Итог","Стоимость на обеспеченных направлениях, потерянный рыночный вес и операционная прибыль.")))
        self.par("Правила происхождения товара (RoO) проверяют стоимостную долю ограниченного сырья и глубину переработки. "
                 "Воздушный режим моделирует доступность при соблюдении остаточного срока. Сертификация IATA DGR "
                 "(Правила перевозки опасных грузов Международной ассоциации воздушного транспорта) требует проверки.")
        self.par("Порог поставщика взят из параметров его завода-получателя. Прокси страны экстренного поставщика "
                 "взята из записей по тому же компоненту. Плечо и ставка на сырьё условны. Сравнение без подтверждённых "
                 "замен показывает последствия дефицита.")
        if not memo:
            self.par("Интерфейс и контроллер передают входы оркестратору, который вызывает валидатор и расчётный сервис. "
                     "Объект PhotoresistNetworkModel получает неизменяемые входы. Калькуляторы не выполняют ввод-вывод. "
                     "Требования к генерации класса изложены в docs/PROMPT_TEMPLATE.md.")
            self.table(("Метрика","Формула или база","Источник"),(
                ("Загрузка U","max(0, U₀ − αᵤZ)","Лекция 13, слайд 16"),
                ("Выход Y","max(0, Y₀ − αᵧ max(0, Z − Zкр) − Σштраф)","Лекция 13, слайд 17 и входы"),
                ("Локальные затраты","VC₀ × (1 + доля энергии × βэн × Z)","Слайд 18 и энергодоля из JSON"),
                ("Ex-Works","(постоянные + амортизация + переменные) / (мощность × U × Y)","Слайд 14"),
                ("Landed Cost","Ex-Works + фрахт + страхование + пошлина + капитал","Слайды 8–9, 19"),
                ("Прибыль","Условные продажи × цена минус годовые затраты и доставка продаж","Задание, с. 4")))
            self.par("Грант уменьшает амортизируемые капитальные затраты (CAPEX). Постоянные операционные расходы (OPEX) "
                     "сохраняются. Стоимость оборотных средств — ставка финансирования × стоимость груза × сутки / 365. "
                     "Пошлина на готовую продукцию начисляется на Ex-Works. При нулевом выпуске Ex-Works равна ∞.")

    def gpr_base(self,memo):
        self.heading("3. Индекс риска и мирный сценарий")
        self.par("Индекс геополитического риска (GPR) стандартизован по 36 предшествующим месяцам. Для трансмиссии "
                 "отрицательные значения Z обнулены согласно лекции 13, слайд 15.")
        self.table(("Площадка","Порог Z","Месяцы > порога","Выборочная σ","Окно с месяцем t"),
            ((self.sites[r["site"]],fmt(r["threshold"]),r["z"],r["z_ddof1"],r["z_inclusive"]) for r in self.a["thresholds"]))
        self.figure("01_gpr","Индекс GPR и стандартизованный сигнал с порогами","gpr_timeseries.csv, jurisdictions.json",14.9)
        peak = self.a["peak"]
        self.par(f'Пик Z = {fmt(peak["z"],2)} в месяце {peak["date"][:7]}. Зафиксировано {self.a["episodes"]} эпизодов '
                 f'по трём площадкам. Замена определения σ мало влияет на пороговые выводы по сравнению с включением '
                 'текущего месяца. Исторический ряд служит для калибровки, Z сценариев задаётся отдельно.')
        self.table(("Площадка","Долл. США/кг","Млн долл. США/год","Покрытие"),
                   ((self.sites[r.site],fmt(r.landed),fmt(r.profit/1e6,2),pct(r.coverage)) for r in self.results.base))
        v = min(self.results.base,key=lambda r:r.landed)
        p = max(self.results.base,key=lambda r:r.profit)
        self.par(f'В мирном режиме минимальная стоимость доставки у площадки «{self.sites[v.site]}». '
                 f'Максимальная прибыль у площадки «{self.sites[p.site]}» за счёт выпуска и структуры затрат.')

    def verification(self,memo):
        self.heading("4. Верификация и граничные тесты")
        cases = (("А","Нулевая загрузка и нулевой выход","∞, остановка, суточные потери и безопасный JSON"),
                 ("Б","Срок годности","Граница срока, один авиафрахт и недоступное направление"),
                 ("В","Правила происхождения","База, повышенная ставка, порог и смена источника"),
                 ("Г","Грант 100%","Амортизация снята, постоянные расходы и ценовой пол сохраняются"))
        self.table(("Тест","Режим","Подтверждённое поведение"),cases)
        self.par(f'Модульные тесты ядра: {self.tests["passed"]} пройдено, {self.tests["failed"]} ошибок, '
                 f'{self.tests["skipped"]} пропусков. Независимые проверки: {len(self.checks)}. '
                 'Ground_Truth.csv хранит сверку, Harness Log — результаты и историю ошибок.')
        if not memo:
            self.par("Эталон использует Decimal и исходные строки для независимой годовой сметы. Окна GPR сверены "
                     "отдельной реализацией statistics. Нулевой эталон оценивается абсолютным допуском. "
                     "Остановка разделяет постоянные денежные расходы, амортизацию, расходы отбракованного потока и упущенный результат.")
            self.executive()

    def stress(self,memo):
        self.heading("5. Сценарии и чувствительность")
        rows = self.t["scenario_summary"]
        self.table(("Сценарий","Ю. Корея","США","Вьетнам"),
                   ((title_of(s),*(fmt(next(x["landed"] for x in rows if x["scenario"]==s.code and x["site"]==p),0)
                                    for p in ("KOR","USA","VNM"))) for s in self.scenarios.values()))
        self.figure("02_structure","Стоимость и структура доставки, долл. США/кг","scenario_summary.csv",14.8)
        worst = min(rows,key=lambda x:x["coverage"])
        a = [r for r in rows if r["scenario"]==worst["scenario"]]
        self.par(f'В сценарии «{title_of(self.scenarios[worst["scenario"]])}» покрытие составляет '
                 + ", ".join(f'{self.sites[r["site"]]} {pct(r["coverage"])}' for r in a)
                 + ". Средняя стоимость рассчитана на обеспеченных рынках. Для сопоставимого рейтинга используется пересечение этих рынков.")
        if not memo:
            for s in self.scenarios.values():
                active = [r for r in rows if r["scenario"]==s.code]
                signs = [f'{r["site"]} ΔLC {fmt(r["delta_landed_common"])} и Δприбыли {fmt(r["delta_profit"]/1e6,2)} млн'
                         for r in active]
                self.par(f'{title_of(s)}. '+". ".join(signs)+".")
            self.par("Подробности переключений, запретов, загрузки и выхода приведены в таблицах scenario_market_details, "
                     "scenario_supply_details, scenario_production и comparable_markets.")

    def sensitivity(self):
        self.heading("5. Чувствительность и смена рангов",2)
        self.table(("Площадка","LC при Z=0","LC при Z=3,5","Мин. покрытие"),
                   ((self.sites[site],fmt(r["first"]),fmt(r["last"]),pct(r["min_coverage"]))
                    for site,r in self.a["sensitivity"].items()))
        self.figure("03_sensitivity","Стоимость доставки и покрытие на сетке Z","sensitivity.csv и ranking_inversions.csv")
        changes = [r for r in self.a["inversions"] if r["metric"]=="landed"]
        items = [f'{r["site_a"]}/{r["site_b"]} при Z={fmt(r["z"],2)}' for r in changes]
        self.par("Смены порядка по стоимости: "+(", ".join(items) if items else "отсутствуют")+". "
                 "Пунктир указывает на пороги смены источника. Ступенчатый переход фиксируется по знакам с двух сторон. "
                 "Тарифные флаги, блокада и таможенные задержки в сетке зафиксированы на мирных значениях.")
        if all(v["min_coverage"]==1 for v in self.a["sensitivity"].values()):
            self.par("При этих настройках покрытие всех трёх площадок остаётся 100% на всей сетке. "
                     "График показывает совпадающие линии.")
        self.par("Границы сетки, экстремумы и подтверждённые смены рангов описаны в critical_points.csv. "
                 "Исторический максимум Z лежит за пределами сценарной сетки.")

    def purity(self,memo):
        self.heading("6. Скрытая цена чистоты сырья")
        r = self.a["worst_purity"]
        if not r:
            self.par("Сопоставимого эффекта на обслуживаемых рынках нет.")
            return
        key = (r["scenario"],r["site"])
        rows = [v for v in self.t["yield_loss_analysis"] if (v["scenario"],v["site"])==key]
        labels = {"exworks":"Ex-Works, долл./кг","landed_common":"Landed, долл./кг","good_kg":"Выпуск, кг/год",
                  "profit":"Прибыль, млн долл./год","coverage":"Покрытие, п. п."}
        def scale(v,name):
            multiplier = 1e-6 if name=="profit" else 100 if name=="coverage" else 1
            return fmt(v*multiplier if v is not None else None,2)
        self.par(f'Максимальный эффект при сопоставимом покрытии {pct(r["common_coverage"])}: '
                 f'{self.sites[r["site"]]}, сценарий «{title_of(self.scenarios[r["scenario"]])}».')
        self.table(("Метрика","Выход","Цена и очистка","Связанный эффект","Всего","Идеал − факт"),
                   ((labels[v["metric"]],*(scale(v[k],v["metric"]) for k in ("yield_only","price_only","interaction","full_delta","ideal_vs_full")))
                    for v in rows))
        self.figure("04_yield","Факторное разложение скрытой цены","yield_loss_analysis.csv")
        self.par(f'Падение выхода добавляет {fmt(r["yield_only"])} долл./кг, рост цены сырья и очистки — '
                 f'{fmt(r["price_only"])} долл./кг. Ещё {fmt(r["interaction"])} долл./кг '
                 'возникает из-за распределения повышенных затрат на меньший выход. '
                 f'Идеальный выход при остальных параметрах шока меняет стоимость на {fmt(r["ideal_vs_full"])} долл./кг.')
        if not memo:
            self.par("Опорный контрфакт сохраняет шоки маршрутов, загрузку, фактическое происхождение сырья "
                     "и тариф, но фиксирует мирный выход и убирает ценовой эффект замены. Затем выход и цена "
                     "меняются по одному и вместе. Идеальный выход проверен отдельным прогоном каждого сценария.")

    def decisions(self,memo):
        self.heading("6. Решение о размещении и резервах",2)
        a = self.a
        self.table(("Площадка","Победы LC / прибыль","Мин. покрытие, прокси / без прокси","Мин. прибыль без прокси, млн долл."),
                   ((self.sites[k],f'{v["lc_wins"]} / {v["profit_wins"]}',
                     f'{pct(v["min_coverage"])} / {pct(v["min_conservative_coverage"])}',fmt(v["min_conservative_profit"]/1e6,2))
                    for k,v in a["sites"].items()))
        for s in self.executive_sentences()[1:]:
            self.par(s)
        a1 = min(self.results.base,key=lambda r:r.landed)
        a2 = max(self.results.base,key=lambda r:r.profit)
        self.par(f'При устойчивом мирном снабжении приоритет низкой стоимости ведёт к площадке «{self.sites[a1.site]}», '
                 f'а приоритет прибыли — к площадке «{self.sites[a2.site]}». Для сравнения локального объёма '
                 'используется только национальный рынок; Юго-Восточная Азия в таблице не является внутренним рынком Вьетнама.')
        diag = max(a["roo_diagnostic"],key=lambda r:r["landed_delta"])
        gap = max((x["additional_network_share"] for x in a["diversification"]),default=0)
        effects = ", ".join(f'{x["market"]} {pct(x["rate"])}' for x in diag["affected"])
        self.table(("Мера","Проверенный эффект и необходимые входы"),(
            ("Глубина синтеза",f'Изолированный тест RoO для {diag["site"]}: {effects or "специальные ставки отсутствуют"}. '
             f'Разница {fmt(diag["landed_delta"])} долл./кг. Нужны подтверждение переработки и смета локализации.'),
            ("Страховой запас","Снижает риск остановки до переключения поставок. Нужны масса каждого компонента, "
             "длительность шока, сроки хранения и цена финансирования запаса. Сначала квалифицировать заменители."),
            ("Резервная площадка",f'Прирост сетевого покрытия без условных замен до {pct(gap)} на проверенных коридорах. '
             'Нужны мощности двух заводов, абсолютный спрос, цена дублирования и зависимость отказов.')))
        if not memo:
            self.par("Приложения: tables/ содержит полные расчёты; Ground_Truth.csv содержит контрольные значения; "
                     "docs/FORMULAS.md и docs/ASSUMPTIONS.md описывают область применимости. "
                     "Режим RoO представляет учебное тарифное допущение.")


def table_rows(table):
    yield table.rows[0]
    while True:
        yield table.add_row()
