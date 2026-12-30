(() => {
  "use strict";
  const root=document.getElementById("qol-dashboard");
  const fmt=n=>Number.isSafeInteger(n)?n.toLocaleString():"—";
  const title=s=>String(s).replace(/([a-z])([A-Z])/g,"$1 $2").replace(/[-_+]/g," ").replace(/\b\w/g,c=>c.toUpperCase());
  const el=(tag,value,cls)=>{const n=document.createElement(tag);if(value!==undefined)n.textContent=value;if(cls)n.className=cls;return n;};
  const panel=(heading,desc)=>{const p=el("section",undefined,"qol-panel");p.append(el("h2",heading));if(desc)p.append(el("p",desc,"qol-muted"));root.append(p);return p;};
  const table=(parent,headers,rows)=>{const sc=el("div",undefined,"qol-scroll"),t=el("table",undefined,"qol-table"),head=el("thead"),h=el("tr");for(const v of headers){const th=el("th",v);th.scope="col";h.append(th);}head.append(h);t.append(head);const body=el("tbody");for(const row of rows){const tr=el("tr");row.forEach((v,i)=>{const cell=el(i===0?"th":"td",v);if(i===0)cell.scope="row";tr.append(cell)});body.append(tr);}t.append(body);sc.append(t);parent.append(sc);};
  const bar=(parent,value,max)=>{const track=el("div",undefined,"qol-track"),fill=el("span");fill.style.width=(max>0?Math.max(0,Math.min(100,100*value/max)):0)+"%";track.append(fill);parent.append(track);};
  const metric=(parent,label,value,note)=>{const m=el("div",undefined,"qol-metric");m.append(el("div",label,"qol-muted"),el("strong",value),el("div",note||"","qol-muted"));parent.append(m);};
  const date=at=>{const d=new Date(at);return Number.isFinite(d.getTime())?d.toLocaleString():"Unavailable";};
  function render(d){
    root.replaceChildren();
    if(d.schemaVersion!==1||d.contract!=="archive-qol-foryou-stats-v1")throw Error("Unexpected statistics schema");
    if(d.status!=="published"){panel("Awaiting first snapshot","The dashboard is ready. Counts appear after a successful quota-guarded recommendation index publication.");return;}
    const c=d.coverage,eligible=c.eligiblePublicRows,indexed=c.indexedRows;
    const p=panel("Catalog coverage","Last successful recommendation index publication: "+date(d.generatedAt));
    const grid=el("div",undefined,"qol-grid");metric(grid,"Indexed records",fmt(indexed),"Creator-index observations");metric(grid,"Recommendation eligible",fmt(eligible),"Source-attributed public projections");metric(grid,"Content filter evidence",fmt(d.filterEvidenceRows),"New projection coverage");p.append(grid);
    const ratio=indexed?eligible/indexed*100:0;p.append(el("p",ratio.toFixed(2)+"% of indexed records recommendation eligible"));bar(p,eligible,indexed);
    const history=d.history||[];const hp=panel("Coverage history","Daily published snapshots, not live discovery totals.");
    if(history.length<2)hp.append(el("p","A trend will appear after a second daily snapshot.","qol-muted"));
    else {const chart=el("div",undefined,"qol-chart"),max=Math.max(...history.map(r=>r.eligible),1);chart.setAttribute("aria-hidden","true");for(const r of history){const col=el("i");col.style.height=Math.max(2,Math.round(116*r.eligible/max))+"px";col.title=r.at.slice(0,10)+": "+fmt(r.eligible);chart.append(col);}hp.append(chart);table(hp,["Snapshot","Indexed","Eligible"],history.slice(-7).reverse().map(r=>[r.at.slice(0,10),fmt(r.indexed),fmt(r.eligible)]));}
    const cp=panel("Public content coverage","Classified is a subset of observed. Unknown includes older projections; hidden is counted only from explicit visibility evidence.");
    table(cp,["Field","Observed","Classified","Hidden","Unavailable","Unknown"],Object.entries(d.fields).map(([k,v])=>[title(k),fmt(v.observed),fmt(v.classified),fmt(v.hidden),fmt(v.unavailable),fmt(v.unknown)]));
    const dp=panel("Definition and title evidence","Native definition size and token presence are not inferred from text length.");
    table(dp,["Evidence","Records"],[...Object.entries(d.definitionSizes).map(([k,v])=>[title(k),fmt(v)]),["Explicit token count",fmt(d.tokenCountEvidenceRows)],["Token count unknown",fmt(d.tokenCountUnknownRows)],["Title lexical evidence",fmt(d.titleKeywordEvidenceRows)]]);
    const pool=panel("Candidate pools","Eligible evidence counts are distinct from the bounded all-catalog pool size. General native updates are not creator edits.");
    table(pool,["Pool","Eligible records","Bounded pool"],d.pools.map(r=>[title(r.id),fmt(r.eligible),fmt(r.boundedPoolSize)]));
    const insights=panel("Catalog intelligence","Top retained public labels; each count can overlap with other labels. Rare terms are omitted.");
    const ig=el("div",undefined,"qol-grid");
    for(const [k,rows] of Object.entries(d.insights)){const section=el("div",undefined,"qol-metric");section.append(el("h3",k==="keywords"?"Combined keywords":title(k)));const list=el("ul",undefined,"qol-list");if(!rows.length)list.append(el("li","No published evidence"));for(const r of rows){const li=el("li");li.append(el("span",title(r.label)),el("b",fmt(r.count)));list.append(li);}section.append(list);ig.append(section);}insights.append(ig);
    const ip=panel("Published index","Capability information comes from the same successful index publication.");
    table(ip,["Metric","Value"],[["Content matching version",fmt(d.index.contentMatchingVersion)],["Candidate kinds",fmt(d.index.kinds.length)],["Retained topic terms",fmt(d.index.topic.selectedTerms)],["Suppressed common terms",fmt(d.index.commonTermsSuppressed)],...(d.index.poolSampling?[["Adaptive pool reduction",d.index.poolSampling.trimmed?"Yes":"No"],["Published index bytes",fmt(d.index.poolSampling.totalBytes)],["Largest shard bytes",fmt(d.index.poolSampling.largestShardBytes)]]:[])]);
    const lp=panel("Interpretation");const ul=el("ul");for(const l of d.limitations)ul.append(el("li",l));lp.append(ul);
  }
  fetch("../data/qol-foryou-stats.json",{cache:"no-cache"}).then(r=>{if(!r.ok)throw Error("Not available");return r.json();}).then(render).catch(()=>{root.replaceChildren();panel("Statistics temporarily unavailable","The last published JSON could not be read. Try again later.");});
})();
