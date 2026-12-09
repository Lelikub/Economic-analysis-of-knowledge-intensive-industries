from datetime import date
from math import isclose, isfinite

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from PIL import Image

from .models import RANK_TOL
from .serialization import sha256, write_csv

PALETTE = ("#007a79","#674795","#b4541b")
GROUPS = ("materials_inbound","processing_capex","outbound","duties")
GROUP_LABELS = ("Сырьё и ввоз","Переработка, OPEX и амортизация","Вывоз, страховка и капитал","Пошлины на ввоз и вывоз")
NAMES = {"KOR":"Южная Корея","USA":"США","VNM":"Вьетнам"}


class PlotValidator:
    def inspect(self, path, figure, verified):
        with Image.open(path) as im:
            im.verify()
        figure.canvas.draw()
        renderer = figure.canvas.get_renderer()
        width,height = figure.canvas.get_width_height()
        axes_valid = all(a.get_xlabel() or a.get_ylabel() for a in figure.axes)
        boxes = [ax.get_tightbbox(renderer) for ax in figure.axes]
        in_frame = all(b.x0>=-1 and b.y0>=-1 and b.x1<=width+1 and b.y1<=height+1 for b in boxes)
        ranges = all(all(isfinite(float(v)) for v in (*a.get_xlim(),*a.get_ylim())) for a in figure.axes)
        return dict(file=path.name,sha256=sha256(path),data_status="PASS" if verified and axes_valid and in_frame and ranges else "FAIL",
                    visual_status="NOT_VERIFIED",labels=axes_valid,frame=in_frame,finite_axes=ranges)


