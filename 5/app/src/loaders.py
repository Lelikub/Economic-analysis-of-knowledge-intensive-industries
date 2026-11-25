import csv
import json
from pathlib import Path
from .models import (FleetSpecs,FinancialParams,WeibullParams,EconomicParams,CostItem,
                     TelemetryObservation,TelemetryDataset,ProjectInputData)

EXPECTED_COLUMNS=('timestamp_id','pump_id','operating_hours','vibration_rms_mm_s',
    'temperature_bearing_c','vacuum_chamber_pa','hazard_rate_calculated',
    'actual_degradation_state','predictor_alarm_flag')

def load_project(directory: Path) -> ProjectInputData:
    directory=Path(directory)
    filename='variant_02_params.json'
    p=json.loads((directory/filename).read_text(encoding='utf-8-sig'))
    f=p['fleet_specs']; macro=p['financial_macro']; w=p['weibull_distribution']; e=p['confusion_matrix_economics']
    provenance={}
    def take(group,key,domain,unit):
        value=p[group][key]
        if isinstance(value,bool) or not isinstance(value,(int,float)): raise ValueError(f'{group}.{key}: numeric field required')
        provenance[domain]={'value':value,'unit':unit,'source_file':filename,'path':f'{group}.{key}'}
        return value
    fleet=FleetSpecs(take('fleet_specs','pumps_count_units','fleet.pumps','units'),
        take('fleet_specs','cycles_per_unit_annual','fleet.cycles_per_pump','cycles/pump/year'),
        take('fleet_specs','annual_fund_hours','fleet.annual_hours','hours/year'),
        take('fleet_specs','planning_horizon_years','fleet.years','years'))
    financial=FinancialParams(take('financial_macro','wacc','financial.wacc','fraction'),
        take('financial_macro','profit_tax_rate','financial.tax','fraction'),
        take('working_capital_impact','annual_nwc_inflow_usd','financial.nwc_inflow','USD/year'))
    weibull=WeibullParams(take('weibull_distribution','shape_parameter_beta','weibull.beta','dimensionless'),
        take('weibull_distribution','scale_parameter_eta_hours','weibull.eta','hours'),
        take('weibull_distribution','annual_failures_mean','weibull.annual_failures','events/year'))
    economy=EconomicParams(*[take('confusion_matrix_economics',key,'economics.'+domain,unit) for key,domain,unit in [
        ('cost_catastrophic_usd','catastrophic','USD/event'),('cost_fp_usd','false_positive','USD/event'),
        ('cost_plan_usd','planned','USD/event'),('baseline_recall','recall','fraction'),('target_fpr','fpr','fraction')]])
    def items(group,unit):
        return tuple(CostItem(k,take(group,k,group+'.'+k,unit),filename+'#'+group+'.'+k,unit) for k in p[group])
    capex=items('capex_structure_usd','USD'); opex=items('opex_structure_usd','USD/year')
    path=directory/'variant_02_telemetry.csv'
    with path.open(encoding='utf-8-sig',newline='') as stream:
        reader=csv.DictReader(stream,delimiter=';')
        if tuple(reader.fieldnames or ())!=EXPECTED_COLUMNS: raise ValueError('Telemetry schema / semicolon separator mismatch')
        rows=tuple(TelemetryObservation(int(r['timestamp_id']),r['pump_id'],
            *[float(r[c]) for c in EXPECTED_COLUMNS[2:7]],
            int(r['actual_degradation_state']),int(r['predictor_alarm_flag'])) for r in reader)
    with (directory/'variant_02_ground_truth.csv').open(encoding='utf-8-sig',newline='') as stream:
        truth=list(csv.DictReader(stream,delimiter=';'))
    required={'capex_total_usd','annual_opex_ml_usd','annual_net_saving_usd','breakeven_recall_threshold','cost_asymmetry_ratio'}
    if len(truth)!=1 or set(truth[0])!={'variant_number'}|required: raise ValueError('Ground Truth schema mismatch')
    if int(truth[0]['variant_number'])!=p['metadata']['variant_number']: raise ValueError('Variant mismatch')
    for column,unit in zip(EXPECTED_COLUMNS,('record_id','pump_id','hours','mm/s','°C','Pa','1/hour','binary','binary')):
        provenance['telemetry.'+column]={'source_file':path.name,'path':column,'unit':unit}
    return ProjectInputData(fleet,financial,weibull,economy,capex,opex,
        TelemetryDataset(rows,EXPECTED_COLUMNS,path.name),{k:v for k,v in truth[0].items() if k in required},provenance,p['metadata'])

