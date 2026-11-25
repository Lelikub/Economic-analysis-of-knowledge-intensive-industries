import csv
import json
import os
from pathlib import Path
from zipfile import ZipFile
from xml.etree import ElementTree as ET
import pytest
from PIL import Image

OUT=Path(os.environ.get('EA5_OUTPUT',Path(__file__).resolve().parents[1]/'output'))

def test_metrics_flows_consistent():
    metrics=json.loads((OUT/'metrics.json').read_text(encoding='utf-8'))
    rows=list(csv.DictReader((OUT/'cash_flows.csv').open(encoding='utf-8-sig')))
    for name in ['base','drift']:
        calculated=sum(float(r['discounted_fcf']) for r in rows if r['scenario']==name)
        assert calculated==pytest.approx(metrics['investments'][name]['npv'])

def test_autonomous_html_and_source():
    text=(OUT/'interactive/NPV_Recall.html').read_text(encoding='utf-8')
    assert 'https://' not in text and '<script src=' not in text
    assert 'Recall*' in text and 'Recall_NPV_zero' in text and '0.90' in text and '0.60' in text
    payload=text.split('<script id="plot-data" type="application/json">')[1].split('</script>')[0]
    source=json.loads(payload)
    rows=list(csv.DictReader((OUT/'recall_sensitivity.csv').open(encoding='utf-8-sig')))
    assert source['recall']==[float(r['recall']) for r in rows]
    assert source['npv']==[float(r['npv']) for r in rows]

def test_pngs_and_plot_gate():
    audit=json.loads((OUT/'plot_validation.json').read_text(encoding='utf-8'))
    assert audit['numerical_status']=='PASS'
    assert len(audit['figures'])==5
    for fig in audit['figures']:
        with Image.open(OUT/'figures'/fig['filename']) as img:
            assert img.width>=1400 and img.height>=550
            img.verify()

def test_docx_openxml_and_values():
    with ZipFile(OUT/'Управленческий_доклад_ЭА_5.docx') as z:
        assert z.testzip() is None
        for name in z.namelist():
            if name.endswith('.xml'): ET.fromstring(z.read(name))
        root=ET.fromstring(z.read('word/document.xml'))
        ns={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
        assert len(root.findall('.//w:br[@w:type="page"]',ns))==6
        assert len([n for n in z.namelist() if n.startswith('word/media/')])==5
        text=''.join(root.itertext())
        assert 'Recall' in text and '2 583 696' in text

def test_manifest_provenance_and_stages():
    manifest=json.loads((OUT/'run_manifest.json').read_text(encoding='utf-8'))
    assert manifest['run_id']
    assert len(manifest['source_hashes'])>=5
    assert manifest['stages']['ground_truth']=='PASS'
    assert manifest['source_unchanged'] is True
    assert len(manifest['ground_truth'])==5

def test_single_page_number_field():
    from docx import Document
    doc=Document(OUT/'Управленческий_доклад_ЭА_5.docx')
    xml=doc.sections[0].footer._element.xml
    assert xml.count('PAGE')==1

def test_numeric_values_in_report():
    from docx import Document
    from src.analysis import number
    metrics=json.loads((OUT/'metrics.json').read_text(encoding='utf-8'))
    doc=Document(OUT/'Управленческий_доклад_ЭА_5.docx')
    text=' '.join(p.text for p in doc.paragraphs)+' '+' '.join(cell.text for table in doc.tables for row in table.rows for cell in row.cells)
    for value in [metrics['tco']['total'],metrics['investments']['base']['npv'],metrics['investments']['drift']['npv'],metrics['baseline_economics']['annual_saving']]:
        assert number(value) in text

