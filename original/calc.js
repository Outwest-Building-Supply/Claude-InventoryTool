// Run the planner page headlessly and dump planner min/max + order qty for every item-yard.
// usage: node calc.js <planner.html> <stockdocs_dir> <out.json>
const {chromium}=require('playwright');const fs=require('fs'),path=require('path');
(async()=>{
 const [html,sdir,out]=process.argv.slice(2);
 const docs={};
 for(const f of fs.readdirSync(sdir)) if(f.endsWith('.json')) docs['stock/'+f.replace('.json','')]=JSON.parse(fs.readFileSync(path.join(sdir,f),'utf8'));
 const b=await chromium.launch();const p=await b.newPage();
 await p.addInitScript(d=>{
   const snap=k=>({exists:!!d[k],data:()=>d[k]});
   const db={doc:k=>({onSnapshot:(cb)=>{setTimeout(()=>cb(snap(k)),0);return()=>{}},get:async()=>snap(k),set:async()=>{},update:async()=>{}})};
   window.claude={use:async n=>n==='db'?db:{canEdit:async()=>false,id:async()=>null,profiles:async()=>({})}};
   try{localStorage.clear()}catch(e){}
 },docs);
 await p.goto('file://'+path.resolve(html));
 await p.waitForFunction(()=>window.__planner&&window.__planner.S.cur&&window.__planner.S.cur.size>1000,null,{timeout:60000});
 await p.waitForTimeout(1500);
 const rows=await p.evaluate(()=>{const {D,calc}=window.__planner;return D.rows.map(r=>{const o=calc(r);const c=o.cur||{};
   return {y:r.y,c:r.c,d:r.d,g:r.g,lg:r.lg,s:r.s,abc:r.abc,dw:r.own?r.own.dw:r.dw,dwNet:r.dw,uc:r.uc,sal:r.own?r.own.sal:r.sal,salNet:r.sal,pk:r.pk||null,pku:r.pku||null,lift:r.lift||null,
     role:r.role||null,lm:r.lm??null,lp:r.lp??null,hub:r.hub||null,hubY:r.hubY||null,syn:!!r.syn,stock:o.stock,min:o.min,max:o.max,need:!!o.need,buy:o.buy||0,
     oh:c.oh??null,oo:c.oo??null,bmin:c.min??null,bmax:c.max??null,has:o.cur!=null&&c.oh!=null}})});
 fs.writeFileSync(out,JSON.stringify(rows));console.log('rows',rows.length,'need',rows.filter(r=>r.need).length);
 await b.close()})();
