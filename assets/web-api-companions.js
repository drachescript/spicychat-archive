// Public, reviewed aggregate evidence only. No network or browser-runtime inference.
export const CONTRACT="spicychat-api-version-research-companion-v1";
const esc=v=>String(v??"—").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const obj=v=>v!==null&&typeof v==="object"&&!Array.isArray(v);
const count=v=>Number.isSafeInteger(v)&&v>=0;
const fmt=v=>count(v)?v.toLocaleString("en-US"):"—";
const vers=v=>typeof v==="string"&&/^[0-9]{1,5}\.[0-9]{1,5}\.[0-9]{1,5}(?:-[a-zA-Z0-9.-]{1,30})?$/.test(v);
const version=v=>vers(v)?v:"Unknown";
const date=v=>typeof v==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(v)?v:"Unknown date";
const stamp=v=>typeof v==="string"&&/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?Z$/.test(v)&&Number.isFinite(Date.parse(v))?v:"Unknown";
const ms=v=>typeof v==="number"&&Number.isFinite(v)&&v>=0&&v<=86400000?v.toLocaleString("en-US",{maximumFractionDigits:3}):"—";
const share=(n,d)=>count(n)&&count(d)&&d>0&&n<=d?(100*n/d).toFixed(2)+"%":"—";
const entries=v=>obj(v)?Object.entries(v):[];
const array=v=>Array.isArray(v)?v:[];
const table=(heads,rows)=>rows.length?'<div style="overflow:auto"><table class="stats-table"><thead><tr>'+heads.map(h=>'<th scope="col">'+esc(h)+'</th>').join("")+'</tr></thead><tbody>'+rows.map(r=>'<tr>'+r.map(x=>'<td>'+esc(x)+'</td>').join("")+'</tr>').join("")+'</tbody></table></div>':'<p class="detail-sub">No eligible evidence recorded.</p>';
const QUALITY=["valid","missing","malformed","conflicting","unavailable"];
const validMarkers=r=>obj(r)&&r.contract===CONTRACT&&r.schemaVersion===1&&r.contractStatus==="finalized"&&r.producer==="inspector"&&r.classification==="observed-passive-aggregate"&&r.scope==="native-generation-responses"&&r.method==="POST"&&r.routeTemplate==="/chat";
const usable=r=>validMarkers(r)&&obj(r.coverage)&&count(r.coverage.eligibleResponses)&&obj(r.overall)&&obj(r.headerQuality)&&obj(r.pairCoverage)&&Array.isArray(r.apiVersions)&&r.apiVersions.length<=128&&Array.isArray(r.versionPairs)&&r.versionPairs.length<=1024;
export function companionReports(catalog){
  // Optional collection; malformed entries do not suppress existing frontend/v1 evidence.
  const rows=array(catalog?.apiVersionResearchCompanions);
  return rows.slice(0,1000).filter(usable).sort((a,b)=>String(b.reportDate??"").localeCompare(String(a.reportDate??""))||String(b.observedTo??"").localeCompare(String(a.observedTo??"")));
}
function timingRows(label,c){
  const row=(name,n,t)=>[name,fmt(n),fmt(t?.sampleCount),fmt(t?.unavailableCount),fmt(t?.conflictingCount),...["minimum","median","p90","p95","p99","maximum"].map(k=>ms(t?.[k]))];
  return [row(label+" · pooled",c.responseCount,c.responseDurationMs),
    ...["fetch","xhr"].filter(tr=>obj(c.durationByTransport?.[tr])).map(tr=>row(label+" · "+tr,c.durationByTransport[tr].responseCount,c.durationByTransport[tr]))];
}
function statusRows(label,c){
  return entries(c.httpStatusCounts).filter(([status,n])=>/^[1-5][0-9]{2}$/.test(status)&&count(n)&&n>0).sort(([a],[b])=>a.localeCompare(b)).map(([status,n])=>[label,status,fmt(n),share(n,c.responseCount)]);
}
export function renderCompanionReport(r){
  if(!usable(r))return '<p class="detail-sub">No eligible finalized companion report.</p>';
  const c=r.coverage,q=r.headerQuality,p=r.pairCoverage,n=c.eligibleResponses;
  const versions=r.apiVersions.filter(v=>obj(v)&&vers(v.apiVersion)&&count(v.responseCount)&&v.responseCount>0).slice().sort((a,b)=>a.apiVersion.localeCompare(b.apiVersion,undefined,{numeric:true}));
  const pairs=r.versionPairs.filter(v=>obj(v)&&vers(v.requestAppVersion)&&vers(v.responseApiVersion)&&count(v.responseCount)&&v.responseCount>0).slice().sort((a,b)=>b.responseCount-a.responseCount||a.requestAppVersion.localeCompare(b.requestAppVersion,undefined,{numeric:true})||a.responseApiVersion.localeCompare(b.responseApiVersion,undefined,{numeric:true}));
  const api=q.responseApiVersion?.valid,app=q.requestAppVersion?.valid;
  const timingHeads=["Cohort / transport","Responses","Timed samples","Unavailable","Conflicting","Min (ms)","Median (ms)","p90 (ms)","p95 (ms)","p99 (ms)","Max (ms)"];
  const coverageRows=[
    ["Scanned network rows",c.scannedNetworkRows],["Native route response rows",c.routeResponseRows],
    ["Excluded: no HTTP status",c.excludedNoHttpStatus],["Excluded: unidentified",c.excludedUnidentified],
    ["Excluded: no observation time",c.excludedNoObservationTime],["Duplicate representations",c.duplicateRepresentations],
    ["Ambiguous identity groups",c.ambiguousIdentityGroups],["Excluded ambiguous rows (audit count; overlaps duplicates)",c.excludedAmbiguousRows],
    ["Eligible distinct responses",n],["Ambiguous request starts",c.ambiguousRequestStartResponses],
    ["Known recording producer",c.knownProducerResponses],["Unknown recording producer",c.unknownProducerResponses]];
  return '<h3>Report date: '+esc(date(r.reportDate))+'</h3><p>Retained response interval (UTC): '+esc(stamp(r.observedFrom))+' — '+esc(stamp(r.observedTo))+'</p>'+
    '<p>Recording producer: <b>'+esc(version(r.producerVersion))+'</b> · Exporter: '+esc(version(r.exporterVersion))+' · '+esc(fmt(n))+' eligible distinct HTTP responses (including failures).</p>'+
    '<h4>Header quality</h4>'+table(["Classification","Request app version","Share of eligible","Response API version","Share of eligible"],QUALITY.map(k=>[k,fmt(q.requestAppVersion?.[k]),share(q.requestAppVersion?.[k],n),fmt(q.responseApiVersion?.[k]),share(q.responseApiVersion?.[k],n)]))+
    '<p class="detail-sub">Missing means absent from retained available maps; unavailable means no usable retained map. Request and response versions are separate observations, not frontend DOM versions.</p>'+
    '<h4>Request / API pairing</h4>'+table(["Measurement","Responses","Denominator","Share"],[
      ["Valid request application version",fmt(app),"Eligible responses",share(app,n)],
      ["Valid response API version",fmt(api),"Eligible responses",share(api,n)],
      ["Paired",fmt(p.pairedResponses),"Eligible responses",share(p.pairedResponses,n)],
      ["Unpaired",fmt(p.unpairedResponses),"Eligible responses",share(p.unpairedResponses,n)],
      ["Equal exact version strings",fmt(p.equalVersionResponses),"Paired responses",share(p.equalVersionResponses,p.pairedResponses)],
      ["Different exact version strings",fmt(p.differentVersionResponses),"Paired responses",share(p.differentVersionResponses,p.pairedResponses)]])+
    table(["Request x-app-version","Response x-api-version","Responses","Share of paired"],pairs.map(v=>[v.requestAppVersion,v.responseApiVersion,fmt(v.responseCount),share(v.responseCount,p.pairedResponses)]))+
    '<h4>API version observations</h4>'+table(["API version","Responses","Share of valid API headers","First retained UTC","Last retained UTC"],versions.map(v=>[v.apiVersion,fmt(v.responseCount),share(v.responseCount,api),stamp(v.firstObservedAt),stamp(v.lastObservedAt)]))+
    '<h4>Response duration distributions</h4><p class="detail-sub">Durations in milliseconds; statistics rounded to 0.001 ms. Fetch measures start to response headers; XHR measures start to loadend. Pooled durations are descriptive only; compare like transports. These are HTTP response observations, not generation success or deployment evidence.</p>'+
    table(timingHeads,[...timingRows("All eligible",r.overall),...versions.flatMap(v=>timingRows("API "+v.apiVersion,v))])+
    '<details><summary>HTTP status distributions</summary>'+table(["Cohort","HTTP status","Responses","Share of cohort"],[...statusRows("All eligible",r.overall),...versions.flatMap(v=>statusRows("API "+v.apiVersion,v))])+'</details>'+
    '<details><summary>Evidence coverage and producer provenance</summary>'+table(["Measurement","Count"],coverageRows.map(([k,v])=>[k,fmt(v)]))+
    table(["Verified source producer version","Responses"],entries(c.producerVersionCounts).filter(([v,n])=>vers(v)&&count(n)&&n>0).map(([v,n])=>[v,fmt(n)]))+
    '<p class="detail-sub">Unknown producer is not replaced with the installed or exporter version. Observation intervals are not continuous coverage or deployment dates.</p></details>';
}
export function mountCompanionResearch(root,catalog){
  const section=root.ownerDocument.createElement("section");section.className="section";
  const reports=companionReports(catalog);
  section.innerHTML='<h2>API version research companions</h2><p class="detail-sub">Reviewed passive Inspector aggregate reports. Each is an independent sample; reports may overlap and must not be summed or their percentiles averaged. Archive evidence does not establish an actual browser version, profile identity, release time or deployment causation.</p>'+
    (reports.length?'<label for="api-companion-choice">Select report ('+esc(fmt(reports.length))+' available)</label> <select id="api-companion-choice">'+reports.map((r,i)=>'<option value="'+i+'">'+esc(date(r.reportDate)+' · '+stamp(r.observedTo)+' · '+fmt(r.coverage.eligibleResponses)+' responses')+'</option>').join("")+'</select><div id="api-companion-detail"></div>':'<p>No reviewed finalized companion reports published yet.</p>');
  root.append(section);
  if(reports.length){
    const choice=section.querySelector("#api-companion-choice"),detail=section.querySelector("#api-companion-detail");
    const show=()=>{detail.innerHTML=renderCompanionReport(reports[Number(choice.value)]);};
    choice.addEventListener("change",show);show();
  }
  return section;
}
