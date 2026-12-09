from math import fsum, inf

from ..models import SiteResult


def aggregate(plant, scenario, supply, p, markets):
    served = [r for r in markets if r.landed is not None]
    coverage = fsum(r.weight for r in served)
    sold = p.good * coverage
    revenue = fsum(r.weight * p.good * r.price for r in served)
    delivery = fsum(r.weight * p.good * fsum((r.freight,r.insurance,r.duty,r.capital)) for r in served)
    groups = ()
    if coverage:
        inbound = (p.materials+p.inbound_freight_capital)/p.good
        facility = (p.fixed+p.depreciation+p.purification+p.local_vc*p.feed)/p.good
        outbound = fsum(r.weight*(r.freight+r.insurance+r.capital) for r in served)/coverage
        duty = p.inbound_duty/p.good + fsum(r.weight*r.duty for r in served)/coverage
        groups = (inbound,facility,outbound,duty)
    return SiteResult(scenario.code,plant.code,scenario.z_gpr,supply,p,markets,coverage,1-coverage,
                      fsum(r.weight*r.landed for r in served)/coverage if coverage else inf,
                      sold,revenue,delivery,revenue-p.cost-delivery,groups)
