"""Проверка реального SVG/JS в локальном headless Edge, без сети и сторонних пакетов."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import uuid

def audit(out):
    app=Path(__file__).resolve().parents[1]; sys.path.insert(0,str(app))
    from src.serialization import sha256,write_json
    source=out/'interactive/NPV_Recall.html'; review=out/'review'; review.mkdir(exist_ok=True)
    edge=Path(os.environ.get('ProgramFiles(x86)',r'C:\Program Files (x86)'))/'Microsoft/Edge/Application/msedge.exe'
    if not edge.is_file(): return {'status':'NOT_VERIFIED','reason':'headless Edge is not installed'}
    profile=app/'logs'/('edge_profile_'+uuid.uuid4().hex[:8])
    common=[str(edge),'--headless=new','--disable-gpu','--no-first-run','--no-default-browser-check','--disable-background-networking','--disable-extensions','--user-data-dir='+str(profile),'--virtual-time-budget=1000']
    injected='''<script>(()=>{const checks=[];checks.push(['initial',document.getElementById('readout').textContent==='0.900']);const slider=document.getElementById('recall');slider.value=120;slider.dispatchEvent(new Event('input'));checks.push(['slider',document.getElementById('readout').textContent==='0.600']);document.querySelector('[data-value="180"]').click();checks.push(['base_button',document.getElementById('readout').textContent==='0.900']);document.querySelector('[data-value="120"]').click();checks.push(['stress_button',document.getElementById('readout').textContent==='0.600']);checks.push(['svg_elements',document.querySelectorAll('svg line').length>10&&document.querySelectorAll('svg circle').length===2]);checks.push(['data_points',JSON.parse(document.getElementById('plot-data').textContent).npv.length===201]);const pre=document.createElement('pre');pre.id='runtime-audit-result';pre.textContent=JSON.stringify(checks);document.body.append(pre);})();</script>'''
    target=review/'runtime_test.html'; target.write_text(source.read_text(encoding='utf-8')+injected,encoding='utf-8')
    try:
        run=subprocess.run(common+['--dump-dom',target.as_uri()],capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=25)
        match=re.search(r'<pre id="runtime-audit-result">(.*?)</pre>',run.stdout,re.S)
        checks=json.loads(match.group(1)) if match else []
        status='PASS' if checks and all(value for name,value in checks) else 'FAIL' if checks else 'NOT_VERIFIED'
        shot=review/'interactive.png'
        screenshot=subprocess.run(common+['--window-size=1200,1260','--hide-scrollbars','--screenshot='+str(shot),source.as_uri()],capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=25)
        result={'status':status,'engine':'Microsoft Edge headless','checks':checks,'source_sha256':sha256(source),
            'screenshot':str(shot),'screenshot_status':'PASS' if shot.exists() else 'NOT_VERIFIED',
            'visual_status':'NOT_VERIFIED','error':run.stderr[-1000:] if not checks else ''}
        write_json(review/'browser_validation.json',result)
        return result
    finally:
        target.unlink(missing_ok=True)
        # Remove only this invocation's own scratch profile after Edge exits.
        import shutil
        if profile.resolve().parent==(app/'logs').resolve():
            try: shutil.rmtree(profile)
            except OSError: pass

if __name__=='__main__':
    if hasattr(sys.stdout,'reconfigure'): sys.stdout.reconfigure(encoding='utf-8')
    print(json.dumps(audit(Path(sys.argv[1]).resolve()),ensure_ascii=False))
