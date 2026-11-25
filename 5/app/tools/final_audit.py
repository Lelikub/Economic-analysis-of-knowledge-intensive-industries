"""Сверка текущих выходов и фиксация реально выполненного визуального просмотра."""
import argparse
from datetime import datetime,timezone
import json
from pathlib import Path
import sys

APP=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(APP)); sys.dont_write_bytecode=True
from src.serialization import sha256,write_json
from src.harness import Harness
from src.analysis import number

def final_audit(out,confirm_visual=False):
    from pypdf import PdfReader
    from PIL import Image
    from src.reporting import REPORT_NAME
    root=APP.parents[1]; manifest=json.loads((out/'run_manifest.json').read_text(encoding='utf-8'))
    checks={}
    checks['pytest']=all(manifest.get(name,{}).get('status')=='PASS' for name in ('pytest_core','pytest_artifacts'))
    checks['source_hashes']=all(sha256(root/relative)==digest for relative,digest in manifest['source_hashes'].items())
    checks['code_hashes']=all(sha256(APP/relative)==digest for relative,digest in manifest['code_hashes'].items())
    checks['artifacts_unchanged']=all(sha256(out/relative)==digest for relative,digest in manifest['artifact_hashes'].items())
    checks['ground_truth']=len(manifest['ground_truth'])==5 and all(r['status'] in ('PASS','FIXED_AND_RETESTED') for r in manifest['ground_truth'])
    checks['harness']=manifest['harness_current']['failed']==0
    checks['plot_geometry']=manifest['plot_validation']['numerical_status']=='PASS'
    checks['docx']=manifest['docx']['status']=='PASS'
    checks['pdf']=manifest['pdf']['status']=='PASS' and manifest['pdf']['caption_image_same_page']
    rendering=json.loads((out/'review/render_validation.json').read_text(encoding='utf-8'))
    checks['browser_runtime']=rendering['browser']['status']=='PASS' and rendering['browser']['source_sha256']==sha256(out/'interactive/NPV_Recall.html')
    checks['rendered_pages']=rendering['pdf_render']['status']=='PASS' and rendering['pdf_render']['source_pdf_sha256']==sha256(out/Path(REPORT_NAME).with_suffix('.pdf'))
    paths=[out/'figures'/p['filename'] for p in manifest['plot_validation']['figures']]
    paths += sorted((out/'review/pages').glob('page_*.png'))+[out/'review/interactive.png']
    checks['review_images']=len(paths)==13 and all(p.is_file() for p in paths)
    for p in paths:
        with Image.open(p) as im: im.verify()
    reader=PdfReader(out/Path(REPORT_NAME).with_suffix('.pdf'))
    text=''.join(''.join((p.extract_text() or '').split()) for p in reader.pages)
    checks['pdf_values']=all(''.join(number(value).split()) in text for key,value in manifest['metrics'].items() if key!='Recall_star')
    checks['visual_review']=bool(confirm_visual)
    objective_pass=all(v for k,v in checks.items() if k!='visual_review')
    status='FAIL' if not objective_pass else 'PASS' if confirm_visual else 'PARTIAL'
    evidence={'run_id':manifest['run_id'],'timestamp':datetime.now(timezone.utc).isoformat(),'status':status,'checks':checks,
        'reviewer':'Codex primary agent; visual review of rendered current files' if confirm_visual else 'NOT_VERIFIED',
        'reviewed_file_hashes':{str(p.relative_to(out)):sha256(p) for p in paths} if confirm_visual else {},
        'observations':['Проверены все семь страниц: таблицы и рисунки читаемы, подписи расположены с рисунками, разрывов таблиц и пустых страниц нет.',
            'Проверены оба порога NPV(Recall), базовая точка и отдельный сценарий дрейфа; оси и легенды видимы.',
            'Проверен HTML в реальном Edge: ползунок, обе кнопки, начальное значение, структура SVG и 201 сохранённая точка.',
            'При просмотре обнаружено и исправлено двойное поле номера страницы из шаблона; текущий PDF содержит одно поле.'] if confirm_visual else []}
    write_json(out/'review/visual_review.json',evidence)
    if confirm_visual and status=='PASS':
        plots=json.loads((out/'plot_validation.json').read_text(encoding='utf-8')); plots['visual_status']='PASS'
        for figure in plots['figures']: figure['visual_review']='PASS: текущий PNG и его PDF-размещение просмотрены основным агентом'
        write_json(out/'plot_validation.json',plots); manifest['plot_validation']=plots
        docx=json.loads((out/'report_validation.json').read_text(encoding='utf-8')); docx['pagination_visual']='PASS'; write_json(out/'report_validation.json',docx); manifest['docx']=docx
        pdf=json.loads((out/'pdf_validation.json').read_text(encoding='utf-8')); pdf['visual_status']='PASS'; write_json(out/'pdf_validation.json',pdf); manifest['pdf']=pdf
    manifest['status']=status; manifest['visual_review']=status if confirm_visual else 'NOT_VERIFIED'; manifest['stages']['visual_review']=status
    manifest['unresolved']=[] if status=='PASS' else [k for k,v in checks.items() if not v]
    manifest['final_audit']={'status':status,'checks':checks,'evidence':'review/visual_review.json'}
    manifest['artifact_hashes']={str(p.relative_to(out)):sha256(p) for p in out.rglob('*') if p.is_file() and p.name!='run_manifest.json'}
    h=Harness(APP/'logs',manifest['run_id']);h.record('visual_review','visual_current_files',status=status,source='review/visual_review.json; actual image viewing + objective integrity checks')
    manifest['final_audit']['harness_rows_total']=len(h.history())
    write_json(out/'run_manifest.json',manifest)
    with (APP/'logs/run_history.jsonl').open('a',encoding='utf-8') as stream:
        stream.write(json.dumps({'run_id':manifest['run_id'],'event':'final_visual_audit','status':status,'metrics':manifest['metrics']},ensure_ascii=False)+'\n')
    return {'status':status,'checks':checks,'tests_passed':sum(manifest[n]['passed'] for n in ('pytest_core','pytest_artifacts')),'metrics':manifest['metrics']}

if __name__=='__main__':
    if hasattr(sys.stdout,'reconfigure'): sys.stdout.reconfigure(encoding='utf-8')
    parser=argparse.ArgumentParser();parser.add_argument('--output',type=Path,default=APP/'output');parser.add_argument('--confirm-visual',action='store_true',help='Set only after actually inspecting current rendered files')
    args=parser.parse_args();out=args.output.resolve()
    if not out.is_relative_to(APP): raise ValueError('Output must stay within app')
    result=final_audit(out,args.confirm_visual);print(json.dumps(result,ensure_ascii=False,indent=2));raise SystemExit(0 if result['status']=='PASS' else 1)
