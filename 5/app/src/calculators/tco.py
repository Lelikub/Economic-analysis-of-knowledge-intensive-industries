import math
from ..models import TCOBreakdown

def calculate_tco(capex,opex,wacc,years) -> TCOBreakdown:
    if not math.isfinite(wacc) or wacc<=-1 or years<=0: raise ValueError('Invalid discount rate/horizon')
    c=math.fsum(x.value for x in capex); o=math.fsum(x.value for x in opex)
    rows=tuple({'year':y,'nominal_opex':o,'discount_factor':(1+wacc)**-y,'discounted_opex':o/(1+wacc)**y} for y in range(1,years+1))
    return TCOBreakdown(c,o,c+math.fsum(x['discounted_opex'] for x in rows),c+years*o,rows,
        {x.name:x.value/c if c else 0 for x in capex},{x.name:x.value/o if o else 0 for x in opex})
