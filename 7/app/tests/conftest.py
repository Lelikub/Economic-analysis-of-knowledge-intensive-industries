import sys
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture
def case():
    from src.models import (DemandMarket, GPRObservation, Jurisdiction, LogisticsRoute, ProjectInputData,
                            RulesOfOrigin, Scenario, SupplyRecord)
    from src.network_model import PhotoresistNetworkModel

    p = Jurisdiction("USA","USA","test",12,.25,5,3,2000,.85,.8,105,.35,.03,.025,.05,1.8,.12,"full",0)
    plants = (p, replace(p,code="KOR"), replace(p,code="VNM",local_synthesis_depth="blend"))
    markets = (DemandMarket("USA","USA",.6,1500,120,60),DemandMarket("CHN","CHN",.4,1500,120,60))
    template = SupplyRecord(p.code,"monomer","test","JPN",100,4,8,0,False,True,1.5,20,.05)
    supply = (template,replace(template,target_plant="KOR",origin_country="KOR"),
              replace(template,target_plant="VNM",origin_country="CHN"))
    routes = tuple(LogisticsRoute(site.code,market.market_code,site.code==market.market_code,20,20,2,100,.001,"None",0)
                   for site in plants for market in markets)
    baseline = Scenario("1_baseline","base",0,(),0,0,1,(),False,(),(),(),None,None)
    roo = RulesOfOrigin(("CHN",),.45,("blend",),(("USA",.5),))
    obs = (GPRObservation(date(2020,1,1),10,0,0,0),)
    data = ProjectInputData(plants,markets,supply,routes,(baseline,replace(baseline,code="stress",z_gpr=2)),roo,obs)
    return data,PhotoresistNetworkModel(data)
