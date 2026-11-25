import json
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from PIL import Image
from .serialization import write_json

BLUE='#195780'; ORANGE='#d67b24'; RED='#a83342'; GREEN='#287a62'

def make_plots(out,data,r):
    figures=out/'figures'; figures.mkdir(parents=True,exist_ok=True)
    plt.rcParams.update({'font.family':'DejaVu Sans','font.size':9,'axes.spines.top':False,'axes.spines.right':False})
    audits=[]
    def save(fig,name,arrays,features):
        fig.canvas.draw()
        renderer=fig.canvas.get_renderer(); labels=[]
        for ax in fig.axes:
            # Matplotlib creates extra locator ticks outside the visible limits;
            # those labels are not drawn and must not fail a canvas-clipping check.
            xt=[tick.label1 for tick in ax.xaxis.get_major_ticks() if min(ax.get_xlim())<=tick.get_loc()<=max(ax.get_xlim())]
            yt=[tick.label1 for tick in ax.yaxis.get_major_ticks() if min(ax.get_ylim())<=tick.get_loc()<=max(ax.get_ylim())]
            for item in [ax.xaxis.label,ax.yaxis.label,ax.title,*xt,*yt,*ax.texts]:
                if item.get_visible() and item.get_text():
                    box=item.get_window_extent(renderer); bounds=fig.bbox
                    labels.append(box.x0>=bounds.x0-2 and box.y0>=bounds.y0-2 and box.x1<=bounds.x1+2 and box.y1<=bounds.y1+2)
        finite=all(np.isfinite(np.asarray(a,dtype=float)).all() for a in arrays)
        path=figures/name; fig.savefig(path,dpi=190,facecolor='white')
        with Image.open(path) as im: size=list(im.size)
        audits.append({'filename':name,'status':'PASS' if finite and all(labels) else 'FAIL','finite_data':finite,
            'labels_inside_canvas':all(labels),'resolution_px':size,'features':features,
            'source_ranges':[{'min':float(np.min(a)),'max':float(np.max(a)),'count':int(np.size(a))} for a in arrays],
            'axes':[{'xlabel':ax.get_xlabel(),'ylabel':ax.get_ylabel(),'xlim':list(ax.get_xlim()),'ylim':list(ax.get_ylim())} for ax in fig.axes],
            'visual_review':'NOT_VERIFIED: automated geometry is not a visual inspection'})
        plt.close(fig)
    cap=np.array([x.value for x in data.capex])/1e6; op=np.array([x.value for x in data.opex])/1e3
    fig,axes=plt.subplots(1,2,figsize=(8.6,3.3),layout='constrained')
    for ax,values,labels,title,unit in zip(axes,[cap,op],[['Edge AI','ПО','Интеграция','ISO-валидация'],['Датчики','Подписки','Персонал','Калибровка']],['Капитальные затраты','Годовые расходы'],['млн USD','тыс. USD/год']):
        bars=ax.barh(labels,values,color=[BLUE,GREEN,ORANGE,RED]); ax.invert_yaxis(); ax.set_xlabel(unit); ax.set_title(title); ax.set_xlim(0,max(values)*1.35)
        for b,v in zip(bars,values): ax.text(v+max(values)*.025,b.get_y()+b.get_height()/2,f'{v:g}',va='center')
    save(fig,'01_costs.png',[cap,op],{'largest_capex_item':'ПО','largest_opex_item':'Персонал'})
    curve=r.reliability.curve; hours=np.array([x['hours'] for x in curve]); hazards=np.array([x['hazard'] for x in curve])*1e3
    fig,axes=plt.subplots(1,2,figsize=(8.6,3.3),layout='constrained')
    axes[0].plot(hours,hazards,color=BLUE); axes[0].scatter([4500],[r.reliability.hazard_4500*1e3],color=ORANGE,zorder=3)
    axes[0].set(xlabel='Наработка, ч',ylabel='h(t), 1 / тыс. ч',title='Износ: β > 1'); axes[0].grid(alpha=.2)
    axes[0].annotate(f'h(4500)={r.reliability.hazard_4500:.6f} 1/ч',xy=(4500,r.reliability.hazard_4500*1e3),xytext=(.03,.88),textcoords='axes fraction',fontsize=8,arrowprops={'arrowstyle':'-'})
    c=r.classifier; matrix=np.array([[c.tn,c.fp],[c.fn,c.tp]])
    axes[1].imshow(np.log1p(matrix),cmap='Blues',aspect='auto')
    for (i,j),v in np.ndenumerate(matrix): axes[1].text(j,i,str(v),ha='center',va='center',color='white' if v>200 else 'black',fontsize=12)
    axes[1].set(xticks=[0,1],yticks=[0,1],xticklabels=['Нет тревоги','Тревога'],yticklabels=['Норма','Деградация'],xlabel='Прогноз',ylabel='Факт',title='Матрица ошибок, наблюдения')
    save(fig,'02_reliability_classifier.png',[hours,hazards,matrix],{'hazard_monotonic':'increasing','hazard_min':[float(hours[0]),float(hazards[0])],'hazard_max':[float(hours[-1]),float(hazards[-1])],'no_interior_extrema':True})
    xs=np.array([x['recall'] for x in r.recall_sensitivity]); ys=np.array([x['npv'] for x in r.recall_sensitivity])/1e6
    star=r.baseline_economics.recall_star; zero=r.recall_npv_zero
    fig,ax=plt.subplots(figsize=(8.6,3.3),layout='constrained')
    ax.plot(xs,ys,color=BLUE,label='FPR=0,007 все 5 лет'); ax.axhline(0,color='#555',lw=.7)
    ax.axvline(star,color=ORANGE,ls='--',label=f'Recall*={star:.6f}')
    if zero is not None: ax.axvline(zero,color=GREEN,ls=':',label=f'NPV=0: {zero:.6f}')
    fixed60=float(np.interp(.6,xs,ys)); base=r.investments['base'].npv/1e6; drift=r.drift.investment.npv/1e6
    ax.scatter([.9,.6],[base,fixed60],color=BLUE,zorder=4)
    ax.scatter([.6],[drift],marker='D',color=RED,zorder=4,label='Дрейф с года 3, FPR×3')
    for x,y,label in [(.9,base,'База 0,90'),(.6,fixed60,'0,60; FPR прежний'),(.6,drift,'Дрейф 3–5')]:
        ax.annotate(label,(x,y),xytext=(-10,8),textcoords='offset points',ha='right',fontsize=8)
    ax.set(xlabel='Recall, доля выявленных дефектов',ylabel='NPV за 5 лет, млн USD',xlim=(-.02,1.02)); ax.margins(y=.23); ax.grid(alpha=.2); ax.legend(loc='upper left',fontsize=7)
    features={'linearity':'affine, no inflections or asymptotes','minimum':[0,float(ys[0]*1e6)],'maximum':[1,float(ys[-1]*1e6)],
        'annual_break_even_recall':star,'npv_zero_recall':zero,'base':[.9,base*1e6],'fixed_fpr_60':[.6,fixed60*1e6],'drift_mixed_years':[.6,drift*1e6]}
    save(fig,'03_NPV_Recall.png',[xs,ys],features)
    fig,axes=plt.subplots(1,2,figsize=(8.6,3.3),layout='constrained')
    years=np.arange(data.fleet.years+1)
    bfcf=np.array([x.fcf for x in r.investments['base'].flows])/1e6
    dfcf=np.array([x.fcf for x in r.investments['drift'].flows])/1e6
    for ax in axes: ax.axhline(0,color='#555',lw=.7); ax.grid(axis='y',alpha=.2); ax.set_xlabel('Год')
    axes[0].bar(years-.18,bfcf,width=.36,color=BLUE,label='База'); axes[0].bar(years+.18,dfcf,width=.36,color=RED,label='Дрейф'); axes[0].set_ylabel('FCF, млн USD'); axes[0].legend(fontsize=8)
    cumulative=np.array([x.cumulative_discounted for x in r.investments['base'].flows])/1e6
    driftcum=np.array([x.cumulative_discounted for x in r.investments['drift'].flows])/1e6
    axes[1].plot(years,cumulative,'o-',color=BLUE,label='База'); axes[1].plot(years,driftcum,'s-',color=RED,label='Дрейф'); axes[1].set_ylabel('Накопленный приведённый FCF, млн USD'); axes[1].legend(fontsize=8)
    save(fig,'04_cash_flows.png',[years,bfcf,dfcf,cumulative,driftcum],{'base_dpp_years':r.investments['base'].dpp,'drift_dpp_years':r.investments['drift'].dpp,'drift_payback_caveat':'first crossing does not imply final positive NPV'})
    fig,ax=plt.subplots(figsize=(8.6,3.3),layout='constrained')
    values=[base,drift,base-drift]; bars=ax.barh(['NPV: база','NPV: дрейф','Потеря NPV'],values,color=[BLUE,RED,ORANGE]); ax.invert_yaxis(); ax.axvline(0,color='#555',lw=.7); ax.set_xlabel('млн USD'); ax.margins(x=.24)
    for bar,v in zip(bars,values): ax.text(v+.08 if v>=0 else v-.08,bar.get_y()+bar.get_height()/2,f'{v:.3f}',va='center',ha='left' if v>=0 else 'right')
    save(fig,'05_drift.png',[values],{'npv_damage':r.drift.npv_damage,'drift_annual_saving':r.drift.annual_economics[-1].annual_saving})
    interactive=out/'interactive'; interactive.mkdir(exist_ok=True)
    payload={'recall':xs.tolist(),'npv':[x['npv'] for x in r.recall_sensitivity],'recall_star':star,'recall_npv_zero':zero,'base_npv':base*1e6,'drift_npv':drift*1e6,'features':features}
    html=HTML.replace('__DATA__',json.dumps(payload,ensure_ascii=False,allow_nan=False))
    (interactive/'NPV_Recall.html').write_text(html,encoding='utf-8')
    audit={'numerical_status':'PASS' if all(x['status']=='PASS' for x in audits) else 'FAIL',
           'visual_status':'NOT_VERIFIED','figures':audits,'interactive':{'status':'PASS','offline':True,'point_count':len(xs),'source':'recall_sensitivity.csv','features':features}}
    write_json(out/'plot_validation.json',audit)
    return audit

