#!/usr/bin/env python3
"""Write planner_fixture.html: a small, made-up planner page for tests/test_planner_minmax.py.

Every item code, description, supplier, line group, number and constant here is
invented. The script block has the same structure as the planner page's engine
section (constants, zOf, pack pass, steelQty, hub pass, ABC, the default
settings S, calc), with made-up constants and no UI.

usage: python3 tests/fixtures/planner_minmax/make_fixture.py
then, with node:  node tests/fixtures/planner_minmax/run_engine.js \
    tests/fixtures/planner_minmax/planner_fixture.html > tests/fixtures/planner_minmax/ref.json
"""
import json
import os
import random

HERE = os.path.dirname(os.path.abspath(__file__))
YARDS = ['Grand Junction', 'Glenwood Springs', 'Montrose', 'Durango', 'Eagle']

ENGINE = r"""
(function(){
const D=JSON.parse(document.getElementById('data').textContent);
const YARDS=['Grand Junction','Glenwood Springs','Montrose','Durango','Eagle'];
const BUNK={"ZDW12":40,"ZDW8":36};
const LIFT={"Grand Junction|ZS362-10":[48,[24],"made up"],"Montrose|ZS362-10":[45,[],"made up"],"Durango|ZS362-10":[50,[],"made up"],"Grand Junction|ZS362-16":[48,[24],"made up"],"Eagle|ZOT1":[30,[],"made up"]};
const HUB='Grand Junction',HUB_GW='Glenwood Springs',GW_NET=new Set(['Glenwood Springs','Eagle']),HUB_LEAF={"ACT": ["Zeta Tile"], "Grid": ["Zeta Grid", "Zeta Wire"], "Insulation": ["Zeta Batt"], "Stucco/Plaster": ["Zeta Stucco", "Zeta Lath"]};
const LEAF2HUB={};Object.entries(HUB_LEAF).forEach(([d,ls])=>ls.forEach(l=>LEAF2HUB[l]=d));
const BOX={"ZBX1": 30, "ZBX2": 12};
const DW_RCPT=new Set(['ZRC1','ZRC2']);
const STEEL_LG=new Set(['Zeta Stud','6" Zeta Track']);const isSteel=r=>/^Steel/.test(r.g)||(r.g==='Other'&&STEEL_LG.has(r.lg)), isDry=r=>/^Drywall( - Standard)?$/.test(r.g);
const store={get(k,d){try{const v=localStorage.getItem('obsrp:'+k);return v==null?d:JSON.parse(v)}catch(e){return d}},set(k,v){try{localStorage.setItem('obsrp:'+k,JSON.stringify(v))}catch(e){}}};
function zOf(p){p=Math.min(.999,Math.max(.5,p/100));
 const a=[-39.6968302866538,220.946098424521,-275.928510446969,138.357751867269,-30.6647980661472,2.50662827745924],b=[-54.4760987982241,161.585836858041,-155.698979859887,66.8013118877197,-13.2806815528857],c=[-.00778489400243029,-.322396458041136,-2.40075827716184,-2.54973253934373,4.37466414146497,2.93816398269878],d=[.00778469570904146,.32246712907004,2.445134137143,3.75440866190742];
 const pl=.02425;let q,r;if(p<pl){q=Math.sqrt(-2*Math.log(p));return(((((c[0]*q+c[1])*q+c[2])*q+c[3])*q+c[4])*q+c[5])/((((d[0]*q+d[1])*q+d[2])*q+d[3])*q+1)}
 if(p<=1-pl){q=p-.5;r=q*q;return(((((a[0]*r+a[1])*r+a[2])*r+a[3])*r+a[4])*r+a[5])*q/(((((b[0]*r+b[1])*r+b[2])*r+b[3])*r+b[4])*r+1)}
 q=Math.sqrt(-2*Math.log(1-p));return-(((((c[0]*q+c[1])*q+c[2])*q+c[3])*q+c[4])*q+c[5])/((((d[0]*q+d[1])*q+d[2])*q+d[3])*q+1)}
D.rows.forEach(r=>{const m=/(\d+)\s*(?:pcs?\/|\/)\s*(Bunk|Pallet|Bundle)/i.exec(r.d)||/(\d+)-pallet/i.exec(r.d);if(m){r.pk=+m[1];r.pku=(m[2]||'Pallet').toLowerCase()}const bx=BOX[r.c.toUpperCase()];if(bx){r.pk=bx;r.pku='box'}const b=BUNK[r.c.toUpperCase()];if(b){r.pk=b;r.pku='bunk'}if(isSteel(r)){delete r.pk;delete r.pku;const L=LIFT[r.y+'|'+r.c.toUpperCase()];if(L){r.lift=L[0];r.half=L[1];r.liftSrc=L[2]}}r._b={pk:r.pk,pku:r.pku,lift:r.lift,half:r.half,liftSrc:r.liftSrc}});
function steelQty(q,r){if(!(q>0))return 0;const L=(/-(\d+)$/.exec((r.c||'').trim())||[0,0])[1]>=16?0:r.lift;if(!L)return Math.ceil(Math.max(q,10)/10)*10;const H=(r.half&&r.half.length?r.half[0]:(L%2===0?L/2:L));return Math.ceil(q/H)*H}
const HUBSET=store.get('hub2',{on:true,lt:2,lp:5,cyc:1});
D.rows.forEach(r=>{r.hub=LEAF2HUB[r.lg]||null;r.hubY=r.hub?(r.hub==='Insulation'&&GW_NET.has(r.y)?HUB_GW:HUB):null});
if(HUBSET.on){const by={};D.rows.forEach(r=>{if(r.hub){const k=r.hubY+'|'+r.c.toUpperCase();(by[k]=by[k]||[]).push(r)}});
 const sidx=r=>(D.seas[r.y+'|'+r.g]||D.seas._company);
 Object.values(by).forEach(rs=>{const HY=rs[0].hubY;let g=rs.find(r=>r.y===HY);const tw=rs.reduce((a,r)=>a+r.dw,0);
  const lt=g&&g.ln>0?g:rs.slice().sort((a,b)=>b.ln-a.ln)[0];
  const net={own:g?g.dw:0,yards:rs.filter(r=>r.y!==HY).map(r=>[r.y,r.dw,r.h])};
  const seas=sidx(g||rs[0]).map((_,m)=>tw>0?rs.reduce((a,r)=>a+r.dw*sidx(r)[m],0)/tw:sidx(g||rs[0])[m]);
  if(!g){const b=rs.slice().sort((a,b)=>b.h-a.h)[0];g=JSON.parse(JSON.stringify(b));g.y=HY;g.syn=true;g.ls=null;g.t13=0;g.t13p=0;g.uc=rs.find(r=>r.uc)?.uc??null;g.m=g.m.map(()=>0);D.rows.push(g)}
  g.own={dw:g.syn?0:g.dw,h:g.syn?0:g.h,sal:g.syn?0:g.sal};
  g.dw=tw;g.sd=Math.sqrt(rs.reduce((a,r)=>a+r.sd*r.sd,0));g.h=rs.reduce((a,r)=>a+r.h,0);g.sal=rs.reduce((a,r)=>a+r.sal,0);g.gm=rs.reduce((a,r)=>a+(r.gm||0),0);
  if(g.syn)g.m=rs.reduce((acc,r)=>acc.map((v,k)=>v+r.m[k]),g.m.map(()=>0));
  g.lm=lt.lm;g.lp=lt.lp;g.ln=lt.ln;g.lb=lt===g?g.lb:lt.lb+' ('+lt.y+')';g.seas=seas;g.net=net;g.role='hub';
  rs.forEach(r=>{if(r.y!==HY)r.role='spoke'})})}
YARDS.forEach(y=>{const rs=D.rows.filter(r=>r.y===y).sort((a,b)=>b.h-a.h||b.sal-a.sal);const tot=rs.reduce((s,r)=>s+Math.max(0,r.h),0);let cum=0;rs.forEach(r=>{cum+=Math.max(0,r.h);const f=cum/tot;r.abc=f<=.8||r===rs[0]?'A':f<=.95?'B':'C'})});
const asof=new Date(D.asof+'T00:00:00');
const S={fm:(asof.getMonth()+1)%12+1,sl:store.get('sl2',{A:99.5,B:99,C:90}),minHits:store.get('minHits',6),ovr:store.get('ovr',{}),ssMode:store.get('ssMode','calc'),sw:store.get('sw',{A:1,B:1,C:.5}),ssPct:store.get('ssPct',100),ssItem:store.get('ssItem',{}),cap:store.get('cap2',{A:3,B:3,C:1}),hub:store.get('hub2',{on:true,lt:2,lp:5,cyc:1}),cyc:store.get('cyc',{dw:1,st:2,ot:2})};
function calc(r){
  const idx=(r.seas||D.seas[r.y+'|'+r.g]||D.seas._company)[S.fm-1];
  const dwF=r.dw*idx, sdF=r.sd*idx;
  const ov=S.ovr[r.s];
  const sp=r.role==='spoke';
  const Lm=sp?S.hub.lt:ov!=null?ov:r.lm, Lp=sp?Math.max(S.hub.lt,S.hub.lp):ov!=null?Math.max(ov,r.lp-r.lm+ov):r.lp;
  const sdL=Math.max(0,(Lp-Lm)/1.2816);
  const stl=isSteel(r)&&!sp;
  const z=stl?zOf(99.9):zOf(S.sl[r.abc]);
  const stock=r.h>=S.minHits;
  const ssCalc=z*Math.sqrt((Lm/7)*sdF*sdF+dwF*dwF*Math.pow(sdL/7,2));
  const key=r.y+'|'+r.c, man=S.ssItem[key];
  let ss,ssHow;
  if(man!=null){ss=man;ssHow='manual'}
  else if(S.ssMode==='weeks'){ss=dwF*S.sw[r.abc];ssHow='weeks'}
  else if(S.ssMode==='units'){ss=ssCalc*S.ssPct/100;ssHow='pct'}
  else {ss=ssCalc;ssHow='calc'}
  let capped=false;if(ssHow==='calc'||ssHow==='pct'){const cap=dwF*(stl?4:S.cap[r.abc]);if(ss>cap){ss=cap;capped=true}}
  if(stl&&ss<dwF)ss=dwF;
  const ltd=dwF*Lm/7;
  const cyc=sp?S.hub.cyc:isDry(r)?S.cyc.dw:isSteel(r)?S.cyc.st:S.cyc.ot;
  let lot=Math.max(1,dwF*cyc),lotHow='';
  if(sp){lot=Math.ceil(lot);lotHow='spoke'}
  else if(isSteel(r)){lot=steelQty(lot,r);lotHow=r.lift?'steel-lift':'steel-10'}
  else if(!r.pk&&DW_RCPT.has(r.c.toUpperCase())&&r.lot>0){lot=Math.ceil(lot/r.lot)*r.lot;lotHow='rcpt'}
  else if(r.pk){lot=Math.ceil(lot/r.pk)*r.pk;lotHow='pk'}
  else lot=Math.ceil(lot);
  let min=stock?Math.ceil(ltd+ss):0;if(stl&&min>0)min=Math.ceil(min/10)*10;const bk=!sp&&r.pku==='bunk'&&r.pk>0;if(bk&&min>0)min=Math.ceil(min/r.pk)*r.pk;let max=stock?Math.ceil(min+lot):0;
  return {idx,dwF,sdF,Lm,Lp,sdL,z,ss,ssCalc,ssHow,capped,ltd,lot,min,max,stock,bk,cyc,lotHow}}
window.__planner={D,calc,S};
})();
"""


