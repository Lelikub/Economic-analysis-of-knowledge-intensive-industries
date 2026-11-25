from dataclasses import replace
import math
from pathlib import Path
import pytest
from src.loaders import load_project
from src.models import ProjectInputData
from src.calculators.classifier import confusion, economics, recall_threshold, combine_benefits
from src.calculators.reliability import hazard, conditional_survival
from src.calculators.investment import npv, irr, discounted_payback, investment
from src.calculators.drift import quality_schedule
from src.calculators.tco import calculate_tco
from src.validators import validate_input
from src.harness import Harness

DATA = Path(__file__).resolve().parents[2] / 'data'

@pytest.fixture(scope='module')
def data():
    return load_project(DATA)

def test_real_semicolon_input(data):
    assert isinstance(data, ProjectInputData)
    assert len(data.telemetry.observations) == 10200
    assert data.fleet.pumps == 140
    assert len(data.ground_truth) == 5
    assert data.provenance['financial.wacc']['unit'] == 'fraction'

def test_real_quality(data):
    audit = validate_input(data)
    assert audit['status'] == 'PASS'
    assert audit['rows_retained'] == 10200
    assert audit['missing_values'] == 0

@pytest.mark.parametrize('field,value', [('actual',2),('hours',-1),('vacuum',0),('timestamp_id',0)])
def test_corrupt_telemetry_is_blocker(data, field, value):
    row = replace(data.telemetry.observations[0], **{field:value})
    corrupt = replace(data, telemetry=replace(data.telemetry, observations=(row,)+data.telemetry.observations[1:]))
    assert validate_input(corrupt)['status'] == 'FAIL'

def test_duplicate_id_is_blocker(data):
    observations = (data.telemetry.observations[0],) + data.telemetry.observations
    assert validate_input(replace(data,telemetry=replace(data.telemetry,observations=observations)))['status']=='FAIL'

def test_tco(data):
    r = calculate_tco(data.capex,data.opex,data.financial.wacc,data.fleet.years)
    assert r.capex == 3200000 and r.annual_opex == 450000
    assert r.total == pytest.approx(r.capex + 450000*(1-(1.108)**-5)/.108)
    assert calculate_tco(data.capex,data.opex,0,5).total == 5450000

def test_confusion_manual():
    r=confusion([1,1,0,0],[1,0,1,0],math.sqrt(20))
    assert (r.tp,r.tn,r.fp,r.fn)==(1,1,1,1)
    assert r.recall == r.fpr == r.precision == r.f_beta == .5

def test_confusion_real(data):
    rows=data.telemetry.observations
    r=confusion([x.actual for x in rows],[x.alarm for x in rows],math.sqrt(20))
    assert (r.tp,r.tn,r.fp,r.fn)==(180,9930,70,20)
    assert r.recall==.9 and r.fpr==.007 and r.precision==.72

@pytest.mark.parametrize('actual,alarm,missing', [([0,0],[0,0],'recall'),([1,1],[1,1],'fpr'),([1,0],[0,0],'precision'),([],[],'recall')])
def test_undefined_classes(actual,alarm,missing):
    r=confusion(actual,alarm,math.sqrt(20))
    assert getattr(r,missing) is None
    assert r.statuses[missing]=='NOT_COMPUTABLE'

def test_no_detections_fscore_zero():
    r=confusion([1,0],[0,1],2)
    assert r.f_beta==0

def test_bad_labels():
    with pytest.raises(ValueError): confusion([2],[1],2)
    with pytest.raises(ValueError): confusion([1,0],[1],2)

def test_perfect_classifier(data):
    r=economics(data.fleet,data.weibull,data.economics,sum(x.value for x in data.opex),1,0)
    assert r.fp_cost == r.fn_cost == 0
    assert r.tp_cost == 22*30000

def test_economic_boundary(data):
    op=sum(x.value for x in data.opex)
    threshold=recall_threshold(data.fleet,data.weibull,data.economics,op,data.economics.fpr)
    assert abs(economics(data.fleet,data.weibull,data.economics,op,threshold,data.economics.fpr).annual_saving)<=1e-3
    assert economics(data.fleet,data.weibull,data.economics,op,.9,.007).annual_saving==2583696

def test_impossible_threshold_not_clipped(data):
    assert recall_threshold(data.fleet,data.weibull,data.economics,450000,.021)>1

def test_economic_monotonicity(data):
    run=lambda r,f:economics(data.fleet,data.weibull,data.economics,450000,r,f).annual_saving
    assert run(.9,.007)>run(.8,.007)
    assert run(.9,.008)<run(.9,.007)