class PlotBuilder:
    def build(self,out,results,analysis):
        targets = out/"figures"
        targets.mkdir()
        images, points, checks = {}, [], []
        t = results.tables
        plt.rcParams.update({"font.family":"DejaVu Sans","font.size":10,"axes.spines.top":False,
                             "axes.spines.right":False,"axes.grid":True,"axes.axisbelow":True,"grid.alpha":0.2})
        def save(key,fig,valid):
            path = targets/(key+".png")
            fig.savefig(path,dpi=180,facecolor="white")
            checks.append(PlotValidator().inspect(path,fig,valid))
            images[key] = path
            plt.close(fig)

        sites = [r.site for r in results.base]
        date_axis = [date.fromisoformat(r["date"]) for r in results.gpr]
        fig,(top,bot) = plt.subplots(2,1,figsize=(10,5.4),sharex=True,layout="constrained")
        top.plot(date_axis,[r["gpr"] for r in results.gpr],label="Наблюдение",color=PALETTE[0])
        top.plot(date_axis,[r["mean"] for r in results.gpr],label="Среднее за предшествующие 36 месяцев",color="#788599")
        top.set(ylabel="Пункты индекса",title="Исторический индекс геополитического риска")
        top.legend(loc="upper left",frameon=False)
        bot.plot(date_axis,[r["z"] for r in results.gpr],color="#194065",label="Z после отсечения отрицательных значений")
        for i,p in enumerate(analysis["thresholds"]):
            color = PALETTE[i%len(PALETTE)]
            bot.axhline(p["threshold"],color=color,ls="--",lw=1,label=f'{p["site"]} · {p["threshold"]:.1f}')
            peaks = [e for e in results.episodes if e["site"]==p["site"]]
            bot.scatter([date.fromisoformat(e["peak_date"]) for e in peaks],[e["max_z"] for e in peaks],
                        facecolors="none",edgecolor=color,s=24+i*24,linewidths=0.9,zorder=3)
            points += [dict(series=p["site"],x=e["peak_date"],y=e["max_z"],kind="EPISODE_PEAK",
                            method="max Z in strict threshold episode",status="CONFIRMED",meaning=f'{e["start"]}..{e["end"]}') for e in peaks]
        bot.set(xlabel="Месяц",ylabel="Z, σ")
        bot.legend(loc="upper left",ncol=2,frameon=False,fontsize=8)
        save("01_gpr",fig,date_axis==sorted(set(date_axis)) and len(date_axis)==len(top.lines[0].get_ydata()))

        fig,ax = plt.subplots(figsize=(11,4.2),layout="constrained")
        rows = t["scenario_summary"]
        x = np.arange(len(rows))
        bottom = np.zeros(len(rows))
        for key,label,color in zip(GROUPS,GROUP_LABELS,("#197f80","#769ca8","#df973c","#8a5489")):
            values = np.array([r[key] or 0 for r in rows])
            ax.bar(x,values,bottom=bottom,label=label,color=color)
            bottom += values
        for i,r in enumerate(rows):
            if not isfinite(r["landed"]):
                ax.annotate("н/д",(i,0),xytext=(0,5),textcoords="offset points",ha="center",color="#6f3946",fontsize=9)
        codes = [f'{r["site"]}\n{r["scenario"].split("_")[0]}' for r in rows]
        ax.set(xticks=x,xticklabels=codes,ylabel="Долл. США / кг годного продукта",xlabel="Площадка и номер сценария",
               title="Состав средневзвешенной стоимости доставки")
        ax.legend(ncol=2,frameon=False,loc="upper left")
        ax.set_ylim(0,max(bottom)*1.23)
        save("02_structure",fig,all(isclose(v,r["landed"],abs_tol=1e-8) for v,r in zip(bottom,rows) if isfinite(r["landed"])))

        fig,(top,bot) = plt.subplots(2,1,figsize=(9,5.2),sharex=True,layout="constrained")
        valid = True
        for i,site in enumerate(sites):
            sr = [r for r in t["sensitivity"] if r["site"]==site]
            xs = [r["z"] for r in sr]
            lc = [r["landed"] if isfinite(r["landed"]) else np.nan for r in sr]
            coverage = [r["coverage"]*100 for r in sr]
            switches = [j for j in range(1,len(sr)) if (sr[j]["switched_materials"],sr[j]["status"])
                        != (sr[j-1]["switched_materials"],sr[j-1]["status"])]
            for j in switches:
                top.axvline(xs[j-1],color=PALETTE[i],lw=0.9,ls=":",alpha=0.7)
            for ax,ys in ((top,lc),(bot,coverage)):
                bounds = [0,*switches,len(xs)]
                for k,(a,b) in enumerate(zip(bounds,bounds[1:])):
                    ax.plot(xs[a:b],ys[a:b],color=PALETTE[i],lw=2,
                            label=NAMES.get(site,site) if k==0 else None)
                    if k and isfinite(ys[a]):
                        ax.scatter(xs[a],ys[a],s=22,facecolors="white",edgecolor=PALETTE[i],zorder=4)
                for j in switches:
                    if isfinite(ys[j-1]):
                        ax.scatter(xs[j-1],ys[j-1],s=15,color=PALETTE[i],zorder=4)
            valid &= len(xs)==36 and xs==sorted(set(xs)) and all(0<=v<=100 for v in coverage)
            for kind,j in (("LEFT_EDGE",0),("RIGHT_EDGE",-1)):
                points.append(dict(series=site,x=xs[j],y=lc[j] if isfinite(lc[j]) else None,kind=kind,
                                   method="sampled domain endpoint",status="CONFIRMED",meaning="Landed, USD/kg"))
            finite = [(v,z) for v,z in zip(lc,xs) if isfinite(v)]
            for kind,(v,z) in (("GRID_MIN",min(finite)),("GRID_MAX",max(finite))):
                points.append(dict(series=site,x=z,y=v,kind=kind,method="finite grid comparison",
                                   status="CONFIRMED",meaning="Landed, USD/kg"))
        for r in analysis["inversions"]:
            if r["metric"]=="landed":
                points.append(dict(series=f'{r["site_a"]}/{r["site_b"]}',x=r["z"],y=r["residual"],kind=r["kind"],
                    method="Brent on same state" if r["kind"]=="ROOT" else "left and right signs across regime change",
                    status="CONFIRMED",meaning="Landed difference, USD/kg; jump has no zero"))
        top.set(title="Чувствительность к Z при мирной настройке прочих факторов",ylabel="Долл. США / кг")
        top.legend(frameon=False,ncol=3,loc="upper left")
        bot.set(xlabel="Сценарный Z, σ",ylabel="Обеспеченный спрос, %",ylim=(-5,110),xlim=(0,3.5))
        if all(r["coverage"] == 1 for r in t["sensitivity"]):
            bot.text(0.10,84,"Все три площадки: 100% на всей сетке",color="#32495a")
            points.append(dict(series="coverage_all",x="0..3.5",y=100,kind="GRID_PLATEAU",
                               method="all sampled coverage values identical",status="CONFIRMED",
                               meaning="Coverage, percent"))
        save("03_sensitivity",fig,valid)

        yrows = [r for r in t["yield_loss_analysis"] if r["metric"]=="landed_common" and r["full_delta"] is not None
                 and any(abs(r[k])>RANK_TOL for k in ("yield_only","price_only")) and not r["scenario"].startswith("6_")]
        if yrows:
            fig,ax = plt.subplots(figsize=(10,3.9),layout="constrained")
            xs = np.arange(len(yrows))
            for j,(k,label,color) in enumerate(zip(("yield_only","price_only","interaction"),
                ("Только выход","Цена и очистка","Взаимодействие"),PALETTE)):
                ax.bar(xs+(j-1)*0.23,[r[k] for r in yrows],width=0.22,label=label,color=color)
            ax.set(xticks=xs,xticklabels=[f'{r["site"]} · {r["scenario"].split("_")[0]}' for r in yrows],
                   ylabel="Долл. США / кг годного продукта",xlabel="Площадка и номер сценария",
                   title="Вклад факторов в скрытую цену при сохранённых маршрутах")
            ax.legend(frameon=False,ncol=3)
            save("04_yield",fig,all(isclose(r["full_delta"],sum(r[k] for k in ("yield_only","price_only","interaction")),
                                          abs_tol=1e-7) for r in yrows))
        write_csv(out/"tables/critical_points.csv",points)
        return images, checks