def row(y, c, d, g, lg, h, dw, sd, lm=14, lp=21, ln=4, uc=2.5, lot=None, sal=None, m=None, **kw):
    r = {'y': y, 'c': c, 'd': d, 'g': g, 'lg': lg, 'u': 'EA', 's': kw.pop('s', 'ZETA SUPPLY CO'),
         'h': h, 'dw': dw, 'sd': sd, 'sal': sal if sal is not None else round(dw * 52 * 3.1, 2),
         't13': round(dw * 13, 1), 't13p': round(dw * 12, 1), 'lm': lm, 'lp': lp,
         'lb': 'made-up receipts', 'ln': ln, 'uc': uc, 'lot': lot, 'ls': '2026-11-01',
         'm': m if m is not None else [round(dw * 4.3)] * 24, 'gm': round(dw * 40, 2)}
    r.update(kw)
    return r


def build():
    GJ, GW, MO, DU, EA = YARDS
    rows = [
        # plain item, hand-computed in the tests (GJ, h 20)
        row(GJ, 'ZPL1', 'ZETA PLAIN WIDGET', 'Fasteners', 'Zeta Screws', 20, 10, 4, lm=14, lp=21),
        # pack sizes from the description
        row(GJ, 'ZPK1', 'ZETA PANEL 24 pcs/Bunk', 'Ceiling Panels', 'Zeta Panels', 12, 6, 3),
        row(GJ, 'ZPK2', 'ZETA MUD 48/Pallet', 'Joint Treatment', 'Zeta Mud', 15, 9, 4),
        row(GJ, 'ZPK3', 'ZETA BAG 60-pallet', 'Joint Treatment', 'Zeta Mud', 9, 5, 2),
        row(MO, 'ZPK4', 'ZETA BEAD 12 PC/BUNDLE', 'Drywall Trim', 'Zeta Bead', 10, 4, 2),
        # BOX wins over the description, BUNK wins over both
        row(GJ, 'ZBX1', 'ZETA TRIM 10/Pallet', 'Drywall Trim', 'Zeta Bead', 11, 7, 3),
        row(GJ, 'ZDW12', 'ZETA BOARD 30/Pallet', 'Drywall', 'Zeta Board', 30, 55, 20),
        row(MO, 'zdw8', 'ZETA BOARD 8', 'Drywall - Standard', 'Zeta Board', 14, 12, 9),
        # steel: lift with a half bunk, odd lift, even lift, 16 ft (10s), no lift (10s), Other + STEEL_LG
        row(GJ, 'ZS362-10', 'ZETA STUD 10', 'Steel', 'Zeta Stud', 40, 60, 25, lm=10, lp=30),
        row(MO, 'ZS362-10', 'ZETA STUD 10', 'Steel', 'Zeta Stud', 22, 20, 9),
        row(DU, 'ZS362-10', 'ZETA STUD 10', 'Steel', 'Zeta Stud', 18, 14, 8),
        row(GJ, 'ZS362-16', 'ZETA STUD 16', 'Steel', 'Zeta Stud', 25, 11, 6),
        row(GJ, 'ZS600-12', 'ZETA TRACK 12', 'Steel', 'Zeta Track', 16, 7, 5),
        row(EA, 'ZOT1', 'ZETA ANGLE', 'Other', '6" Zeta Track', 9, 3, 2),
        # receipt lot (DW_RCPT), and a pack that beats it
        row(GJ, 'ZRC1', 'ZETA SHAFTWALL', 'Drywall', 'Zeta Board', 8, 9, 6, lot=25),
        row(GJ, 'ZRC2', 'ZETA SHAFTWALL 20/Bunk', 'Drywall', 'Zeta Board', 8, 9, 6, lot=25),
        # minHits gate
        row(DU, 'ZMH5', 'ZETA SLOW 5', 'Tools', 'Zeta Tools', 5, 2, 1),
        row(DU, 'ZMH6', 'ZETA SLOW 6', 'Tools', 'Zeta Tools', 6, 2, 1),
        # hub: ACT with a GJ row (GJ has no receipts, lead from the most receipts)
        row(GJ, 'ZACT1', 'ZETA TILE 2X2', 'Ceiling Panels', 'Zeta Tile', 20, 8, 3, lm=20, lp=30, ln=0),
        row(MO, 'ZACT1', 'ZETA TILE 2X2', 'Ceiling Panels', 'Zeta Tile', 12, 5, 2, lm=9, lp=12, ln=7),
        row(EA, 'ZACT1', 'ZETA TILE 2X2', 'Ceiling Panels', 'Zeta Tile', 9, 3, 2, lm=11, lp=15, ln=3),
        # hub: grid with no GJ row (synthetic GJ row)
        row(MO, 'ZGR1', 'ZETA MAIN TEE', 'Suspension', 'Zeta Grid', 14, 6, 3, lm=12, lp=18, ln=5, uc=None),
        row(DU, 'ZGR1', 'ZETA MAIN TEE', 'Suspension', 'Zeta Grid', 20, 4, 2, lm=16, lp=25, ln=9, uc=3.25),
        # insulation: Glenwood network (Glenwood + Eagle) and GJ network (GJ + Montrose)
        row(GW, 'ZIN1', 'ZETA BATT R13', 'Insulation', 'Zeta Batt', 10, 7, 3, ln=2),
        row(EA, 'ZIN1', 'ZETA BATT R13', 'Insulation', 'Zeta Batt', 8, 4, 2, ln=1),
        row(GJ, 'ZIN1', 'ZETA BATT R13', 'Insulation', 'Zeta Batt', 25, 15, 6, ln=6),
        row(MO, 'ZIN1', 'ZETA BATT R13', 'Insulation', 'Zeta Batt', 7, 3, 2, ln=1),
        row(EA, 'ZIN2', 'ZETA BATT R19', 'Insulation', 'Zeta Batt', 9, 5, 2, ln=2),
        # stucco: no GJ row (synthetic), spokes at Durango and Eagle; ties on hits
        row(DU, 'ZST1', 'ZETA BASE COAT', 'Stucco', 'Zeta Stucco', 10, 3, 2, ln=3),
        row(EA, 'ZST1', 'ZETA BASE COAT', 'Stucco', 'Zeta Stucco', 10, 4, 3, ln=3),
        # a lower-case code, a null lead time, a yard outside YARDS (NaN in the page)
        row(GW, 'zlc1', 'ZETA LOWER', 'Masking Materials', 'Zeta Tape', 12, 6, 3),
        row(GW, 'ZNL1', 'ZETA NO LEAD', 'Fasteners', 'Zeta Screws', 11, 5, 2, lm=None, lp=None, ln=None),
        row('Zeta Yard', 'ZXY1', 'ZETA ELSEWHERE', 'Fasteners', 'Zeta Screws', 30, 9, 3),
        # despike: a lone spike in the last 12 months (ann), a steel spike (flag only)
        row(MO, 'ZSP1', 'ZETA SPIKY', 'Fasteners', 'Zeta Screws', 14, 8, 6, ann=True,
            m=[30, 32, 28, 31, 29, 30, 33, 27, 30, 31, 29, 30, 31, 30, 28, 900, 30, 31, 29, 30, 32, 28, 30, 31]),
        row(MO, 'ZSP2', 'ZETA STEEL SPIKY', 'Steel', 'Zeta Stud', 14, 8, 6,
            m=[30, 32, 28, 31, 29, 30, 33, 27, 30, 31, 29, 30, 31, 30, 28, 950, 30, 31, 29, 30, 32, 28, 30, 31]),
    ]
    rnd = random.Random(1216)
    groups = [('Fasteners', 'Zeta Screws'), ('Joint Treatment', 'Zeta Mud'), ('Tools', 'Zeta Tools'),
              ('Drywall', 'Zeta Board'), ('Steel', 'Zeta Stud'), ('Masking Materials', 'Zeta Tape'),
              ('Ceiling Panels', 'Zeta Tile'), ('Suspension', 'Zeta Wire'), ('Stucco', 'Zeta Lath'),
              ('Other', 'Zeta Misc')]
    for i in range(60):
        y = YARDS[i % 5]
        g, lg = groups[rnd.randrange(len(groups))]
        h = rnd.choice([0, 1, 3, 5, 6, 7, 9, 12, 18, 25, 40, 75])
        dw = round(rnd.uniform(0, 40), 3)
        sd = round(dw * rnd.uniform(.2, 1.4), 3)
        lm = rnd.choice([3, 5, 7, 10, 14, 21, 28])
        lp = lm + rnd.choice([0, 2, 5, 9, 14])
        d = rnd.choice(['ZETA THING', 'ZETA THING 24/Pallet', 'ZETA THING 16 pcs/Bunk',
                        'ZETA THING 2-pallet'])
        rows.append(row(y, f'ZR{i:03d}-{rnd.choice([8, 10, 12, 16, 20])}', d, g, lg, h, dw, sd,
                        lm=lm, lp=lp, ln=rnd.randrange(0, 9), sal=round(rnd.uniform(0, 9000), 2)))
    seas = {'_company': [0.82, 0.86, 0.95, 1.02, 1.1, 1.14, 1.12, 1.1, 1.05, 1.0, 0.9, 0.84]}
    seas[f'{GJ}|Steel'] = [0.7, 0.8, 0.9, 1.1, 1.2, 1.2, 1.15, 1.1, 1.05, 1.0, 0.95, 0.85]
    seas[f'{MO}|Ceiling Panels'] = [1.3, 1.1, 1.0, 1.0, 0.9, 0.9, 0.95, 1.0, 1.0, 1.0, 0.9, 0.95]
    seas[f'{EA}|Ceiling Panels'] = [0.6, 0.7, 0.9, 1.0, 1.2, 1.3, 1.3, 1.2, 1.0, 1.0, 0.9, 0.9]
    seas[f'{DU}|Suspension'] = [1.0] * 12
    months = [f'{2025 + (k + 0) // 12}-{(k % 12) + 1:02d}' for k in range(24)]
    data = {'asof': '2026-12-12', 'months': months, 'seas': seas, 'rows': rows,
            'ann': {GJ: {'since': '2025-01-01', 'wks': 52, 'k': 1}}}
    return ('<!DOCTYPE html><html><head><meta charset="utf-8"><title>Made-up planner</title></head>'
            '<body>\n<script id="data" type="application/json">' + json.dumps(data) +
            '</script>\n<script>' + ENGINE + '</script>\n</body></html>\n')


if __name__ == '__main__':
    with open(os.path.join(HERE, 'planner_fixture.html'), 'w', encoding='utf-8') as f:
        f.write(build())
    print('wrote planner_fixture.html')
