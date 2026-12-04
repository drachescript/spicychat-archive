import {publicMetricPoints,metricWindow,metricSummary} from './bot-metric-history.js';
const SOURCES=["typesense","typesense:latest","typesense:explore","typesense:popular","typesense:trending","typesense:top-rated","character-api"];
const DAYS=86400000;
const esc=v=>String(v??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const fmt=v=>v==null?"—":Number(v).toLocaleString(undefined,{maximumFractionDigits:2});
const count=v=>Number.isSafeInteger(v)&&v>=0;
const when=v=>typeof v==="string"&&/^\d{4}-\d{2}-\d{2}T/.test(v)&&/(?:Z|[+-]\d{2}:\d{2})$/.test(v)&&Number.isFinite(Date.parse(v))?Date.parse(v):null;
const table=(headers,rows)=>rows.length?'<div style="overflow:auto"><table class="stats-table"><thead><tr>'+headers.map(x=>'<th>'+esc(x)+'</th>').join("")+'</tr></thead><tbody>'+rows.map(row=>'<tr>'+row.map(x=>'<td>'+x+'</td>').join("")+'</tr>').join("")+'</tbody></table></div>':'<p class="detail-sub">Not enough comparable observations yet.</p>';
const safeId=id=>typeof id==="string"&&/^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/.test(id);
const link=row=>safeId(row.id)?'<a href="../bot/?id='+encodeURIComponent(row.id)+'">'+esc(row.name||row.id)+'</a>'+(row.title?'<br><small>'+esc(row.title)+'</small>':""):'—';
export function milestones(rows,thresholds=[100,1000,10000,100000,1000000,10000000]){
  return thresholds.flatMap(threshold=>{
    const index=rows.findIndex(p=>p.value>=threshold);
    if(index<0)return [];
    return [{threshold,observedAt:rows[index].at,previousBelow:index>0&&rows[index-1].value<threshold?rows[index-1].at:null,alreadyReached:index===0}];
  });
}
export function editComparisons(record,rows,days=7,asOf=null){
  const cutoff=asOf==null?Infinity:when(/^\d{4}-\d{2}-\d{2}$/.test(asOf)?asOf+"T23:59:59.999Z":asOf);
  if(cutoff===null)return [];
  const names=new Set(["title","description","greeting","greetings","persona","personality","definition","character_definition","characterDefinition","scenario","dialogue","example_dialogue","example_dialogues"]);
  const edits=[...new Set((Array.isArray(record.fieldHistory)?record.fieldHistory:[]).filter(e=>e&&SOURCES.includes(e.source)&&e.source!=="character-api"&&names.has(String(e.path||"").split(".").pop())&&["changed","value","value-change"].includes(e.kind)&&typeof e.from==="string"&&typeof e.to==="string"&&e.from!==e.to&&when(e.at)!=null&&when(e.at)<=cutoff).map(e=>when(e.at)))].sort((a,b)=>a-b);
  // Require observed points on each side, no neighboring known edit within the comparison window.
  return edits.slice(-30).flatMap(t=>{
    if(edits.some(other=>other!==t&&Math.abs(other-t)<=days*DAYS))return [];
    const left=rows.filter(p=>when(p.at)>=t-days*DAYS&&when(p.at)<t);
    const right=rows.filter(p=>when(p.at)>t&&when(p.at)<=t+days*DAYS);
    const monotonic=series=>series.every((p,i)=>i===0||p.value>=series[i-1].value);
    if(!monotonic(left)||!monotonic(right))return [];
    const a=metricSummary(left),b=metricSummary(right);
    if(a.spanDays==null||b.spanDays==null||a.spanDays<1||b.spanDays<1||a.delta<0||b.delta<0)return [];
    return [{at:new Date(t).toISOString(),before:a.delta/a.spanDays,after:b.delta/b.spanDays,beforeDays:a.spanDays,afterDays:b.spanDays}];
  });
}
export function concentration(rows){
  const nums=rows.filter(r=>["public","deleted"].includes(r.status)&&count(r.messages)).map(r=>r.messages).sort((a,b)=>b-a);
  const sum=nums.reduce((a,b)=>a+b,0);
  return {n:nums.length,total:sum,top1:sum?nums[0]/sum:null,top10:sum?nums.slice(0,10).reduce((a,b)=>a+b,0)/sum:null};
}
export function freshness(at,now=Date.now()){
  const t=when(at);if(t===null||t>now)return "Unknown";
  const days=Math.floor((now-t)/DAYS);
  return days===0?"Within 24 hours":days+(days===1?" day old":" days old")+(days>30?" · stale":"");
}
function ageBand(days){return days<=7?"0-7d":days<=30?"8-30d":days<=90?"31-90d":days<=365?"91-365d":"366d-plus";}
function nativeDate(v){
  if(typeof v==="number"&&Number.isFinite(v)&&v>0){const t=v>=1e11?v:v*1000;return Number.isFinite(new Date(t).getTime())&&new Date(t).getUTCFullYear()>=2000?t:null;}
  return when(v);
}
export function botCohort(record,points){
  if(record?.status?.current!=="public")return null;
  const candidates=points.filter(p=>p.field==="num_messages").slice().sort((a,b)=>when(b.at)-when(a.at)||SOURCES.indexOf(a.source)-SOURCES.indexOf(b.source));
  for(const p of candidates){
    const doc=record.current?.[p.source],at=when(record.sources?.[p.source]?.lastSeenAt);
    if(!doc||at!==when(p.at)||doc.num_messages!==p.value||!count(p.value))continue;
    if(doc.visibility!=null&&doc.visibility!=="public")continue;
    if(p.source==="character-api"&&doc.visibility!=="public")continue;
    const dates=["createdAt","created_at"].filter(k=>doc[k]!=null).map(k=>nativeDate(doc[k]));
    if(!dates.length||dates[0]==null||dates.some(t=>t!==dates[0])||dates[0]>at)continue;
    const age=Math.floor((at-dates[0])/DAYS);
    return {source:p.source,at:p.at,age:age,band:ageBand(age),messages:p.value,size:typeof doc.definition_size_category==="string"?doc.definition_size_category.toLowerCase():null};
  }
  return null;
}
export function mountBotInsights(root,record,asOf=null,base=""){
  if(!root)return;
  const points=publicMetricPoints(record,asOf);
  const sources=SOURCES.filter(s=>points.some(p=>p.field==="num_messages"&&p.source===s));
  if(!sources.length){root.innerHTML='<h2>Performance insights</h2><p>No eligible public message-counter evidence yet.</p>';return;}
  root.innerHTML='<h2>Performance insights</h2><p class="detail-sub">Historical milestones and observed counter changes, not private creator analytics.</p><label>Counter source <select data-insight-source>'+sources.map(s=>'<option>'+s+'</option>').join("")+'</select></label><div data-insight-output></div>'+(!asOf&&base?'<button class="secondary-button" data-peer type="button">Compare with similar archived bots</button><div data-peer-result></div>':'');
  const sel=root.querySelector("[data-insight-source]"),out=root.querySelector("[data-insight-output]");
  const render=()=>{
    const rows=metricWindow(points,"num_messages",sel.value),last=rows.at(-1),recent=metricSummary(metricWindow(points,"num_messages",sel.value,7));
    const m=milestones(rows),edits=editComparisons(record,rows,7,asOf).filter(e=>!asOf||when(e.at)<=when(last.at));
    out.innerHTML='<p>Latest source observation: '+esc(last.at)+' · '+esc(freshness(last.at))+'</p><p>Last 7-day series window: '+(recent.delta==null?"insufficient endpoints":esc(fmt(recent.delta)+" net change over "+fmt(recent.spanDays)+" observed days"))+'</p><h3>Milestones</h3>'+table(["Counter threshold","First observed at/above","Prior below observation"],m.map(x=>[fmt(x.threshold),esc(x.observedAt),esc(x.previousBelow??"Already reached at first sample")]))+'<h3>Before and after recorded edits</h3><p class="detail-sub">Nonoverlapping observed edits only; at least two points and one day on each side. A change in rate is not evidence that the edit caused it.</p>'+table(["Observed edit","Before counter change/day","After counter change/day","Actual spans (days)"],edits.map(e=>[esc(e.at),fmt(e.before),fmt(e.after),fmt(e.beforeDays)+" / "+fmt(e.afterDays)]));
  };sel.addEventListener("change",render);render();
  const button=root.querySelector("[data-peer]");
  if(button)button.addEventListener("click",async()=>{
    const target=root.querySelector("[data-peer-result]");button.disabled=true;
    try{
      const cohort=botCohort(record,points);
      if(!cohort||freshness(cohort.at).includes("stale")){target.textContent="Comparable current age and counter evidence unavailable or stale.";return;}
      const res=await fetch(base.replace(/\/$/,"")+"/indexes/tag-stats.json",{cache:"no-cache"});
      if(!res.ok)throw Error("Index unavailable");
      const report=(await res.json()).performance;
      if(!report||report.schemaVersion!==1||freshness(report.generatedAt)==="Unknown"||freshness(report.generatedAt).includes("stale"))throw Error("Performance index not ready or stale");
      const key=cohort.source+"|"+cohort.band;
      const groups=[["Same age and source",report.groups?.[key]],["Same age, source and definition size",report.groups?.[key+"|size:"+cohort.size]]].filter(([,g])=>g?.count>=20);
      target.innerHTML='<p>Bot: '+fmt(cohort.messages)+' at age '+fmt(cohort.age)+' days ('+esc(cohort.source)+'). Published peer cohort '+esc(report.generatedAt)+'. Cohorts include the bot itself if indexed. Counter totals are not user engagement rates.</p>'+table(["Peer cohort","Sample","Mean counter"],groups.map(([label,g])=>[esc(label),fmt(g.count),fmt(g.sum/g.count)]));
    }catch{target.textContent="Peer comparisons are not available yet.";}finally{button.disabled=false;}
  });
}
export function portfolioConcentrationMarkup(rows){
  const x=concentration(rows);
  return '<p class="detail-sub">Indexed counter concentration (asynchronous legacy summaries, not account totals): '+fmt(x.n)+' bots with numeric counters. Top bot: '+(x.top1==null?"—":fmt(x.top1*100)+"%")+'; top ten: '+(x.top10==null?"—":fmt(x.top10*100)+"%")+'. Missing values excluded; filtered portfolio only.</p>';
}
export function classificationMarkup(report){
  const c=report?.counts||{},n=c["classification/records"],total=report?.coverage?.byCreationType?.chatbot;
  if(!Number.isSafeInteger(n)||n<=0||!Number.isSafeInteger(total)||n>total)return '<h3>Public classification research</h3><p>Classification coverage unavailable.</p>';
  const categories=[...new Set(Object.keys(c).filter(k=>/^classification\/[a-z-]+\/(nativeTagOnly|textLabelOnly|both)$/.test(k)).map(k=>k.split("/")[1]))].sort();
  const rows=categories.flatMap(k=>{
    const values=["nativeTagOnly","textLabelOnly","both"].map(field=>c["classification/"+k+"/"+field]??0);
    if(values.some(v=>!Number.isSafeInteger(v)||v<0)||values.reduce((a,b)=>a+b,0)>n)return [];
    return [[esc(k),...values.map(fmt),fmt(100*values.reduce((a,b)=>a+b,0)/n)+"%"]];
  });
  const knownCount=k=>Number.isSafeInteger(c[k])&&c[k]>=0&&c[k]<=n?fmt(c[k]):"—";
  return '<h3>Public classification research</h3><p>'+fmt(n)+' / '+fmt(total)+' chatbot checkpoint records have eligible public metadata projections. This is a partial refreshed corpus, not a representative population survey. Native tags and title/name candidates are separate; no label does not establish AnyPOV or a single character.</p><p>No explicit POV label in available fields: '+knownCount("classification/noExplicitPOV")+'; potential explicit conflicts: '+knownCount("classification/potentialConflict")+'.</p>'+table(["Category","Native tag only","Text candidate only","Both","% of eligible"],rows);
}
export async function mountGlobalPerformance(root,base,reportUrl){
  if(!root)return;
  root.innerHTML='<h2>Public chatbot performance research</h2><button class="secondary-button" type="button" data-load>Load performance comparisons</button><div data-results></div>';
  const b=root.querySelector("[data-load]"),out=root.querySelector("[data-results]");
  b.addEventListener("click",async()=>{b.disabled=true;out.textContent="Loading published aggregates…";
    const get=async url=>{const res=await fetch(url,{cache:"no-cache"});if(!res.ok)throw Error("HTTP "+res.status);return res.json();};
    try{
      const [tag,optimizer]=await Promise.all([get(base.replace(/\/$/,"")+"/indexes/tag-stats.json").catch(()=>null),get(reportUrl).catch(()=>null)]);
      const p=tag?.performance,counts=optimizer?.counts||{};
      let body="";
      if(p?.schemaVersion===1){
        body+='<p>Published '+esc(p.generatedAt)+' · '+fmt(p.coverage?.dated)+' dated counters of '+fmt(p.coverage?.publicIndexed)+' public indexed bots; '+fmt(p.coverage?.aged)+' fresh with native age; '+fmt(p.coverage?.changeEligible)+' with comparable ~7-day endpoints.</p><p class="detail-sub">Age at observation, not Archive age. Counter age ≤30 days at publication; different listing sources are not mixed. Rising/declining rank by net counter change across actual 6–8 day windows, not user activity.</p><label>Age/source cohort <select data-cohort>'+Object.keys(p.groups||{}).filter(k=>k.split("|").length===2).sort().map(k=>'<option>'+esc(k)+'</option>').join("")+'</select></label><div data-ranks></div>';
      }else body+='<p>Age cohort index has not been published yet.</p>';
      const groups=Object.entries(counts).filter(([k,v])=>k.startsWith("performance/")&&k.endsWith("/messages/count")&&v>=20).map(([k,n])=>{const prefix=k.slice(0,-5);return [k.split("/").slice(1,-2).join(" / "),n,(counts[prefix+"sum"]||0)/n];});
      body+='<h3>Definition characteristics and popularity</h3><p class="detail-sub">Optimizer public-record sample: '+fmt(counts["performance/eligibleBots"]??0)+' bots with eligible dated age/counter evidence in refreshed checkpoints, out of '+fmt(optimizer?.coverage?.byCreationType?.chatbot)+' bots in existing corpus checkpoints; new cohorts populate during normal refreshes. Minimum 20 per row. Same source and age bands, observational comparisons only.</p>'+table(["Source / age / dimension / category","Sample","Mean public counter"],groups.sort((a,b)=>b[1]-a[1]).slice(0,180).map(g=>[esc(g[0]),fmt(g[1]),fmt(g[2])]));
      body+=classificationMarkup(optimizer);
      out.innerHTML=body;
      const sel=out.querySelector("[data-cohort]"),ranks=out.querySelector("[data-ranks]");
      if(sel&&ranks){const render=()=>{const k=sel.value,g=p.groups[k];ranks.innerHTML=(g?'<p>'+fmt(g.count)+' eligible records; mean '+fmt(g.sum/g.count)+'</p>':'')+["","|rising","|declining"].map((suffix,i)=>'<h3>'+["Highest observed message counters","Rising counters","Declining counters"][i]+'</h3>'+table(i===0?["Chatbot","Counter","Age (days)","Observed"]:["Chatbot","Net change","Span (days)","Observed"],(p.leaders?.[k+suffix]||[]).map(x=>[link(x),fmt(i===0?x.messages:x.delta),fmt(i===0?x.ageDays:x.days),esc(x.at)]))).join("");};sel.addEventListener("change",render);render();}
    }catch{out.textContent="Performance research could not load.";}finally{b.disabled=false;}
  });
}
