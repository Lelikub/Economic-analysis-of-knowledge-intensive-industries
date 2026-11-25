from collections import Counter
import math
import numpy as np
from .models import ProjectResults,ReliabilityResult,DriftScenario
from .calculators.tco import calculate_tco
from .calculators.reliability import hazard,conditional_survival
from .calculators.classifier import confusion,economics
from .calculators.investment import investment
from .calculators.drift import quality_schedule

class CalculationService:
    """Координирует чистые калькуляторы; без IO, Word и графиков."""
    def calculate(self,data) -> ProjectResults:
        f=data.fleet; w=data.weibull; e=data.economics; fin=data.financial
        tco=calculate_tco(data.capex,data.opex,fin.wacc,f.years)
        rows=data.telemetry.observations
        classifier=confusion([r.actual for r in rows],[r.alarm for r in rows],math.sqrt(e.catastrophic/e.false_positive))
        residuals=[abs(hazard(r.hours,w.beta,w.eta)-r.hazard_supplied) for r in rows]
        relative=[d/abs(r.hazard_supplied)*100 if r.hazard_supplied else (0 if d==0 else float('inf')) for d,r in zip(residuals,rows)]
        curve=tuple({'hours':float(t),'hazard':hazard(float(t),w.beta,w.eta),'conditional_survival_120':conditional_survival(float(t),120,w.beta,w.eta)} for t in np.linspace(0,max(w.eta*1.3,max(r.hours for r in rows)),150))
        reliability=ReliabilityResult(hazard(4500,w.beta,w.eta),conditional_survival(4500,120,w.beta,w.eta),max(residuals),math.fsum(residuals)/len(rows),max(relative),curve)
        base=economics(f,w,e,tco.annual_opex,e.recall,e.fpr)
        empirical=economics(f,w,e,tco.annual_opex,classifier.recall,classifier.fpr) if classifier.recall is not None and classifier.fpr is not None else None
        inflows=[fin.nwc_inflow]*f.years
        baseline=investment(tco.capex,[base.annual_saving]*f.years,fin,5,inflows)
        annual=tuple(economics(f,w,e,tco.annual_opex,r,fp) for r,fp in quality_schedule(f.years,e.recall,e.fpr))
        stress=investment(tco.capex,[x.annual_saving for x in annual],fin,5,inflows)
        damage=baseline.npv-stress.npv
        nominal=math.fsum(base.annual_saving-x.annual_saving for x in annual)
        budget=next(x.value for x in data.opex if x.name=='sensor_recalibration_drift_annual')
        pv_budget=math.fsum(budget*(1-fin.tax)/(1+fin.wacc)**y for y in range(3,f.years+1))
        recovery=tuple({'fraction_recovered':fraction,'extra_budget_usd_per_affected_year':cost,
            'incremental_npv':fraction*damage-math.fsum(cost*(1-fin.tax)/(1+fin.wacc)**y for y in range(3,f.years+1))}
            for fraction in (0.,.01,.25,.5,1.) for cost in (0.,budget,250000.))
        drift=DriftScenario(3,annual,stress,nominal,nominal*(1-fin.tax),damage,
            damage/abs(baseline.npv)*100 if baseline.npv else 0,budget,pv_budget,pv_budget/damage if damage>0 else float('inf'),recovery)
        investments={'base':baseline,'drift':stress,
            'nwc_one_time':investment(tco.capex,[base.annual_saving]*f.years,fin,5,[fin.nwc_inflow]+[0.]*(f.years-1)),
            'nwc_zero':investment(tco.capex,[base.annual_saving]*f.years,fin,5,[0.]*f.years)}
        if empirical: investments['empirical_rates_scenario']=investment(tco.capex,[empirical.annual_saving]*f.years,fin,5,inflows)
        sensitivity=[]
        for depreciation_years in (3,5,7):
            for nwc_mode,nwc in [('annual',inflows),('one_time',[fin.nwc_inflow]+[0.]*(f.years-1)),('none',[0.]*f.years)]:
                alt=investment(tco.capex,[base.annual_saving]*f.years,fin,depreciation_years,nwc)
                sensitivity.append({'depreciation_years':depreciation_years,'nwc_mode':nwc_mode,'npv':alt.npv,'irr':alt.irr,'dpp':alt.dpp})
        # Compute once; exports and figures consume the stored values verbatim.
        sweep=tuple({'recall':float(r),'npv':investment(tco.capex,[economics(f,w,e,tco.annual_opex,float(r),e.fpr).annual_saving]*f.years,fin,5,inflows).npv} for r in np.linspace(0,1,201))
        slope=sweep[-1]['npv']-sweep[0]['npv']; root=-sweep[0]['npv']/slope if slope else None
        if root is not None and not 0<=root<=1: root=None
        return ProjectResults(tco,reliability,classifier,base,empirical,investments,drift,root,sweep,tuple(sensitivity),data.provenance)

