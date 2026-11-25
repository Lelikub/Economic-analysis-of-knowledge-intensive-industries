from dataclasses import asdict,is_dataclass
import csv
import hashlib
import json
from pathlib import Path

def sha256(path):
    with Path(path).open('rb') as stream: return hashlib.file_digest(stream,'sha256').hexdigest()

def write_json(path,value):
    Path(path).parent.mkdir(parents=True,exist_ok=True)
    Path(path).write_text(json.dumps(asdict(value) if is_dataclass(value) else value,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')

def write_csv(path,rows):
    rows=list(rows)
    if not rows: return
    Path(path).parent.mkdir(parents=True,exist_ok=True)
    with Path(path).open('w',encoding='utf-8-sig',newline='') as stream:
        writer=csv.DictWriter(stream,fieldnames=list(rows[0]))
        writer.writeheader(); writer.writerows(rows)

def export_results(out,data,result,audit):
    write_json(out/'metrics.json',result)
    write_json(out/'telemetry_audit.json',audit)
    write_json(out/'input_provenance.json',data.provenance)
    write_csv(out/'cash_flows.csv',({'scenario':name,**asdict(row)} for name,inv in result.investments.items() for row in inv.flows))
    write_csv(out/'recall_sensitivity.csv',result.recall_sensitivity)
    write_csv(out/'weibull_curve.csv',result.reliability.curve)
    write_csv(out/'investment_sensitivity.csv',result.sensitivities)
    write_csv(out/'recovery_sensitivity.csv',result.drift.recovery_sensitivity)
    write_csv(out/'tco_years.csv',result.tco.yearly)
    write_csv(out/'cost_structure.csv',({'type':kind,'item':item.name,'value':item.value,'unit':item.unit,'share':shares[item.name],'source':item.source}
        for kind,items,shares in [('CAPEX',data.capex,result.tco.capex_shares),('OPEX',data.opex,result.tco.opex_shares)] for item in items))
    write_csv(out/'yearly_classifier_costs.csv',({'scenario':name,'year':year,**asdict(e)}
        for name,items in [('base',[result.baseline_economics]*data.fleet.years),('drift',result.drift.annual_economics)] for year,e in enumerate(items,1)))
    metrics=[('TCO5',result.tco.total,'USD'),('CAPEX',result.tco.capex,'USD'),('OPEX',result.tco.annual_opex,'USD/year'),
        ('Recall*',result.baseline_economics.recall_star,'fraction'),('Recall_NPV_zero',result.recall_npv_zero,'fraction'),
        ('NPV_base',result.investments['base'].npv,'USD'),('NPV_drift',result.drift.investment.npv,'USD'),
        ('R(120|4500)',result.reliability.survival_120_given_4500,'fraction')]
    write_csv(out/'calculations.csv',({'metric':name,'value':value,'unit':unit} for name,value,unit in metrics))

