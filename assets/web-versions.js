const BASE="https://raw.githubusercontent.com/drachescript/spicychat-archive/web-version-history/";
const root=document.querySelector("#web-versions");
const esc=v=>String(v??"—").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const version=v=>typeof v==="string"&&/^[0-9]{1,5}\.[0-9]{1,5}\.[0-9]{1,5}(?:-[a-zA-Z0-9.-]{1,30})?$/.test(v);
const digest=v=>typeof v==="string"&&/^[a-f0-9]{64}$/.test(v);
const table=(heads,rows)=>rows.length?'<div style="overflow:auto"><table class="stats-table"><thead><tr>'+heads.map(h=>'<th>'+esc(h)+'</th>').join("")+'</tr></thead><tbody>'+rows.map(r=>'<tr>'+r.map(x=>'<td>'+x+'</td>').join("")+'</tr>').join("")+'</tbody></table></div>':'<p class="detail-sub">No eligible evidence recorded.</p>';
function render(data){
  if(data.schemaVersion!==1||!data.versions)throw Error("Invalid public catalog");
  const rows=Object.values(data.versions).filter(v=>version(v.version)).sort((a,b)=>String(b.firstObservedAt||b.referenceDate||"").localeCompare(String(a.firstObservedAt||a.referenceDate||"")));
  root.innerHTML='<p>Latest successful version observation: <b>'+esc(data.currentObservedVersion)+'</b> · last check '+esc(data.lastCheckAt)+' · '+esc(data.lastCheckStatus||"not yet checked")+'</p><p class="detail-sub">First/last observed are not release dates. HTTP captures show server-delivered structure, not hydrated UI or confirmed feature behavior. Authenticated HTML and private Inspector recordings are never published here.</p>'+table(["Version","First HTTP observation","Last HTTP observation","Coverage"],rows.map(r=>[esc(r.version),esc(r.firstObservedAt),esc(r.lastObservedAt),esc(r.completeness)]))+'<label>Inspect version <select id="version-choice">'+rows.map(r=>'<option>'+esc(r.version)+'</option>').join("")+'</select></label><div id="version-detail"></div>';
  const choice=root.querySelector("#version-choice"),detail=root.querySelector("#version-detail");
  function show(){
    const r=rows.find(v=>v.version===choice.value);if(!r){detail.textContent="No versions yet.";return;}
    const ref=r.reference;
    const pages=Object.entries(r.pages||{}),assets=Object.entries(r.assets||{});
    const comparison=r.comparison;
    detail.innerHTML='<h2>'+esc(r.version)+'</h2>'+(ref?'<p>Owner-supplied reference dated '+esc(r.referenceDate)+': '+esc(ref.htmlInventory)+' HTML files listed; README reports '+esc(ref.readmeReportedHtml)+'. '+esc(ref.metaTagVerifiedSamples)+' sampled meta tags verified. Private collection not republished.</p>':'')+
    '<h3>Public HTTP capture coverage</h3>'+table(["Page","Status","Observed UTC","Structural snapshot"],pages.map(([k,p])=>[esc(k),esc(p.status),esc(p.observedAt),digest(p.structureSha256)?'<a href="'+BASE+'objects/'+p.structureSha256+'.html.txt" target="_blank" rel="noopener noreferrer">Inert HTML text</a>':'—']))+
    '<h3>JavaScript and CSS references</h3><p>'+assets.filter(([,a])=>a.status==="hashed").length+' / '+assets.length+' content hashes captured. Asset bodies are not stored.</p><details><summary>Asset inventory</summary>'+table(["Asset reference","Status","SHA-256","Bytes"],assets.map(([u,a])=>[esc(u),esc(a.status),esc(a.sha256),esc(a.bytes)]))+'</details>'+
    '<h3>Structural comparison</h3>'+(comparison?'<p>Compared with '+esc(comparison.previousVersion)+' · observed structural changes only. '+(comparison.assetInventoryPartial?'Asset inventory is partial.':'')+'</p>'+table(["Comparable page","Structure changed","Element-count differences"],Object.entries(comparison.pages||{}).map(([k,p])=>[esc(k),esc(p.structureChanged),esc(Object.entries(p.countChanges||{}).map(([n,v])=>n+': '+(v>0?'+':'')+v).join(", ")||"none")]))+'<p>Asset references added: '+esc(comparison.assetRefsAdded?.length)+'; removed: '+esc(comparison.assetRefsRemoved?.length)+'; same-reference hash changes: '+esc(comparison.assetHashesChanged?.length)+'.</p>':'<p>No comparable previous public capture.</p>')+
    '<h3>Release notes and attributed API evidence</h3><p class="detail-sub">Reviewed public announcements and passive Inspector evidence are recorded separately from structural observations. A version change does not prove a native API change.</p>'+table(["Classification","Evidence"],[...(r.releaseNotes||[]),...(r.apiEvidence||[])].map(e=>[esc(e.classification),esc(e.summary||e.routeTemplate||"Evidence recorded")]));
  }
  choice.addEventListener("change",show);show();
}
fetch(BASE+"catalog.json",{cache:"no-cache",credentials:"omit"}).then(r=>{if(!r.ok)throw Error("HTTP "+r.status);return r.json();}).then(render).catch(()=>{root.textContent="Version evidence is not available right now. The watcher status is available in GitHub Actions.";});
