import math

def _validate(t,beta,eta):
    if not all(math.isfinite(v) for v in (t,beta,eta)) or beta<=0 or eta<=0 or t<0:
        raise ValueError('Weibull requires finite t>=0, beta>0, eta>0')

def hazard(t:float,beta:float,eta:float) -> float:
    _validate(t,beta,eta)
    if t==0 and beta<1: raise ValueError('Weibull hazard singular at t=0 for beta<1')
    return beta/eta*(t/eta)**(beta-1)

def conditional_survival(t0:float,delta:float,beta:float,eta:float) -> float:
    _validate(t0,beta,eta)
    if not math.isfinite(delta) or delta<0: raise ValueError('delta must be finite and nonnegative')
    return math.exp(-(((t0+delta)/eta)**beta-(t0/eta)**beta))