class VerificationService:
    def verify(self,data,results,h):
        t=results.tco; c=results.classifier; f=data.fleet; fin=data.financial; w=data.weibull
        reference_values={'capex_total_usd':t.capex,'annual_opex_ml_usd':t.annual_opex,
            'annual_net_saving_usd':results.baseline_economics.annual_saving,
            'breakeven_recall_threshold':results.baseline_economics.recall_star,
            'cost_asymmetry_ratio':data.economics.catastrophic/data.economics.false_positive}
        for key,value in reference_values.items():
            rounding=3 if key=='breakeven_recall_threshold' else None
            h.compare('ground_truth','gt_'+key,key,value,float(data.ground_truth[key]),.0005 if rounding else 1e-6,
                'fraction' if rounding else 'ratio' if key=='cost_asymmetry_ratio' else 'USD','variant_02_ground_truth.csv#'+key,rounding)
        h.compare('verification','sum_capex','CAPEX independent sum',t.capex,sum(x.value for x in data.capex),1e-8,'USD','params component sum')
        h.compare('verification','sum_opex','OPEX independent sum',t.annual_opex,sum(x.value for x in data.opex),1e-8,'USD/year','params component sum')
        annuity=f.years if fin.wacc==0 else (1-(1+fin.wacc)**-f.years)/fin.wacc
        h.compare('verification','tco_annuity','TCO5',t.total,t.capex+t.annual_opex*annuity,1e-7,'USD','annuity vs annual sum')
        independent_h=[math.exp(math.log(w.beta)+(w.beta-1)*math.log(r.hours)-w.beta*math.log(w.eta)) for r in data.telemetry.observations]
        max_h_error=max(abs(expected-r.hazard_supplied) for expected,r in zip(independent_h,data.telemetry.observations))
        h.compare('verification','hazard_csv','max hazard error',max_h_error,0,1e-12,'1/hour','logarithmic formula vs telemetry CSV')
        independent_r=math.exp(-((4500+120)**w.beta-4500**w.beta)/w.eta**w.beta)
        h.compare('verification','conditional_survival','R(120|4500)',results.reliability.survival_120_given_4500,independent_r,1e-12,'fraction','unscaled powers formula')
        counts=Counter((r.actual,r.alarm) for r in data.telemetry.observations)
        for name,key in [('tp',(1,1)),('tn',(0,0)),('fp',(0,1)),('fn',(1,0))]:
            h.compare('verification','confusion_'+name,name,getattr(c,name),counts[key],0,'records','Counter of label pairs')
        h.compare('verification','confusion_total','confusion total',c.tp+c.tn+c.fp+c.fn,len(data.telemetry.observations),0,'records','row count')
        threshold=results.baseline_economics.recall_star
        independent_b=w.annual_failures*threshold*(data.economics.catastrophic-data.economics.planned)-(f.pumps*f.cycles_per_pump-w.annual_failures)*data.economics.fpr*data.economics.false_positive-t.annual_opex
        h.compare('verification','recall_residual','DeltaBenefit(Recall*)',independent_b,0,.001,'USD/year','independent zero residual')
        for name,inv in results.investments.items():
            independent=np.dot([row.fcf for row in inv.flows],np.power(1+fin.wacc,-np.arange(len(inv.flows),dtype=float)))
            h.compare('verification','npv_'+name,'NPV '+name,inv.npv,float(independent),1e-6,'USD','vector discount dot product')
            if inv.irr is not None:
                residual=sum(row.fcf/(1+inv.irr)**row.year for row in inv.flows)
                h.compare('verification','irr_'+name,'NPV(IRR) '+name,residual,0,.001,'USD','independent IRR residual')
        npvs=[x['npv'] for x in results.recall_sensitivity]
        h.record('verification','recall_monotonic',status='PASS' if all(b>=a for a,b in zip(npvs,npvs[1:])) else 'FAIL',source='stored sensitivity data')
        second=np.diff(npvs,2)
        h.compare('verification','npv_linearity','max second difference',float(np.max(np.abs(second))),0,1e-6,'USD','stored NPV curve')
        if results.recall_npv_zero is not None:
            r=results.recall_npv_zero
            residual=npvs[0]+(npvs[-1]-npvs[0])*r
            h.compare('verification','npv_zero','NPV(Recall_NPV_zero)',residual,0,.001,'USD','linear root independent residual')
        return not any(row['status']=='FAIL' and row['stage'] in ('ground_truth','verification') for row in h.current)
