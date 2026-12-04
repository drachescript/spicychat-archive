// Public observations already available in the loaded bot record; no fetch or storage.
const SOURCES=["character-api","typesense","typesense:latest","typesense:trending","typesense:popular","typesense:top-rated","typesense:explore"];
export const METRICS={num_messages:"Public message counter",num_messages_24h:"Reported 24-hour message counter",rating_score:"Raw rating score",rating_count:"Reported rating count",token_count:"Reported token count"};
const valid=(field,v)=>typeof v==="number"&&Number.isFinite(v)&&(field==="rating_score"||(Number.isSafeInteger(v)&&v>=0));
const iso=v=>typeof v==="string"&&/^\d{4}-\d{2}-\d{2}T/.test(v)&&/(?:Z|[+-]\d{2}:\d{2})$/.test(v)&&Number.isFinite(Date.parse(v))?new Date(v).toISOString():null;
const list=v=>Array.isArray(v)?v:[];
const esc=v=>String(v??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const fmt=v=>v==null?"—":v.toLocaleString(undefined,{maximumFractionDigits:8});
export function publicMetricPoints(record,asOf=null){
  if(!["public","deleted"].includes(record?.status?.current)||!list(record.availabilityHistory).some(x=>x?.status==="public"&&SOURCES.includes(x.source)&&iso(x.from)))return [];
  // A date-only permalink means end of that UTC date; invalid inputs fail closed.
  const cut=typeof asOf==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(asOf)?asOf+"T23:59:59.999Z":asOf;
  const cutoff=cut===null?Infinity:Date.parse(iso(cut)||"");
  if(Number.isNaN(cutoff))return [];
  const snapshots=SOURCES.flatMap(source=>{
    const row=record.current?.[source],at=iso(record.sources?.[source]?.lastSeenAt);
    if(!row||typeof row!=="object"||Array.isArray(row)||!at||row.type==="META"||(row.character_id&&row.character_id!==record.id))return [];
    if(source==="character-api"?row.visibility!=="public":row.visibility!=null&&row.visibility!=="public")return [];
    return [{...row,source,at}];
  });
  const detailAt=snapshots.find(x=>x.source==="character-api")?.at;
  const points=new Map(),conflicts=new Set();
  for(const row of [...list(record.metrics?.history),...snapshots]){
    const at=iso(row?.at),source=row?.source;
    if(!at||Date.parse(at)>cutoff||!SOURCES.includes(source)||(source==="character-api"&&at!==detailAt))continue;
    for(const field of Object.keys(METRICS)){
      const value=row[field];if(!valid(field,value))continue;
      const key=[source,at,field].join("|");
      if(points.has(key)&&points.get(key).value!==value)conflicts.add(key);
      else points.set(key,{source,at,field,value});
    }
  }
  return [...points].filter(([k])=>!conflicts.has(k)).map(([,p])=>p).sort((a,b)=>a.at.localeCompare(b.at)||a.source.localeCompare(b.source)||a.field.localeCompare(b.field));
}
export function metricWindow(points,field,source,days=null){
  if(!Object.hasOwn(METRICS,field)||!SOURCES.includes(source))return [];
  const rows=points.filter(p=>p.field===field&&p.source===source);
  if(days===null||!rows.length)return rows;
  const end=Date.parse(rows.at(-1).at);
  return rows.filter(p=>Date.parse(p.at)>=end-days*86400000);
}
export function metricSummary(rows){
  if(!rows.length)return {samples:0,latest:null,delta:null,spanDays:null};
  const first=rows[0],latest=rows.at(-1),span=Date.parse(latest.at)-Date.parse(first.at);
  return {samples:rows.length,latest,delta:rows.length>1&&span>0?latest.value-first.value:null,spanDays:rows.length>1&&span>0?span/86400000:null};
}
export function metricCsv(rows){
  return "observed_at,source,field,value\n"+rows.map(p=>[p.at,p.source,p.field,p.value].join(",")).join("\n")+(rows.length?"\n":"");
}
export function indexedPortfolio(rows){
  const eligible=rows.filter(r=>["public","deleted"].includes(r.status));
  const values=eligible.filter(r=>valid("num_messages",r.messages)).map(r=>r.messages).sort((a,b)=>a-b),n=values.length;
  return {eligible:eligible.length,knownMessages:n,missingMessages:eligible.length-n,medianMessages:n?(n%2?values[(n-1)/2]:values[n/2-1]/2+values[n/2]/2):null,knownRawRatings:eligible.filter(r=>valid("rating_score",r.rating)).length};
}
const stat=(v,label)=>'<div class="stat"><b>'+esc(v)+'</b><span>'+esc(label)+'</span></div>';
export function portfolioMarkup(rows){
  const p=indexedPortfolio(rows);
  return '<h2>Indexed portfolio metrics</h2><p class="detail-sub">Current filters: '+fmt(p.eligible)+' public/deleted archive records. These asynchronous legacy index values lack individual metric provenance; they are not native creator analytics or verified historical series.</p><div class="stats-grid">'+stat(fmt(p.knownMessages),"Bots with numeric message counters")+stat(fmt(p.missingMessages),"Missing message counters")+stat(fmt(p.medianMessages),"Median indexed message counter")+stat(fmt(p.knownRawRatings),"Bots with numeric raw rating scores")+'</div>';
}
function plot(rows){
  if(!rows.length)return "";
  const min=Math.min(...rows.map(p=>p.value)),max=Math.max(...rows.map(p=>p.value)),start=Date.parse(rows[0].at),end=Date.parse(rows.at(-1).at);
  const dots=rows.map(p=>{
    const x=end===start?320:12+616*(Date.parse(p.at)-start)/(end-start);
    const y=max===min?70:128-116*((p.value-min)/(max-min));
    return '<circle cx="'+x.toFixed(2)+'" cy="'+y.toFixed(2)+'" r="3" fill="currentColor"><title>'+esc(p.at+" · "+fmt(p.value))+'</title></circle>';
  }).join("");
  return '<svg viewBox="0 0 640 140" width="100%" style="max-height:240px" role="img" aria-label="Sparse recorded observations; no interpolated daily values">'+dots+'</svg><p class="detail-sub">Observed range: '+fmt(min)+' to '+fmt(max)+' · '+esc(rows[0].at.slice(0,10))+' to '+esc(rows.at(-1).at.slice(0,10))+' (UTC). Each dot is an observation, not daily traffic.</p>';
}
export function mountMetricHistory(root,record,asOf=null){
  if(!root)return;
  const points=publicMetricPoints(record,asOf);
  const note='<p class="detail-sub">Public crawler observations only; unverified imports and private data are excluded. History is change-based and bounded. Native creator-only requests, unique users, conversations, depth and likes are not available. Raw rating is not a verified vote percentage.</p>';
  if(!points.length){root.innerHTML='<h2>Public metric history</h2>'+note+'<p>No eligible metric observations for this record or selected historical date.</p>';return;}
  const fields=Object.keys(METRICS).filter(f=>points.some(p=>p.field===f));
  root.innerHTML='<h2>Public metric history</h2>'+note+(asOf?'<p class="detail-sub">Filtered to the selected historical date.</p>':'')+
    '<div class="version-controls"><label>Metric<select data-metric>'+fields.map(f=>'<option value="'+f+'">'+METRICS[f]+'</option>').join("")+'</select></label><label>Source<select data-source></select></label><label>Observation range<select data-range><option value="all">All retained</option><option value="7">Last 7 days of series</option><option value="30">Last 30 days of series</option><option value="90">Last 90 days of series</option></select></label><button type="button" class="secondary-button" data-export>Export selected observations CSV</button></div><div data-output></div>';
  const metric=root.querySelector("[data-metric]"),source=root.querySelector("[data-source]"),range=root.querySelector("[data-range]"),output=root.querySelector("[data-output]");
  let rows=[];
  function setSources(){
    const prev=source.value,allowed=SOURCES.filter(s=>points.some(p=>p.field===metric.value&&p.source===s));
    source.innerHTML=allowed.map(s=>'<option>'+s+'</option>').join("");
    source.value=allowed.includes(prev)?prev:allowed.slice().sort((a,b)=>points.filter(p=>p.field===metric.value&&p.source===b).length-points.filter(p=>p.field===metric.value&&p.source===a).length)[0];
  }
  function render(){
    rows=metricWindow(points,metric.value,source.value,range.value==="all"?null:Number(range.value));
    const s=metricSummary(rows);
    output.innerHTML='<div class="stats-grid">'+stat(fmt(s.latest?.value),"Latest saved value")+stat(s.latest?.at??"—","Observation time (UTC)")+stat(fmt(s.samples),"Saved observations")+stat(s.delta==null?"—":(s.delta>0?"+":"")+fmt(s.delta),"Observed change, same source")+stat(fmt(s.spanDays),"Observed span (days)")+'</div>'+plot(rows)+
      '<p class="detail-sub">Change compares actual endpoints, not an exact interval total. Negative changes are retained, not treated as negative usage. Source selection prevents cross-source deltas.</p><details><summary>Recent observations ('+Math.min(40,rows.length)+' of '+rows.length+')</summary>'+rows.slice(-40).reverse().map(p=>'<div class="history-item">'+esc(p.at)+' · '+esc(fmt(p.value))+'</div>').join("")+'</details>';
  }
  metric.addEventListener("change",()=>{setSources();render();});source.addEventListener("change",render);range.addEventListener("change",render);
  root.querySelector("[data-export]").addEventListener("click",()=>{
    const url=URL.createObjectURL(new Blob([metricCsv(rows)],{type:"text/csv;charset=utf-8"}));
    const a=document.createElement("a");a.href=url;a.download="bot-metric-history.csv";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
  });
  setSources();render();
}
