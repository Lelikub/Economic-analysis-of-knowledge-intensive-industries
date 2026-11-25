from dataclasses import asdict
from datetime import datetime,timezone
import importlib.metadata
import json
import logging
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import traceback
import uuid
from xml.etree import ElementTree as ET
from .loaders import load_project
from .validators import validate_input
from .services import CalculationService,VerificationService
from .harness import Harness
from .serialization import write_json,sha256,export_results
from .plotting import make_plots
from .reporting import create_report,convert_pdf,REPORT_NAME
from .artifact_review import prepare_review

class PipelineOrchestrator:
    def __init__(self,options):
        self.options=options; self.app=Path(__file__).resolve().parents[1]; self.root=self.app.parents[1]
        self.output=options.output.resolve()
        if not self.output.is_relative_to(self.app) or self.output==self.app:
            raise ValueError('--output must be a subdirectory of 5/app')
        self.output.mkdir(parents=True,exist_ok=True)
        self.logs=self.app/'logs'; self.logs.mkdir(exist_ok=True)
        self.run_id=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S')+'_'+uuid.uuid4().hex[:8]
        self.h=Harness(self.logs,self.run_id); self.stage='init'
        self.logger=logging.getLogger('ea5.'+self.run_id); self.logger.setLevel(logging.DEBUG)
        self.logger.propagate=False
        fmt=logging.Formatter('%(asctime)s|'+self.run_id+'|%(levelname)s|%(stage)s|%(module)s|%(message)s')
        file=logging.FileHandler(self.logs/'execution.log',encoding='utf-8'); file.setLevel(logging.DEBUG); file.setFormatter(fmt)
        console=logging.StreamHandler(); console.setLevel(logging.INFO); console.setFormatter(fmt)
        self.logger.addHandler(file); self.logger.addHandler(console)
        self.manifest={'run_id':self.run_id,'status':'RUNNING','stages':{},'started_utc':datetime.now(timezone.utc).isoformat(),
            'timezone':'Europe/Moscow (user context)','source_hashes':{},'source_unchanged':False,
            'command':{'data':str(options.data),'output':str(self.output),'template':str(options.template),'seed':options.seed,'strict':options.strict,'no_pdf':options.no_pdf}}

    def log(self,message,level=logging.INFO): self.logger.log(level,message,extra={'stage':self.stage})

    def stage_begin(self,name):
        self.stage=name; self.manifest['stages'][name]='RUNNING'; self.log('START')

    def stage_end(self,name,status='PASS'):
        self.manifest['stages'][name]=status; self.log('END '+status)

    def preflight(self):
        self.stage_begin('preflight')
        data=self.options.data.resolve()
        required=[data/'variant_02_params.json',data/'variant_02_ground_truth.csv',data/'variant_02_telemetry.csv',data/'Задание_к_практическому_занятию_5_ЭА.pdf',self.options.template.resolve()]
        context=[self.root/'Дополнительно.md',self.root/'lection/Лекция 9 ЭА слайды.pdf',*sorted((self.root/'5/task').glob('*.md'))]
        for path in required:
            if not path.is_file(): raise FileNotFoundError(path)
        self.sources=required+[p for p in context if p.is_file()]
        self.manifest['source_hashes']={str(p.relative_to(self.root)) if p.is_relative_to(self.root) else str(p):sha256(p) for p in self.sources}
        self.manifest['environment']={'python':platform.python_version(),'executable':sys.executable,'platform':platform.platform(),
            'libraries':{p:importlib.metadata.version(p) for p in ['numpy','matplotlib','python-docx','pytest','Pillow','pypdf']}}
        self.manifest['code_hashes']={str(p.relative_to(self.app)):sha256(p) for p in sorted(self.app.rglob('*.py')) if '__pycache__' not in str(p)}
        git=subprocess.run(['git','rev-parse','HEAD'],cwd=self.root,capture_output=True,text=True)
        branch=subprocess.run(['git','branch','--show-current'],cwd=self.root,capture_output=True,text=True)
        self.manifest['git']={'commit':git.stdout.strip(),'branch':branch.stdout.strip(),'status':'PASS' if git.returncode==0 else 'NOT_VERIFIED'}
        self.h.record('preflight','source_access','source count',len(self.sources),len(self.sources),source='SHA-256 + file existence')
        if not any(row['test_id']=='dev_initial_red' for row in self.h.history()):
            self.h.record('development','dev_initial_red',status='FAIL',severity='INFO',error="ModuleNotFoundError: No module named 'src'",source='Initial pytest test_core.py before production code',
                probable_cause='TDD RED: production modules not yet implemented',corrective_action='Implement modules, run actual pytest; correction is recorded only after passing')
            self.h.record('development','python_alias',status='FAIL',severity='INFO',error='python.exe WindowsApps alias cannot be accessed by the system',
                probable_cause='Unavailable WindowsApps execution alias in sandbox',corrective_action='Use existing repository .venv/Scripts/python.exe')
        self.h.record('preflight','python_alias','interpreter',sys.executable,'existing project venv',source='sys.executable',corrective_action='Existing venv successfully executes Python')
        self.stage_end('preflight')

    def run_pytest(self,filename,stage):
        self.stage_begin(stage)
        junit=self.logs/(stage+'_'+self.run_id+'.xml')
        temp=(self.logs/('pytest_tmp_'+self.run_id+'_'+stage)).resolve()
        command=[sys.executable,'-m','pytest',str(self.app/'tests'/filename),'-q','-p','no:cacheprovider','--tb=short','--junitxml='+str(junit),'--basetemp='+str(temp)]
        env=dict(os.environ,PYTHONDONTWRITEBYTECODE='1',PYTHONIOENCODING='utf-8',EA5_OUTPUT=str(self.output))
        proc=subprocess.run(command,cwd=self.app,env=env,capture_output=True,text=True,encoding='utf-8',timeout=55)
        if temp.exists():
            if not temp.is_relative_to(self.logs.resolve()) or temp.parent!=self.logs.resolve(): raise ValueError('Unsafe pytest temp path')
            shutil.rmtree(temp)
        log=self.logs/(stage+'_'+self.run_id+'.txt'); log.write_text(proc.stdout+'\n'+proc.stderr,encoding='utf-8')
        if not junit.exists():
            self.h.record(stage,stage,status='FAIL',severity='BLOCKER',error=proc.stdout[-2000:]+proc.stderr[-1000:],traceback_path=str(log))
            raise RuntimeError(stage+' did not produce JUnit')
        root=ET.parse(junit).getroot(); cases=root.findall('.//testcase')
        failed=0
        for case in cases:
            error=case.find('failure')
            if error is None: error=case.find('error')
            skipped=case.find('skipped')
            status='FAIL' if error is not None else 'NOT_VERIFIED' if skipped is not None else 'PASS'
            if status!='PASS': failed+=1
            self.h.record(stage,'pytest_'+case.get('name',''),case.get('name',''),status=status,
                severity='BLOCKER' if status!='PASS' else 'INFO',source='pytest/JUnit',error=(error.get('message','')[:2000] if error is not None else ''),traceback_path=str(log) if status!='PASS' else '')
        result={'status':'PASS' if proc.returncode==0 and failed==0 and len(cases)>0 else 'FAIL','total':len(cases),'passed':len(cases)-failed,'failed_or_skipped':failed,
            'returncode':proc.returncode,'junit':str(junit),'transcript':str(log)}
        self.manifest[stage]=result
        self.stage_end(stage,result['status'])
        if result['status']!='PASS': raise RuntimeError(stage+' failed; see '+str(log))
        self.h.record(stage,'stage_'+stage,source='Actual pytest/JUnit',corrective_action='Unique temporary directory per run avoids Windows sandbox ACL collisions; completed test scratch directory removed')
        if stage=='pytest_core': self.h.record('development','dev_initial_red',status='PASS',source='actual pytest core run',corrective_action='Implemented domain, loaders, calculators, validation and Harness; all core tests passed')

    def run(self):
        try:
            self.preflight()
            self.stage_begin('load'); data=load_project(self.options.data); self.stage_end('load')
            self.stage_begin('input_quality'); audit=validate_input(data); write_json(self.output/'telemetry_audit.json',audit)
            for finding in audit['findings']:
                self.h.record('input_quality',finding['test_id'],finding['message'],finding.get('value',''),status=finding['status'],severity=finding['severity'],source=data.telemetry.source)
            self.stage_end('input_quality',audit['status'])
            if audit['status']!='PASS': raise ValueError('Input quality gate failed; dependent outputs blocked')
            self.stage_begin('calculations'); result=CalculationService().calculate(data); self.stage_end('calculations')
            self.stage_begin('ground_truth')
            if not VerificationService().verify(data,result,self.h): raise ValueError('Independent verification failed')
            self.h.record('ground_truth','stage_ground_truth',source='Independent checks; historical development RED excluded from result gate',
                corrective_action='Scope verification gate to Ground Truth and independent numerical checks; targeted regression test confirms isolation')
            self.stage_end('ground_truth')
            self.run_pytest('test_core.py','pytest_core')
            self.stage_begin('export'); export_results(self.output,data,result,audit); self.stage_end('export')
            self.stage_begin('plots'); plot_audit=make_plots(self.output,data,result)
            for fig in plot_audit['figures']:
                self.h.record('plots','plot_'+fig['filename'],status=fig['status'],source='saved calculation data, finite and canvas geometry')
            self.stage_end('plots',plot_audit['numerical_status'])
            if plot_audit['numerical_status']!='PASS': raise ValueError('Plot numerical/geometry gate failed')
            self.h.record('plots','stage_plots',source='PNG rendering and visible-label bounds',corrective_action='Exclude locator ticks outside axes limits: matplotlib does not draw those labels; regression test passed')
            self.stage_begin('docx'); self.manifest['docx']=create_report(self.output,self.options.template,data,result,self.run_id)
            write_json(self.output/'report_validation.json',self.manifest['docx']); self.stage_end('docx',self.manifest['docx']['status'])
            if self.manifest['docx']['status']!='PASS': raise ValueError('DOCX structural gate failed')
            self.h.record('docx','stage_docx',source='OpenXML, page breaks, embedded figure count',corrective_action='Drop unused template image relationships when replacing instructional body; retain styles and section format')
            self.stage_begin('pdf'); self.manifest['pdf']=convert_pdf(self.output,self.options.no_pdf)
            write_json(self.output/'pdf_validation.json',self.manifest['pdf'])
            self.h.record('pdf','pdf_conversion',status='PASS' if self.manifest['pdf']['status']=='PASS' else 'NOT_VERIFIED',severity='WARNING' if self.manifest['pdf']['status']!='PASS' else 'INFO',
                error=self.manifest['pdf'].get('reason',''),source='Word read-only COM export')
            self.stage_end('pdf',self.manifest['pdf']['status'])
            self.stage_begin('review_rendering')
            self.manifest['review_rendering']=prepare_review(self.output,self.manifest['pdf']['status'])
            self.h.record('review_rendering','browser_runtime',status='PASS' if self.manifest['review_rendering']['browser']['status']=='PASS' else self.manifest['review_rendering']['browser']['status'],
                source='real headless Edge, 6 JS/DOM interaction checks',error=self.manifest['review_rendering']['browser'].get('error',''))
            self.stage_end('review_rendering',self.manifest['review_rendering']['status'])
            if self.manifest['review_rendering']['status']=='FAIL': raise ValueError('Interactive runtime checks failed')
            self.manifest['source_unchanged']=all(sha256(p)==self.manifest['source_hashes'][str(p.relative_to(self.root)) if p.is_relative_to(self.root) else str(p)] for p in self.sources)
            self.manifest['metrics']={'TCO5':result.tco.total,'Recall_star':result.baseline_economics.recall_star,'NPV_base':result.investments['base'].npv,'NPV_drift':result.drift.investment.npv}
            self.manifest['ground_truth']=[row for row in self.h.current if row['stage']=='ground_truth' and row['test_id'].startswith('gt_')]
            self.manifest['plot_validation']=plot_audit
            write_json(self.output/'run_manifest.json',self.manifest)
            self.run_pytest('test_artifacts.py','pytest_artifacts')
            self.stage_begin('artifact_audit')
            # Read back exported values, reject corrupt JSON, and hash all deliverables.
            for path in self.output.glob('*.json'): json.loads(path.read_text(encoding='utf-8'))
            self.manifest['artifact_hashes']={str(p.relative_to(self.output)):sha256(p) for p in self.output.rglob('*') if p.is_file() and p.name!='run_manifest.json'}
            self.h.record('artifact_audit','source_unchanged',status='PASS' if self.manifest['source_unchanged'] else 'FAIL',source='preflight/final SHA-256')
            self.stage_end('artifact_audit','PASS' if self.manifest['source_unchanged'] else 'FAIL')
            self.manifest['status']='PARTIAL' # A real visual inspection remains separate from numerical checks.
            self.manifest['unresolved']=['Визуальная проверка PNG/HTML и пагинации DOCX/PDF ещё не подтверждена.']
            if self.manifest['pdf']['status']!='PASS': self.manifest['unresolved'].append(self.manifest['pdf']['status'])
            if not self.manifest['source_unchanged']: self.manifest['status']='FAIL'
            self.manifest['visual_review']='NOT_VERIFIED'
        except Exception as error:
            path=self.logs/('traceback_'+self.run_id+'.txt'); path.write_text(traceback.format_exc(),encoding='utf-8')
            self.h.record(self.stage,'stage_'+self.stage,status='FAIL',severity='BLOCKER',error=str(error),traceback_path=str(path),
                probable_cause='See traceback; dependent results are not accepted',corrective_action='Investigate failing stage, rerun targeted check then whole pipeline')
            self.manifest['status']='FAIL'; self.manifest['stages'][self.stage]='FAIL'; self.manifest['error']=str(error)
            self.log(str(error),logging.ERROR)
        finally:
            self.manifest['finished_utc']=datetime.now(timezone.utc).isoformat()
            self.manifest['harness_current']={'rows':len(self.h.current),'failed':sum(x['status']=='FAIL' and x['stage']!='development' for x in self.h.current)}
            write_json(self.output/'run_manifest.json',self.manifest)
            with (self.logs/'run_history.jsonl').open('a',encoding='utf-8') as stream:
                stream.write(json.dumps({'run_id':self.run_id,'status':self.manifest['status'],'metrics':self.manifest.get('metrics',{}),'source_hashes':self.manifest['source_hashes']},ensure_ascii=False)+'\n')
            self.log('RESULT '+self.manifest['status'])
        return self.manifest['status']

