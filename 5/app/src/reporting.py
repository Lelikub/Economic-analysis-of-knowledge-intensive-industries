from datetime import datetime
from pathlib import Path
import os
import shutil
import subprocess
import sys
from zipfile import ZipFile
from xml.etree import ElementTree as ET
from docx import Document
from docx.shared import Cm,Pt,RGBColor
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from .analysis import number,interpret
from .serialization import write_json,sha256

REPORT_NAME='Управленческий_доклад_ЭА_5.docx'

def create_report(out,template,data,r,run_id):
    doc=Document(template)
    # Retain styles and section geometry; replace template instructional content.
    for child in list(doc.element.body):
        if child.tag!=qn('w:sectPr'): doc.element.body.remove(child)
    # Removed instructional pictures otherwise remain as unused ZIP media.
    for rid,rel in list(doc.part.rels.items()):
        if rel.reltype.endswith('/image'): doc.part.drop_rel(rid)
    for section in doc.sections:
        section.page_width=Cm(21); section.page_height=Cm(29.7)
        section.top_margin=section.bottom_margin=Cm(1.7); section.left_margin=Cm(2.1); section.right_margin=Cm(1.6)
    for name in ['Normal','Heading 1','Heading 2']:
        style=doc.styles[name]; style.font.name='Times New Roman'; style.font.color.rgb=RGBColor.from_string('203544')
        style.font.size=Pt(11 if name=='Normal' else 15 if name=='Heading 1' else 12)
        style.paragraph_format.space_after=Pt(6)
    doc.styles['Normal'].paragraph_format.line_spacing=1.05
    for name in ['Heading 1','Heading 2']: doc.styles[name].paragraph_format.keep_with_next=True
    footer=doc.sections[0].footer.paragraphs[0]; footer.clear(); footer.alignment=2
    footer.add_run('Вариант 02  •  Страница ')
    field=OxmlElement('w:fldSimple'); field.set(qn('w:instr'),'PAGE'); footer._p.append(field)
    a=interpret(data,r); b=r.investments['base']; d=r.investments['drift']; c=r.classifier; e=r.baseline_economics
    def paragraph(text,bold=False):
        p=doc.add_paragraph(); p.add_run(text).bold=bold; return p
    def table(headers,rows):
        t=doc.add_table(rows=1,cols=len(headers)); t.style='Table Grid'
        for cell,text in zip(t.rows[0].cells,headers): cell.text=str(text)
        header=OxmlElement('w:tblHeader'); t.rows[0]._tr.get_or_add_trPr().append(header)
        for row in rows:
            cells=t.add_row().cells
            for cell,text in zip(cells,row): cell.text=str(text)
        for row in t.rows:
            trpr=row._tr.get_or_add_trPr(); trpr.append(OxmlElement('w:cantSplit'))
            for cell in row.cells:
                for p in cell.paragraphs:
                    p.paragraph_format.space_after=Pt(3); p.paragraph_format.space_before=Pt(2)
                    for run in p.runs: run.font.size=Pt(9.5)
        return t
    def section(title):
        doc.add_page_break(); doc.add_heading(title,level=1)
    def figure(filename,caption,commentary):
        p=doc.add_paragraph(); p.paragraph_format.keep_with_next=True
        p.add_run().add_picture(str(out/'figures'/filename),width=Cm(17.1))
        p=paragraph(caption); p.paragraph_format.keep_with_next=True
        for text in commentary: paragraph(text)
    paragraph('Кому: руководителю производственного предприятия',True)
    doc.add_heading('О целесообразности цифрового двойника вакуумных насосов',0)
    paragraph('Практическая работа № 5 • Вариант 02 • '+datetime.now().strftime('%d.%m.%Y'))
    paragraph('Цель: оценить бюджет и допустимое качество предиктивного технического обслуживания (PdM) для парка из '+str(data.fleet.pumps)+' насосов. Горизонт — пять лет; валюта — доллары США (USD).')
    doc.add_heading('Резюме для руководства',level=1)
    table(['Показатель','Результат'],[
        ['Капитальные вложения (CAPEX)',number(r.tco.capex)+' USD'],['Операционные затраты (OPEX)',number(r.tco.annual_opex)+' USD/год'],
        ['Совокупная стоимость владения (TCO5)',number(r.tco.total)+' USD'],
        ['Recall*: нулевая годовая экономия',number(e.recall_star,6)],['Recall / доля ложных тревог (FPR): факт и сценарий',number(c.recall,2)+' / '+number(c.fpr,3)+'; сценарий: '+number(e.recall,2)+' / '+number(e.fpr,3)],
        ['Чистая годовая экономия базы',number(e.annual_saving)+' USD'],
        ['Чистая приведённая стоимость (NPV) базы',number(b.npv)+' USD'],['Внутренняя норма доходности (IRR) / дисконтированная окупаемость (DPP)',number(b.irr*100,2)+'% / '+number(b.dpp,3)+' года'],
        ['NPV при дрейфе данных с года 3',number(d.npv)+' USD']])
    paragraph(a['recommendation'],True)
    paragraph('Фактические доли Recall/FPR случайно совпадают с JSON-сценарием; это не подтверждает годовую частоту отказов. При дрейфе проект теряет стоимость, несмотря на первоначальную окупаемость.')
    section('1. Бюджет и совокупная стоимость владения')
    table(['Год','OPEX, USD','Дисконтированный OPEX, USD'],[[str(x['year']),number(x['nominal_opex']),number(x['discounted_opex'])] for x in r.tco.yearly]+[['Итого с CAPEX',number(r.tco.nominal_total),number(r.tco.total)]])
    paragraph('CAPEX: '+ '; '.join(label+' — '+number(share*100,3)+'%' for label,share in zip(['Edge AI (локальные вычисления)','ПО','Интеграция','ISO-валидация'],r.tco.capex_shares.values())))
    figure('01_costs.png','Рисунок 1. Структура первоначальных и текущих затрат.',a['tco'])
    paragraph('Средневзвешенная стоимость капитала (WACC) — '+number(data.financial.wacc*100,1)+'%. TCO включает только денежные расходы на комплекс, без повторного включения амортизации.')
    section('2. Надёжность и качество выявления дефектов')
    table(['Показатель','Значение'],[['Вейбулл: форма β / масштаб η',number(data.weibull.beta,1)+' / '+number(data.weibull.eta)+' ч'],
        ['R(120 ч | 4500 ч)',number(r.reliability.survival_120_given_4500,6)],['Recall / Precision / FPR',number(c.recall,3)+' / '+number(c.precision,3)+' / '+number(c.fpr,3)],
        ['Экономический вес β_cost / Fβ',number(c.beta_cost,6)+' / '+number(c.f_beta,6)],['Размер выборки / доля деградации',str(c.tp+c.tn+c.fp+c.fn)+' / '+number(100*(c.tp+c.fn)/(c.tp+c.tn+c.fp+c.fn),3)+'%']])
    figure('02_reliability_classifier.png','Рисунок 2. Интенсивность отказов и фактическая матрица ошибок.',a['reliability'])
    paragraph('TP — обнаруженные дефекты; TN — верное отсутствие тревоги; FP — ложные тревоги; FN — пропущенные дефекты. Precision — доля реальных дефектов среди тревог; Fβ — взвешенная гармоническая метрика качества.')
    paragraph('Максимальная невязка расчётного hazard с колонкой CSV: '+number(r.reliability.max_abs_residual,15)+' 1/ч. β распределения Вейбулла и β_cost — разные величины.')
    section('3. Экономический порог качества')
    table(['Показатель','Годовой сценарий'],[['Циклы / отказы / исправные циклы',str(e.cycles)+' / '+str(data.weibull.annual_failures)+' / '+str(e.normal_cycles)],
        ['Ожидаемые TP / FN / FP',number(e.expected_tp,3)+' / '+number(e.expected_fn,3)+' / '+number(e.expected_fp,3)],
        ['Затраты TP / FN / FP, USD',number(e.tp_cost)+' / '+number(e.fn_cost)+' / '+number(e.fp_cost)],
        ['Годовой порог Recall* / инвестиционный порог',number(e.recall_star,9)+' / '+number(r.recall_npv_zero,9)],
        ['Порог при FPR×3',number(r.drift.annual_economics[-1].recall_star,6)+' — недостижим при Recall≤1']])
    figure('03_NPV_Recall.png','Рисунок 3. NPV(Recall): годовая и инвестиционная безубыточность.',a['threshold'])
    paragraph('Расчёт сравнивает предотвращённую стоимость отказов за вычетом ложных тревог и OPEX с реактивным ремонтом. Дополнительная выручка от простоев и снижение брака не суммируются для одного узкого места Load-Locks (вакуумных шлюзов).')
    paragraph('Края условной прямой: Recall=0 → '+number(r.recall_sensitivity[0]['npv'])+' USD; Recall=1 → '+number(r.recall_sensitivity[-1]['npv'])+' USD. Это минимум и максимум на [0;1].')
    section('4. Денежный поток и инвестиционная эффективность')
    table(['Год','Экономия, USD','Щит, USD','−ΔNWC, USD','FCF, USD','Приведённый FCF, USD'],
        [[row.year,number(row.benefit),number(row.tax_shield),number(-row.delta_nwc),number(row.fcf),number(row.discounted_fcf)] for row in b.flows])
    figure('04_cash_flows.png','Рисунок 4. Свободный денежный поток и накопленный приведённый поток.',a['finance'])
    paragraph('Свободный денежный поток (FCF) = экономия после налога + амортизационный налоговый щит − изменение чистого оборотного капитала (NWC). Налог — '+number(data.financial.tax*100)+'%; линейная амортизация — '+number(r.tco.capex/5)+' USD/год. OPEX уже вычтен из экономии.')
    paragraph('IRR сценария дрейфа: '+d.irr_status+'; при нескольких допустимых корнях единая ставка не выбирается. Подробные корни и потоки доступны в расчётных файлах.')
    section('5. Дрейф данных и бюджет сопровождения')
    table(['Показатель','База','Дрейф'],[['Recall, годы 3–5',number(e.recall,2),number(r.drift.annual_economics[-1].recall,2)],
        ['FPR, годы 3–5',number(e.fpr,3),number(r.drift.annual_economics[-1].fpr,3)],
        ['Экономия, USD/год',number(e.annual_saving),number(r.drift.annual_economics[-1].annual_saving)],
        ['NPV, USD',number(b.npv),number(d.npv)],
        ['Штатная калибровка/дообучение, USD/год',number(r.drift.budget_already_in_opex),number(r.drift.budget_already_in_opex)]])
    figure('05_drift.png','Рисунок 5. Потеря стоимости при деградации качества.',a['drift'])
    paragraph('Трёхлетний штатный бюджет калибровки: '+number(r.drift.budget_already_in_opex*3)+' USD; потеря NPV сопоставляется с его приведённым посленалоговым эквивалентом '+number(r.drift.after_tax_budget_pv_affected)+' USD. Прямое сравнение пятилетнего ущерба с одной годовой статьёй не является ROI.')
    paragraph('Отсутствие дрейфа — условный сценарий успешного предотвращения без добавочного бюджета. Эффективность 0%, 1%, 25%, 50%, 100% и дополнительные бюджеты проверены отдельно; не являются результатом обучения реальной модели.')
    section('6. Решения, допущения и условия пересмотра')
    doc.add_heading('Предлагаемые действия',level=2)
    for index,text in enumerate(a['actions'],1): paragraph(str(index)+'. '+text)
    doc.add_heading('Границы применимости',level=2)
    paragraph(a['limitations'])
    paragraph('Высвобождение NWC в размере '+number(data.financial.nwc_inflow)+' USD/год использовано по названию поля источника. Повторяемость не подтверждена движением запасов; показаны альтернативы с единственным притоком и без него.')
    paragraph('Ground Truth: все пять полей сверяются независимо. Recall* в эталоне опубликован до трёх знаков; точная невязка сохраняется в Harness, а совпадение округлённых значений не называется точным равенством.')
    doc.add_heading('Основание и проверяемые материалы',level=2)
    paragraph('Источники: JSON и два CSV варианта 02; PDF задания, стр. 2–4; лекция 9, слайды 30–34 и 38; Дополнительно.md. Оформление адаптировано из краткого шаблона отчёта. Нормативное соответствие ISO/ГОСТ этой расчётной работой не сертифицируется.')
    paragraph('Полные потоки, графики, допущения, сценарии чувствительности, тесты и журналы находятся в 5/app/. Интерактивный график: output/interactive/NPV_Recall.html. Идентификатор расчёта: '+run_id)
    path=out/REPORT_NAME; doc.save(path)
    return audit_docx(path)