def test_no_double_count():
    with pytest.raises(ValueError,match='Load-Locks'): combine_benefits(100,200,True)
    assert combine_benefits(100,0,True)==100
    assert combine_benefits(0,200,True)==200
    assert combine_benefits(100,200,False)==300

def test_weibull_edges():
    assert conditional_survival(4500,0,2.3,7500)==1
    assert 0 < conditional_survival(4500,120,2.3,7500)<1
    assert hazard(200,2.3,7500)>hazard(100,2.3,7500)>=0
    assert hazard(0,2.3,7500)==0
    assert hazard(0,1,7500)==pytest.approx(1/7500)
    with pytest.raises(ValueError): hazard(0,.5,7500)

@pytest.mark.parametrize('beta,eta',[(0,7500),(-1,7500),(2.3,0),(float('nan'),7500)])
def test_invalid_weibull(beta,eta):
    with pytest.raises(ValueError): conditional_survival(4500,120,beta,eta)

def test_financial_micro():
    assert npv([-100,110],.1)==pytest.approx(0)
    assert irr([-100,110])[0]==pytest.approx(.1)
    assert discounted_payback([-100,110],.1)[0]==pytest.approx(1)
    assert discounted_payback([-100,1],.1)[1]=='NOT_REACHED'
    assert irr([1,2])[1]=='NOT_COMPUTABLE'
    assert irr([-100,230,-132])[1]=='MULTIPLE_ROOTS'

def test_tax_nwc_and_depreciation(data):
    r=investment(3200000,[2583696]*5,data.financial,5,[110000]*5)
    assert r.flows[0].fcf==-3200000
    assert r.flows[1].tax_shield==128000
    assert r.flows[1].delta_nwc==-110000
    assert r.flows[1].fcf==pytest.approx(2583696*.8+128000+110000)
    assert abs(npv([f.fcf for f in r.flows],r.irr))<1e-3
    assert r.dpp is not None

def test_drift_years_and_no_double_opex(data):
    schedule=quality_schedule(5,.9,.007)
    assert schedule==((.9,.007),(.9,.007),(.6,.021),(.6,.021),(.6,.021))
    benefits=[economics(data.fleet,data.weibull,data.economics,450000,r,f).annual_saving for r,f in schedule]
    assert benefits[:2]==[2583696]*2
    assert benefits[2]==pytest.approx(22*.6*450000-34978*.021*24000-450000)

def test_harness_mutation_and_history(tmp_path):
    h=Harness(tmp_path,'one')
    assert h.compare('test','bad','saving',101,100,0,'USD','fixture')['status']=='FAIL'
    h2=Harness(tmp_path,'two')
    row=h2.compare('test','bad','saving',100,100,0,'USD','fixture')
    assert row['status']=='FIXED_AND_RETESTED'
    assert len(h2.history())==2
    assert h2.compare('test','rounded','Recall*',.639020606060606,.639,.0005,'fraction','fixture',3)['status']=='PASS'
    assert row['abs_delta']==0

def test_wacc_and_nan_validation(data):
    assert validate_input(replace(data,financial=replace(data.financial,wacc=-1)))['status']=='FAIL'
    assert validate_input(replace(data,economics=replace(data.economics,fpr=float('nan'))))['status']=='FAIL'

def test_development_red_does_not_block_independent_verification(data,tmp_path):
    from src.services import CalculationService,VerificationService
    h=Harness(tmp_path,'development')
    h.record('development','initial_red',status='FAIL',severity='INFO')
    assert VerificationService().verify(data,CalculationService().calculate(data),h)

def test_altered_ground_truth_rejected(data,tmp_path):
    from src.services import CalculationService,VerificationService
    truth=dict(data.ground_truth,annual_net_saving_usd='999')
    h=Harness(tmp_path,'mutation')
    assert not VerificationService().verify(replace(data,ground_truth=truth),CalculationService().calculate(data),h)
    assert any(row['status']=='FAIL' and row['test_id']=='gt_annual_net_saving_usd' for row in h.current)

def test_plot_geometry_ignores_undrawn_ticks(data,tmp_path):
    from src.services import CalculationService
    from src.plotting import make_plots
    audit=make_plots(tmp_path,data,CalculationService().calculate(data))
    assert audit['numerical_status']=='PASS'
    assert all(fig['labels_inside_canvas'] for fig in audit['figures'])

