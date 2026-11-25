import csv
from datetime import datetime,timezone
import math
from pathlib import Path

FIELDS=('run_id','timestamp','stage','test_id','metric','calculated','reference','abs_delta','rel_delta_pct',
        'tolerance','unit','source','status','severity','error','traceback_path','probable_cause','corrective_action','retest_status')

class Harness:
    def __init__(self,directory:Path,run_id:str):
        self.directory=Path(directory); self.directory.mkdir(parents=True,exist_ok=True)
        self.path=self.directory/'HARNESS_LOG.csv'; self.md=self.directory/'HARNESS_LOG.md'; self.run_id=run_id
        self.current=[]

    def history(self):
        if not self.path.exists(): return []
        with self.path.open(encoding='utf-8-sig',newline='') as stream: return list(csv.DictReader(stream))

    def record(self,stage,test_id,metric='',calculated='',reference='',status='PASS',severity='INFO',**extra):
        row=dict.fromkeys(FIELDS,''); row.update(run_id=self.run_id,timestamp=datetime.now(timezone.utc).isoformat(),
            stage=stage,test_id=test_id,metric=metric,calculated=calculated,reference=reference,status=status,severity=severity)
        row.update({k:v for k,v in extra.items() if k in FIELDS})
        old=[r for r in self.history() if r['test_id']==test_id]
        if status=='PASS' and old and old[-1]['status']=='FAIL':
            row['status']='FIXED_AND_RETESTED'; row['retest_status']='PASS'; row['corrective_action']=extra.get('corrective_action','Повторный расчёт/тест подтвердил устранение причины; исторический FAIL сохранён.')
        new=not self.path.exists()
        with self.path.open('a',encoding='utf-8-sig' if new else 'utf-8',newline='') as stream:
            writer=csv.DictWriter(stream,fieldnames=FIELDS)
            if new: writer.writeheader()
            writer.writerow(row)
        with self.md.open('a',encoding='utf-8') as stream:
            if new: stream.write('# Harness — сохраняемая история проверок\n\n')
            stream.write(f"- {row['timestamp']} | {self.run_id} | {stage} | {test_id} | **{row['status']}** | {metric}: {calculated} / {reference}; Δ={row['abs_delta']}; {row['error']} {row['corrective_action']}\n")
        self.current.append(row)
        return row

    def compare(self,stage,test_id,metric,calculated,reference,tolerance,unit,source,decimals=None):
        delta=abs(calculated-reference)
        finite=math.isfinite(calculated) and math.isfinite(reference)
        exact_ok=finite and delta<=tolerance
        rounded=decimals is None or round(calculated,decimals)==round(reference,decimals)
        return self.record(stage,test_id,metric,calculated,reference,
            status='PASS' if exact_ok and rounded else 'FAIL',severity='INFO' if exact_ok and rounded else 'BLOCKER',
            abs_delta=delta,rel_delta_pct=delta/abs(reference)*100 if reference else '' if not delta else 'UNDEFINED',
            tolerance=tolerance,unit=unit,source=source,
            corrective_action=f'Published precision: {decimals} decimals; rounded_match={rounded}; full residual retained' if decimals is not None else '')

