import math
from ..models import ClassifierMetrics,EconomicResult

def confusion(actual,alarm,beta_cost:float) -> ClassifierMetrics:
    if len(actual)!=len(alarm) or beta_cost<=0: raise ValueError('Invalid classifier input')
    if any(a not in (0,1) or b not in (0,1) for a,b in zip(actual,alarm)): raise ValueError('Labels must be binary')
    tp=sum(a==b==1 for a,b in zip(actual,alarm)); tn=sum(a==b==0 for a,b in zip(actual,alarm))
    fp=sum(a==0 and b==1 for a,b in zip(actual,alarm)); fn=sum(a==1 and b==0 for a,b in zip(actual,alarm))
    statuses={}
    def ratio(name,n,d):
        statuses[name]='PASS' if d else 'NOT_COMPUTABLE'
        return n/d if d else None
    recall=ratio('recall',tp,tp+fn); fpr=ratio('fpr',fp,fp+tn); precision=ratio('precision',tp,tp+fp)
    b2=beta_cost**2
    # Count form is defined at zero TP if the supporting classes exist.
    fb=ratio('f_beta',(1+b2)*tp,(1+b2)*tp+b2*fn+fp) if tp+fn and tp+fp else None
    if fb is None: statuses['f_beta']='NOT_COMPUTABLE'
    return ClassifierMetrics(tp,tn,fp,fn,recall,fpr,precision,fb,beta_cost,statuses)

def recall_threshold(fleet,weibull,costs,opex,fpr) -> float:
    denominator=weibull.annual_failures*(costs.catastrophic-costs.planned)
    if denominator<=0: raise ValueError('NOT_COMPUTABLE: nonpositive avoided cost or no failures')
    return (opex+(fleet.pumps*fleet.cycles_per_pump-weibull.annual_failures)*fpr*costs.false_positive)/denominator

def economics(fleet,weibull,costs,opex,recall,fpr) -> EconomicResult:
    if not all(math.isfinite(v) and 0<=v<=1 for v in (recall,fpr)): raise ValueError('Quality outside [0,1]')
    cycles=fleet.pumps*fleet.cycles_per_pump; n=weibull.annual_failures; normal=cycles-n
    if normal<0: raise ValueError('Failure count exceeds annual cycles')
    tp=n*recall; fn=n*(1-recall); fp=normal*fpr
    tc=tp*costs.planned; fc=fn*costs.catastrophic; pc=fp*costs.false_positive
    avoided=n*recall*(costs.catastrophic-costs.planned)
    threshold=recall_threshold(fleet,weibull,costs,opex,fpr)
    return EconomicResult(recall,fpr,cycles,normal,tp,fp,fn,tc,pc,fc,n*costs.catastrophic,
        avoided,opex,avoided-pc-opex,threshold,'UNATTAINABLE' if threshold>1 else 'ATTAINABLE' if threshold>=0 else 'ALWAYS_POSITIVE')

def combine_benefits(downtime_revenue:float,scrap_saving:float,shared_load_locks:bool) -> float:
    if shared_load_locks and downtime_revenue and scrap_saving:
        raise ValueError('Load-Locks: mutually overlapping benefits cannot be added')
    return downtime_revenue+scrap_saving
