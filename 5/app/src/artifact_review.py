import json
import os
from pathlib import Path
import subprocess
import sys
from PIL import Image,ImageDraw
from .serialization import sha256,write_json
from .reporting import REPORT_NAME

def prepare_review(out,pdf_status):
    """Рендеры для последующего реального просмотра; без утверждения о визуальном PASS."""
    app=Path(__file__).resolve().parents[1]; review=out/'review'; review.mkdir(exist_ok=True)
    result={'status':'NOT_VERIFIED','visual_status':'NOT_VERIFIED'}
    try:
        env=dict(os.environ,PYTHONIOENCODING='utf-8',PYTHONDONTWRITEBYTECODE='1')
        proc=subprocess.run([sys.executable,str(app/'tools/browser_audit.py'),str(out)],env=env,capture_output=True,text=True,encoding='utf-8',timeout=55)
        result['browser']=json.loads(proc.stdout) if proc.returncode==0 else {'status':'NOT_VERIFIED','reason':proc.stderr[-1500:]}
    except (OSError,ValueError,subprocess.TimeoutExpired) as error:
        result['browser']={'status':'NOT_VERIFIED','reason':str(error)}
    if pdf_status=='PASS' and os.name=='nt':
        try:
            proc=subprocess.run(['powershell.exe','-NoProfile','-ExecutionPolicy','Bypass','-File',str(app/'tools/render_pdf.ps1'),
                '-PdfPath',str(out/Path(REPORT_NAME).with_suffix('.pdf')),'-OutputDirectory',str(review/'pages')],capture_output=True,text=True,timeout=45)
            pages=sorted((review/'pages').glob('page_*.png'))
            result['pdf_render']={'status':'PASS' if proc.returncode==0 and len(pages)==7 else 'NOT_VERIFIED','count':len(pages),'error':proc.stderr[-1000:] if proc.returncode else '',
                'source_pdf_sha256':sha256(out/Path(REPORT_NAME).with_suffix('.pdf')),'page_hashes':{p.name:sha256(p) for p in pages}}
            if pages:
                canvas=Image.new('RGB',(1260,1200),'#d8dde0')
                for i,path in enumerate(pages):
                    with Image.open(path) as page:
                        image=page.convert('RGB'); image.thumbnail((305,550))
                    x=(i%4)*315+(305-image.width)//2; y=(i//4)*600+25
                    canvas.paste(image,(x,y)); ImageDraw.Draw(canvas).text((x+5,y-20),path.name,fill='black')
                canvas.save(review/'contact_sheet.png')
        except (OSError,subprocess.TimeoutExpired) as error:
            result['pdf_render']={'status':'NOT_VERIFIED','reason':str(error)}
    else: result['pdf_render']={'status':'NOT_VERIFIED','reason':'PDF unavailable or Windows renderer not installed'}
    statuses=[result['browser']['status'],result['pdf_render']['status']]
    result['status']='FAIL' if 'FAIL' in statuses else 'PASS' if all(s=='PASS' for s in statuses) else 'NOT_VERIFIED'
    write_json(review/'render_validation.json',result)
    return result
