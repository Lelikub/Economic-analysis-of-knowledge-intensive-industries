from .calculators.aggregation import aggregate
from .calculators.inbound import supply_cost
from .calculators.outbound import deliver
from .calculators.production import produce


class PhotoresistNetworkModel:
    def __init__(self, data):
        self.data = data
        self.markets = {m.market_code:m for m in data.markets}
        self.supply = {p.code:tuple(sorted((r for r in data.supply if r.target_plant == p.code),
                                          key=lambda r:r.material_id)) for p in data.plants}
        self.routes = {p.code:tuple(sorted((r for r in data.routes if r.origin_plant == p.code),
                                          key=lambda r:r.market_code)) for p in data.plants}
        self.candidates = {r.material_id:tuple(s for s in data.supply if s.material_id == r.material_id)
                           for r in data.supply}

    def run(self, plant, scenario, *, allow_proxy=True, freeze_yield=False, freeze_cost=False):
        supply = tuple(supply_cost(plant,scenario,r,self.candidates[r.material_id],allow_proxy,freeze_cost)
                       for r in self.supply[plant.code])
        production = produce(plant,scenario,supply,freeze_yield)
        markets = tuple(deliver(plant,scenario,self.data.roo,self.markets[r.market_code],r,production,supply)
                        for r in self.routes[plant.code])
        return aggregate(plant,scenario,supply,production,markets)
