// Is "first in p% of re-runs" honest? Events with a known best team; compare the stated chance with how
// often the stated winner really is the best. node bench/calibration.mjs
const m = await import(new URL("../docs/sheet.mjs", import.meta.url));
for (const [noise, bias] of [[10, 8], [5, 4], [15, 12]]) {
 let x=7;const r=()=>(x=(x*16807)%2147483647)/2147483647;const g=()=>Math.sqrt(-2*Math.log(r()+1e-12))*Math.cos(2*Math.PI*r());
 const bins=[[0,.3],[.3,.5],[.5,.7],[.7,.9],[.9,1.01]].map(b=>({b,n:0,hit:0,p:0}));
 for(let e=0;e<500;e++){const T=24,J=6;const q=Array.from({length:T},()=>10*g()),len=Array.from({length:J},()=>bias*g());
  const sc=new Map();for(let t=0;t<T;t++)for(let k=0;k<3;k++){const j=(t*3+k+Math.floor(t/2))%J;sc.set(t+'_'+j,{team:'T'+t,judge:'J'+j,score:60+q[t]+len[j]+noise*g()})}
  const s2=[...sc.values()];const w=m.ranking(m.fit(s2).quality)[0];const p=m.confidence(s2,200,e+1).win.get(w)??0;
  const best='T'+q.indexOf(Math.max(...q));const bin=bins.find(b=>p>=b.b[0]&&p<b.b[1]);bin.n++;bin.p+=p;bin.hit+=(w===best)}
 console.log('noise',noise,'bias',bias, bins.filter(b=>b.n).map(b=>`stated ${(b.p/b.n).toFixed(2)} actual ${(b.hit/b.n).toFixed(2)} (n ${b.n})`).join(' | '))}
