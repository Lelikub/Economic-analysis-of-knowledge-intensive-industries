from dataclasses import asdict
import math
import re
import numpy as np

def validate_input(data) -> dict:
    findings=[]
    def check(test_id,ok,message,severity='BLOCKER',value=None):
        findings.append({'test_id':test_id,'status':'PASS' if ok else 'FAIL' if severity=='BLOCKER' else 'WARNING',
                         'severity':severity,'message':message,'value':value})
    f=data.fleet; w=data.weibull; e=data.economics; finance=data.financial
    values=[*asdict(f).values(),*asdict(w).values(),*asdict(e).values(),*asdict(finance).values(),
            *[x.value for x in data.capex+data.opex]]
    check('numeric_finite',all(isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v) for v in values),'Все числовые параметры конечны')
    for name,v in [('pumps',f.pumps),('cycles_per_pump',f.cycles_per_pump),('years',f.years)]:
        check('integer_'+name,isinstance(v,int) and not isinstance(v,bool) and v>0,'Положительное целое '+name,value=v)
    check('annual_failures',isinstance(w.annual_failures,int) and 0<w.annual_failures<=f.pumps*f.cycles_per_pump,'Отказы согласованы с циклами')
    check('physical_params',w.beta>0 and w.eta>0 and f.annual_hours>0,'β, η, годовой фонд >0')
    check('rates',finance.wacc>-1 and 0<=finance.tax<=1 and 0<=e.recall<=1 and 0<=e.fpr<=1,'Допустимые финансовые ставки и качества')
    check('costs',all(x.value>=0 for x in data.capex+data.opex) and e.catastrophic>e.planned>=0 and e.false_positive>0 and finance.nwc_inflow>=0,'Неотрицательные затраты; положительная предотвращённая стоимость')
    check('cost_structure',bool(data.capex) and bool(data.opex) and any(x.name=='sensor_recalibration_drift_annual' for x in data.opex),'Наличие статей затрат и бюджета дрейфа')
    rows=data.telemetry.observations
    check('nonempty_telemetry',bool(rows),'Телеметрия не пуста')
    ids=[r.timestamp_id for r in rows]
    check('record_ids',len(set(ids))==len(ids) and all(isinstance(i,int) and i>0 for i in ids),'Уникальные положительные ID; это не время')
    check('pump_ids',all(re.fullmatch(r'PUMP_\d{3}',r.pump_id) and 1<=int(r.pump_id[5:])<=f.pumps for r in rows),'ID насосов соответствуют парку')
    check('binary_labels',all(r.actual in (0,1) and r.alarm in (0,1) for r in rows),'Классы бинарные')
    arr=np.array([[r.hours,r.vibration,r.temperature,r.vacuum,r.hazard_supplied] for r in rows],dtype=float)
    check('telemetry_finite',bool(np.isfinite(arr).all()),'Нет NaN/Inf в телеметрии')
    if len(rows):
        check('telemetry_nonnegative',bool((arr[:,[0,1,4]]>=0).all() and (arr[:,3]>0).all() and (arr[:,2]>=-273.15).all()),'Физически невозможные значения блокируют анализ')
    outliers={}
    for i,(name,unit) in enumerate(zip(['operating_hours','vibration_rms_mm_s','temperature_bearing_c','vacuum_chamber_pa','hazard_rate_calculated'],['hours','mm/s','°C','Pa','1/hour'])):
        if not len(rows): continue
        col=arr[:,i]; finite=col[np.isfinite(col)]
        if not len(finite): continue
        q1,q3=np.quantile(finite,[.25,.75]); low=q1-3*(q3-q1); high=q3+3*(q3-q1)
        mask=(col<low)|(col>high)
        outliers[name]={'unit':unit,'min':float(finite.min()),'max':float(finite.max()),'mean':float(finite.mean()),
            'median':float(np.median(finite)),'q01':float(np.quantile(finite,.01)),'q99':float(np.quantile(finite,.99)),
            'three_iqr_bounds':[float(low),float(high)],'outlier_count':int(mask.sum()),
            'outliers_with_degradation':sum(bool(b) and r.actual==1 for b,r in zip(mask,rows)),
            'action':'RETAIN: статистический выброс не доказывает ошибку датчика'}
    # Broad plausibility envelopes are screening assumptions, not equipment specifications.
    suspect=[r.timestamp_id for r in rows if r.vibration>30 or r.temperature>150 or r.vacuum>1 or r.hours>100000]
    check('engineering_screen',not suspect,'ASSUMPTION: вибрация ≤30 мм/с, температура ≤150°C, вакуум ≤1 Па, наработка ≤100000 ч; подозрения сохраняются','WARNING',suspect[:20])
    missing=int(np.isnan(arr).sum()) if arr.size else 0
    return {'status':'FAIL' if any(r['status']=='FAIL' for r in findings) else 'PASS',
        'row_count':len(rows),'rows_retained':len(rows),'rows_removed':0,'missing_values':missing,
        'duplicate_ids':len(ids)-len(set(ids)),'duplicate_rows':len(rows)-len(set(rows)),
        'pump_count_observed':len({r.pump_id for r in rows}),'dtype_schema':{'ids':'int','pump_id':'str','sensors':'float','labels':'binary int'},
        'findings':findings,'outlier_audit':outliers,'timestamp_interpretation':'record identifier, no time spacing inferred',
        'sampling_caveat':'Телеметрия не является доказанным годовым потоком; частота деградаций не заменяет annual_failures_mean.'}

