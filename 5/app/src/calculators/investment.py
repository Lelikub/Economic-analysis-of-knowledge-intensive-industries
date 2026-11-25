import math
import numpy as np
from ..models import InvestmentResult,YearCashFlow

def npv(flows,rate:float) -> float:
    if not math.isfinite(rate) or rate<=-1: raise ValueError('rate must exceed -1')
    return math.fsum(value/(1+rate)**t for t,value in enumerate(flows))

def irr(flows) -> tuple[float|None,str]:
    if not any(x>0 for x in flows) or not any(x<0 for x in flows): return None,'NOT_COMPUTABLE'
    # x=1/(1+r). All admissible real positive polynomial roots are examined.
    roots=np.polynomial.polynomial.polyroots(flows)
    rates=sorted({round(1/r.real-1,12) for r in roots if abs(r.imag)<1e-8 and r.real>0})
    if not rates: return None,'NOT_COMPUTABLE'
    if len(rates)>1: return None,'MULTIPLE_ROOTS'
    return rates[0],'PASS'

def discounted_payback(flows,rate) -> tuple[float|None,str]:
    cumulative=flows[0]
    if cumulative>=0: return 0.,'PASS'
    for year,fcf in enumerate(flows[1:],1):
        discounted=fcf/(1+rate)**year
        if cumulative+discounted>=-1e-9 and discounted>0:
            return year-1+(-cumulative)/discounted,'PASS'
        cumulative+=discounted
    return None,'NOT_REACHED'

def investment(capex,benefits,financial,depreciation_years,nwc_inflows) -> InvestmentResult:
    if depreciation_years<=0 or len(benefits)!=len(nwc_inflows): raise ValueError('Invalid investment schedule')
    flows=[YearCashFlow(0,0,0,0,0,0,-capex,1,-capex,-capex)]
    cumulative=-capex
    for year,(benefit,nwc) in enumerate(zip(benefits,nwc_inflows),1):
        depr=capex/depreciation_years if year<=depreciation_years else 0
        shield=depr*financial.tax
        fcf=benefit*(1-financial.tax)+shield+nwc
        factor=(1+financial.wacc)**-year; discounted=fcf*factor; cumulative+=discounted
        flows.append(YearCashFlow(year,benefit,depr,benefit*financial.tax,shield,-nwc,fcf,factor,discounted,cumulative))
    values=[x.fcf for x in flows]; rate,irrs=irr(values); dpp,dpps=discounted_payback(values,financial.wacc)
    return InvestmentResult(tuple(flows),npv(values,financial.wacc),rate,irrs,dpp,dpps)