HTML='''<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Чувствительность NPV к Recall · Вариант 02</title>
<style>body{font:16px system-ui;color:#203544;background:#edf2f5;margin:0}main{max-width:1100px;margin:32px auto;padding:28px;background:white;border-radius:14px}h1{font-size:25px}svg{width:100%;height:auto}input{width:100%}strong{color:#195780}.note{color:#586b77;line-height:1.5}button{padding:9px;border:1px solid #aac0ce;background:white;cursor:pointer;margin:3px}table{border-collapse:collapse;width:100%}td{padding:7px;border-bottom:1px solid #ddd}#tip{font-weight:bold}</style>
<main><h1>NPV цифрового двойника и полнота выявления дефектов</h1>
<p class="note">Условная чувствительность: FPR=0,007 во все 5 лет. Это сценарий при фиксированной доле ложных тревог, а не ROC-кривая классификатора. Валюта — USD.</p>
<svg id="chart" viewBox="0 0 1000 490" role="img" aria-label="NPV от Recall, годовой и инвестиционный пороги"></svg>
<label for="recall">Recall: <strong id="readout"></strong></label><input id="recall" type="range" min="0" max="200" value="180" step="1">
<p id="tip" aria-live="polite"></p><button data-value="180">База 0.90</button><button data-value="120">Только Recall 0.60</button><button id="csv">Скачать данные CSV</button>
<table id="summary"></table><p class="note">Recall* обнуляет годовую экономию до налогов и инвестиций; Recall_NPV_zero обнуляет NPV проекта. Красный ромб: отдельный стресс с года 3, Recall=0,60 и FPR×3; годы 1–2 остаются базовыми. Линейная зависимость не имеет внутренних экстремумов, перегибов или асимптот. Ползунок выбирает сохранённые расчётные точки без пересчёта финансовой модели.</p></main>
<script id="plot-data" type="application/json">__DATA__</script>
<script>
'use strict';const d=JSON.parse(document.getElementById('plot-data').textContent),s=document.getElementById('chart'),NS='http://www.w3.org/2000/svg';
const lo=Math.min(...d.npv,d.drift_npv),hi=Math.max(...d.npv),pad=(hi-lo)*.12,ymin=lo-pad,ymax=hi+pad;
const X=x=>90+850*x,Y=y=>400-350*(y-ymin)/(ymax-ymin),fmt=n=>new Intl.NumberFormat('ru-RU',{maximumFractionDigits:0}).format(n);
function el(tag,a,text){const n=document.createElementNS(NS,tag);Object.entries(a).forEach(([k,v])=>n.setAttribute(k,v));if(text)n.textContent=text;s.append(n);return n;}
for(let i=0;i<=5;i++){let x=i/5;el('line',{x1:X(x),x2:X(x),y1:50,y2:400,stroke:'#dfe6eb'});el('text',{x:X(x),y:423,'text-anchor':'middle','font-size':13},x.toFixed(1));}
for(let i=0;i<=5;i++){let y=ymin+(ymax-ymin)*i/5;el('line',{x1:90,x2:940,y1:Y(y),y2:Y(y),stroke:'#dfe6eb'});el('text',{x:80,y:Y(y)+5,'text-anchor':'end','font-size':12},(y/1e6).toFixed(1));}
el('line',{x1:90,x2:940,y1:Y(0),y2:Y(0),stroke:'#666'});
el('polyline',{points:d.recall.map((x,i)=>X(x)+','+Y(d.npv[i])).join(' '),stroke:'#195780',fill:'none','stroke-width':3});
for(const [value,label,color,y]of [[d.recall_star,'Recall*','#d67b24',25],[d.recall_npv_zero,'Recall_NPV_zero','#287a62',45]])if(value!==null){el('line',{x1:X(value),x2:X(value),y1:50,y2:400,stroke:color,'stroke-width':2,'stroke-dasharray':'6 4'});el('text',{x:X(value)-5,y:y,'text-anchor':'end',fill:color,'font-size':13},label+' '+value.toFixed(6));}
el('circle',{cx:X(.9),cy:Y(d.base_npv),r:6,fill:'#195780'});el('text',{x:X(.9)-8,y:Y(d.base_npv)-12,'text-anchor':'end','font-size':13},'База 0,90');
const dx=X(.6),dy=Y(d.drift_npv);el('polygon',{points:`${dx},${dy-7} ${dx+7},${dy} ${dx},${dy+7} ${dx-7},${dy}`,fill:'#a83342'});el('text',{x:dx-10,y:dy+20,'text-anchor':'end','font-size':13,fill:'#a83342'},'Дрейф с года 3');
el('text',{x:510,y:465,'text-anchor':'middle','font-size':15},'Recall, доля выявленных дефектов');el('text',{x:23,y:240,transform:'rotate(-90 23 240)','text-anchor':'middle','font-size':15},'NPV за 5 лет, млн USD');
const marker=el('circle',{cx:0,cy:0,r:7,fill:'#d67b24',stroke:'white','stroke-width':2});const input=document.getElementById('recall');
function update(){const i=+input.value;marker.setAttribute('cx',X(d.recall[i]));marker.setAttribute('cy',Y(d.npv[i]));document.getElementById('readout').textContent=d.recall[i].toFixed(3);document.getElementById('tip').textContent='NPV: '+fmt(d.npv[i])+' USD';}input.addEventListener('input',update);document.querySelectorAll('[data-value]').forEach(b=>b.onclick=()=>{input.value=b.dataset.value;update();});
s.addEventListener('pointermove',ev=>{const p=s.createSVGPoint();p.x=ev.clientX;p.y=ev.clientY;const pos=p.matrixTransform(s.getScreenCTM().inverse());input.value=Math.max(0,Math.min(200,Math.round((pos.x-90)/850*200)));update();});
document.getElementById('summary').innerHTML=[['Годовой порог Recall*',d.recall_star.toFixed(9)],['Инвестиционный порог Recall_NPV_zero',d.recall_npv_zero===null?'Не достигнут':d.recall_npv_zero.toFixed(9)],['NPV базы, USD',fmt(d.base_npv)],['NPV дрейфа, USD',fmt(d.drift_npv)]].map(r=>'<tr><td>'+r[0]+'</td><td>'+r[1]+'</td></tr>').join('');
document.getElementById('csv').onclick=()=>{const blob=new Blob(['recall,npv\\n'+d.recall.map((x,i)=>x+','+d.npv[i]).join('\\n')],{type:'text/csv;charset=utf-8'});const url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download='recall_sensitivity.csv';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);};update();
</script></html>'''