def audit_docx(path):
    with ZipFile(path) as z:
        integrity=z.testzip() is None
        xml_valid=True
        for name in z.namelist():
            if name.endswith('.xml'): ET.fromstring(z.read(name))
        images=len([name for name in z.namelist() if name.startswith('word/media/')])
        root=ET.fromstring(z.read('word/document.xml')); ns={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
        breaks=len(root.findall('.//w:br[@w:type="page"]',ns))
    return {'status':'PASS' if integrity and images==5 and breaks==6 else 'FAIL','openxml_valid':xml_valid,
        'images':images,'explicit_page_breaks':breaks,'planned_pages':7,'sha256':sha256(path),'pagination_visual':'NOT_VERIFIED'}

def convert_pdf(out,no_pdf=False):
    if no_pdf: return {'status':'PDF_NOT_GENERATED','reason':'--no-pdf','visual_status':'NOT_VERIFIED'}
    tool=Path(__file__).resolve().parents[1]/'tools'/'word_pdf.py'
    try:
        proc=subprocess.run([sys.executable,str(tool),str(out/REPORT_NAME)],capture_output=True,text=True,encoding='utf-8',timeout=55)
        if proc.returncode: return {'status':'PDF_NOT_GENERATED','reason':proc.stderr[-2000:],'visual_status':'NOT_VERIFIED'}
        return __import__('json').loads(proc.stdout)
    except (OSError,subprocess.TimeoutExpired) as error:
        return {'status':'PDF_NOT_GENERATED','reason':str(error),'visual_status':'NOT_VERIFIED'}

