import {restrictLegacySubmission} from './submission-privacy.js';

import {exactBotId,bindExactBotLookup} from './bot-id-search.js';
import {portfolioMarkup} from './bot-metric-history.js';
import {portfolioConcentrationMarkup} from './performance-insights.js';
const app=document.querySelector('#app');
const page=document.body.dataset.page||'';
const PAGE_SIZE=100;
const esc=(v='')=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const fmt=v=>v==null||v===''?'—':Number.isFinite(Number(v))?Number(v).toLocaleString():String(v);
const date=v=>{if(!v)return'Unknown';const d=new Date(v);return Number.isNaN(d.getTime())?String(v):d.toLocaleString(undefined,{year:'numeric',month:'short',day:'numeric',hour:'numeric',minute:'2-digit'});};
const shortDate=v=>{if(!v)return'Unknown';const d=new Date(v);return Number.isNaN(d.getTime())?String(v):d.toLocaleDateString(undefined,{month:'short',day:'numeric',year:'numeric'});};
const qs=k=>new URLSearchParams(location.search).get(k);
const asset=path=>new URL('../'+path,import.meta.url);
const detailHref=id=>new URL('../bot/?id='+encodeURIComponent(id),import.meta.url).href;
const creatorHref=name=>new URL('../creator/?name='+encodeURIComponent(name),import.meta.url).href;
async function fetchJson(url){const r=await fetch(url,{cache:'no-store'});if(!r.ok)throw new Error(r.status+' '+r.statusText);return r.json();}
async function loadRuntime(){return fetchJson(asset('data/runtime.json'));}
function base(runtime){return String(runtime.publicDataBaseUrl||'').replace(/\/$/,'');}
async function loadIndex(runtime,name){return fetchJson(base(runtime)+'/indexes/'+name);}
async function loadPreservedChanges(runtime,{since=0,all=false}={}){
  const hot=await loadIndex(runtime,'changes.json');
  let rows=Array.isArray(hot.changes)?hot.changes:[];
  let manifest;
  try{manifest=await loadIndex(runtime,'changes-history.json');}catch{return rows;}
  const months=Object.keys(manifest.months||{}).sort().reverse();
  const needed=months.filter(month=>{
    if(all)return true;
    if(!since)return false;
    const end=new Date(month+'-01T00:00:00Z');end.setUTCMonth(end.getUTCMonth()+1);
    return end.getTime()>=since;
  });
  if(!needed.length)return rows;
  const shards=await Promise.all(needed.map(month=>loadIndex(runtime,'changes-history/'+month+'.json').catch(()=>({changes:[]}))));
  const seen=new Set(),merged=[];
  for(const row of [...rows,...shards.flatMap(x=>Array.isArray(x.changes)?x.changes:[])]){
    const sig=[row.id,row.at,row.path,row.kind,row.source].join('|');
    if(seen.has(sig))continue;seen.add(sig);merged.push(row);
  }
  merged.sort((a,b)=>new Date(b.at||0)-new Date(a.at||0));
  return merged;
}
function resolveAvatar(v){if(!v)return'';const t=String(v).trim();if(/^https?:\/\//i.test(t))return t;if(t.startsWith('//'))return'https:'+t;const c=t.replace(/^\/+/,'');if(c.startsWith('avatars/'))return'https://cdn.nd-api.com/'+c+(c.includes('?')?'':'?class=avatar256x256');return c;}
function badge(status){const s=String(status||'unknown').toLowerCase(),label=s==='public'?'Active':s==='deleted'?'Archived':s;return'<span class="badge '+esc(s)+'">'+esc(label)+'</span>';}
function card(bot,blur=true){
  const tags=(bot.tags||[]).slice(0,5).map(t=>'<span class="tag">'+esc(t)+'</span>').join('');
  const first=bot.firstSeenAt?'<span>Seen '+shortDate(bot.firstSeenAt)+'</span>':'';
  const restored=bot.restoredAt?'<span>Restored '+shortDate(bot.restoredAt)+'</span>':'';
  const activity=bot.activityLabel?'<div class="activity-card-note"><b>'+esc(bot.activityLabel)+'</b>'+(bot.activityNote?'<span>'+esc(bot.activityNote)+'</span>':'')+'</div>':'';
  const avatar=resolveAvatar(bot.avatar||bot.avatarFallback);
  const art=avatar?'<img src="'+esc(avatar)+'" alt="'+esc(bot.name||'')+'" loading="lazy" class="'+(blur&&(bot.isNsfw||bot.avatarIsNsfw||bot.legacyBlur)?'nsfw-blur':'')+'">':'<div class="art-placeholder">No image</div>';
  return '<article class="card"><a class="cardlink" href="'+esc(detailHref(bot.id))+'"><div class="art">'+art+badge(bot.status)+'</div><div class="body"><h3>'+esc(bot.name||'Unknown bot')+'</h3><div class="creator creator-link" data-creator="'+esc(bot.creator||'')+'">'+(bot.creator?'@'+esc(bot.creator):'Unknown creator')+'</div><div class="title">'+esc(bot.title||'')+'</div><div class="taglist">'+tags+'</div><div class="meta"><span>'+fmt(bot.messages)+' msgs</span><span>'+(bot.rating==null?'—':'★ '+esc(bot.rating))+'</span>'+first+restored+'</div>'+activity+'</div></a></article>';
}
document.addEventListener('click',e=>{const t=e.target.closest&&e.target.closest('[data-creator]');const c=t&&t.getAttribute('data-creator');if(!c)return;e.preventDefault();e.stopPropagation();location.href=creatorHref(c);});
function pagerPages(current,total){if(total<=1)return[];const end=current<=1?Math.min(total,10):Math.min(total,current+6),start=current<=1?1:Math.max(1,current-5);return Array.from({length:Math.max(0,end-start+1)},(_,i)=>start+i);}
function pagerMarkup(current,total){if(total<=1)return'';const p=pagerPages(current,total).map(n=>'<button type="button" class="pager-page'+(n===current?' active':'')+'" data-page="'+n+'"'+(n===current?' aria-current="page"':'')+'>'+n+'</button>').join('');return'<nav class="pager"><button class="pager-page pager-prev" data-page="'+Math.max(1,current-1)+'"'+(current<=1?' disabled':'')+'>‹ Prev</button>'+p+'<button class="pager-page pager-next" data-page="'+Math.min(total,current+1)+'"'+(current>=total?' disabled':'')+'>Next ›</button></nav>';}
function bindPager(render){document.addEventListener('click',e=>{const b=e.target.closest&&e.target.closest('[data-page]');if(!b||b.disabled)return;render(Math.max(1,Number(b.dataset.page)||1));});}
function setParams(values){const u=new URL(location.href);for(const [k,v]of Object.entries(values)){if(v==null||v===''||v==='any'||v==='all'||v===1)u.searchParams.delete(k);else u.searchParams.set(k,String(v));}history.replaceState(null,'',u);}
function cutoff(v){const d=v==='1d'?1:v==='7d'?7:v==='30d'?30:v==='90d'?90:v==='1y'?365:0;return d?Date.now()-d*86400000:0;}
function creatorBucket(value){const bytes=new TextEncoder().encode(String(value||'').trim().toLowerCase());let h=2166136261>>>0;for(const b of bytes){h^=b;h=Math.imul(h,16777619)>>>0;}return(h&255).toString(16).padStart(2,'0');}
function savedMaskHas(mask,field){if(!field||field==='any')return true;if(field==='everything')return(Number(mask||0)&7)===7;const bit=field==='personality'?1:field==='scenario'?2:field==='dialogue'?4:0;return bit?!!(Number(mask||0)&bit):true;}
function metaBot(id,m,creator){return{id,name:m.name||m.title||'Unknown bot',title:m.title||'',creator,tags:Array.isArray(m.tags)?m.tags:[],status:m.status||'unknown',firstSeenAt:m.firstSeenAt,lastSeenAt:m.lastSeenAt,isNsfw:m.classificationVersion===1?m.isNsfw:null,avatarIsNsfw:m.classificationVersion===1?m.avatarIsNsfw:null,publicNsfwTag:m.classificationVersion===1?m.publicNsfwTag:null,legacyBlur:m.classificationVersion!==1&&m.isNsfw===true,avatar:m.avatar,avatarFallback:m.avatarFallback,messages:m.messages,rating:m.rating,savedMask:Number(m.savedMask||0),restoreCount:Number(m.restoreCount||0),lastChangeAt:m.lastChangeAt};}
function changeLabel(path){const l=String(path||'').split('.').pop();if(['title','description'].includes(l))return'Title';if(['persona','personality','definition','character_definition','characterDefinition'].includes(l))return'Personality';if(['greeting','greetings'].includes(l))return'Greeting';if(l==='scenario')return'Scenario';if(['dialogue','example_dialogue','example_dialogues'].includes(l))return'Example Dialogue';if(l==='tags')return'Tags';if(['avatar','avatar_url','image'].includes(l))return'Image';if(l==='token_count')return'Token Count';return(l||'Other').replaceAll('_',' ');}
function changeCategory(path){const l=changeLabel(path);return['Title','Greeting','Personality','Scenario','Example Dialogue','Tags','Image','Token Count'].includes(l)?l:'Other';}
function changeFieldName(path){const label=changeLabel(path);return label==='Other'?'Other':label;}
function parseTagValue(value){try{const parsed=JSON.parse(String(value||''));return Array.isArray(parsed)?parsed.map(String):null;}catch{return null;}}
function isImageValue(value){return /^https?:\/\//i.test(String(value||''))&&/\.(?:png|jpe?g|gif|webp)(?:\?|$)/i.test(String(value||''));}
function renderChangeValue(value,category,side){
  const raw=value==null||value===''?'—':String(value);
  if(category==='Image'&&isImageValue(raw))return '<div class="change-image-value"><img src="'+esc(raw)+'" alt="'+esc(side)+' image" loading="lazy"><span>'+esc(raw.replace(/\?.*$/,''))+'</span></div>';
  if(category==='Tags'){
    const tags=parseTagValue(raw);
    if(tags)return '<div class="change-tags">'+(tags.length?tags.map(tag=>'<span class="change-tag">'+esc(tag)+'</span>').join(''):'<span class="change-empty">None</span>')+'</div>';
  }
  return '<div class="change-text">'+esc(raw)+'</div>';
}
function renderChangeCard(x){
  const category=changeCategory(x.path),field=changeFieldName(x.path);
  return '<article class="change-row change-row-polished">'+
    '<div class="change-card-head"><div class="change-card-title"><a href="'+esc(detailHref(x.id))+'"><b>'+esc(x.name||x.id)+'</b></a>'+(x.creator?'<a class="creator-link" href="'+esc(creatorHref(x.creator))+'">@'+esc(x.creator)+'</a>':'')+'</div>'+
    '<div class="change-card-meta"><span class="change-field-badge" data-field="'+esc(category.toLowerCase().replaceAll(' ','-'))+'">'+esc(field)+'</span><time>'+date(x.at)+'</time></div></div>'+
    '<div class="change-values change-values-polished"><div class="change-value-box"><span class="change-value-label">Before</span>'+renderChangeValue(x.from,category,'Previous')+'</div><div class="change-arrow" aria-hidden="true">→</div><div class="change-value-box"><span class="change-value-label">After</span>'+renderChangeValue(x.to,category,'New')+'</div></div>'+
  '</article>';
}

async function creatorPage(){
  const name=(qs('name')||'').trim();if(!name){app.innerHTML='<div class="error">No creator username supplied.</div>';return;}
  const runtime=await loadRuntime(),bucket=creatorBucket(name);let payload;
  try{payload=await fetchJson(base(runtime)+'/indexes/creators/'+bucket+'.json');}catch{app.innerHTML='<div class="error">Creator archive index is not available yet.</div>';return;}
  if(Number(payload.schemaVersion||0)<2){app.innerHTML='<div class="error">Creator archive index is rebuilding with the new history data. Try again after the current deployment finishes.</div>';return;}
  const key=name.toLowerCase(),entry=payload.creators&&payload.creators[key];if(!entry){app.innerHTML='<section class="hero"><h1>@'+esc(name)+'</h1><p>No detailed archived bots are indexed for this creator yet.</p></section>';return;}
  const creator=entry.display||name,all=Object.entries(entry.bots||{}).map(([id,m])=>metaBot(id,m||{},creator));
  const counts={all:all.length,public:all.filter(x=>x.status==='public').length,deleted:all.filter(x=>x.status==='deleted').length,restored:all.filter(x=>x.restoreCount>0).length};
  const byMonth={};for(const bot of all){if(!bot.firstSeenAt)continue;const m=String(bot.firstSeenAt).slice(0,7);if(/^\d{4}-\d{2}$/.test(m))byMonth[m]=(byMonth[m]||0)+1;}
  const monthRows=Object.entries(byMonth).sort((a,b)=>b[0].localeCompare(a[0])).slice(0,18);
  const first=all.map(x=>new Date(x.firstSeenAt||0).getTime()).filter(x=>Number.isFinite(x)&&x>0),last=all.map(x=>new Date(x.lastSeenAt||0).getTime()).filter(x=>Number.isFinite(x)&&x>0);
  let changes=[];try{const p=await loadIndex(runtime,'changes.json');changes=(p.changes||[]).filter(x=>String(x.creator||'').toLowerCase()===key).slice(0,50);}catch{}
  const nameChanges=changes.filter(x=>x.creatorId&&['creator','creator_username'].includes(String(x.path||'').split('.').pop()));
  document.title='@'+creator+' · SpicyChat Archive';
  app.innerHTML='<section class="hero creator-hero"><h1>@'+esc(creator)+'</h1><p>Everything this archive has captured for this creator, including bots that later disappeared.</p></section>'+
  '<section class="stats-grid creator-stats"><div class="stat"><b>'+fmt(counts.all)+'</b><span>Archived bots</span></div><div class="stat"><b>'+fmt(counts.public)+'</b><span>Public now</span></div><div class="stat"><b>'+fmt(counts.deleted)+'</b><span>Confirmed deleted</span></div><div class="stat"><b>'+fmt(counts.restored)+'</b><span>Restored at least once</span></div><div class="stat"><b>'+(first.length?shortDate(Math.min(...first)):'—')+'</b><span>First captured</span></div><div class="stat"><b>'+(last.length?shortDate(Math.max(...last)):'—')+'</b><span>Latest observation</span></div></section>'+
  '<section class="creator-browser"><div class="creator-tabs"><button data-view="all">All archived <b>'+fmt(counts.all)+'</b></button><button data-view="public">Public now <b>'+fmt(counts.public)+'</b></button><button data-view="deleted">Deleted only <b>'+fmt(counts.deleted)+'</b></button></div>'+
  '<div class="creator-toolbar"><input id="creator-search" placeholder="Search this creator\'s bots"><select id="creator-sort"><option value="last-seen">Recently seen</option><option value="first-seen">Recently captured</option><option value="changed">Recently changed</option><option value="popular">Most messages</option><option value="top-rated">Top rated</option><option value="name">Name</option></select><select id="creator-field"><option value="any">Any saved fields (default)</option><option value="everything">Everything (all three)</option><option value="personality">Personality saved</option><option value="scenario">Scenario saved</option><option value="dialogue">Example Dialogue saved</option></select><select id="creator-rating"><option value="any">SFW + NSFW</option><option value="sfw">SFW only</option><option value="nsfw">NSFW only</option></select><select id="creator-tag"><option value="any">Any tag</option></select><select id="creator-first"><option value="any">First captured: any time</option><option value="7d">Last 7 days</option><option value="30d">Last 30 days</option><option value="90d">Last 90 days</option><option value="1y">Last year</option></select><select id="creator-last"><option value="any">Last seen: any time</option><option value="7d">Last 7 days</option><option value="30d">Last 30 days</option><option value="90d">Last 90 days</option><option value="1y">Last year</option></select></div>'+
  '<section class="section" id="creator-metric-coverage"></section>'+
  '<div class="results-head"><h2 id="creator-results-title">Archived bots</h2><span id="creator-count"></span></div><div id="creator-pager-top" class="pager-wrap pager-top"></div><section class="grid" id="creator-grid"></section><div id="creator-pager-bottom" class="pager-wrap"></div></section>'+
  '<section class="table-card creator-history"><h2>Creator archive history</h2><p class="filter-note">Bots first captured by month. This reflects archive observation time, not necessarily the original SpicyChat creation date.</p><div class="history-months">'+(monthRows.length?monthRows.map(([m,n])=>'<span class="pill">'+esc(m)+' · '+fmt(n)+'</span>').join(''):'<span class="filter-note">No dated captures yet.</span>')+'</div></section>'+
  '<section class="table-card creator-history"><h2>Creator name history</h2><p class="filter-note">Only username changes tied to a stable creator ID are shown. The archive does not guess that separate creator IDs are the same person.</p><div>'+(nameChanges.length?nameChanges.map(x=>'<div class="recent-run"><span>'+date(x.at)+'</span><b>'+esc(x.from||'—')+' → '+esc(x.to||'—')+'</b></div>').join(''):'<p class="filter-note">No creator username changes are present in the recent change index.</p>')+'</div></section>'+
  '<section class="table-card creator-history"><h2>Recent creator-content changes</h2><p class="filter-note">Metric-only traffic changes are excluded.</p><div id="creator-changes"></div></section>';
  const tags=[...new Set(all.flatMap(x=>x.tags||[]).map(String))].sort((a,b)=>a.localeCompare(b)),tagSel=document.querySelector('#creator-tag');for(const tag of tags){const o=document.createElement('option');o.value=tag;o.textContent=tag;tagSel.append(o);}
  const state={view:qs('view')||'all',q:qs('q')||'',sort:qs('sort')||'last-seen',field:qs('field')||'any',rating:qs('rating')||'any',tag:qs('tag')||'any',first:qs('first')||'any',last:qs('last')||'any',page:Math.max(1,Number(qs('p'))||1)};
  for(const [id,val]of [['creator-search',state.q],['creator-sort',state.sort],['creator-field',state.field],['creator-rating',state.rating],['creator-tag',state.tag],['creator-first',state.first],['creator-last',state.last]])document.querySelector('#'+id).value=val;
  document.querySelector('#creator-changes').innerHTML=changes.length?changes.map(x=>'<article class="change-row"><div><a href="'+esc(detailHref(x.id))+'"><b>'+esc(x.name||x.id)+'</b></a><span class="history-kind">'+esc(changeLabel(x.path))+' · '+date(x.at)+'</span></div><div class="change-values"><span>'+esc(x.from||'—')+'</span><b>→</b><span>'+esc(x.to||'—')+'</span></div></article>').join(''):'<p class="filter-note">No creator-content changes are in the recent-change window yet.</p>';
  function render(next){if(next)state.page=next;state.q=document.querySelector('#creator-search').value.trim();state.sort=document.querySelector('#creator-sort').value;state.field=document.querySelector('#creator-field').value;state.rating=document.querySelector('#creator-rating').value;state.tag=tagSel.value;state.first=document.querySelector('#creator-first').value;state.last=document.querySelector('#creator-last').value;const fc=cutoff(state.first),lc=cutoff(state.last),q=state.q.toLowerCase();let rows=all.filter(b=>{if(state.view==='public'&&b.status!=='public')return false;if(state.view==='deleted'&&b.status!=='deleted')return false;if(q&&![b.id,b.name,b.title,...b.tags].join(' ').toLowerCase().includes(q))return false;if(!savedMaskHas(b.savedMask,state.field))return false;if(state.rating==='sfw'&&b.isNsfw!==false)return false;if(state.rating==='nsfw'&&!b.isNsfw)return false;if(state.tag!=='any'&&!(b.tags||[]).some(t=>String(t).toLowerCase()===state.tag.toLowerCase()))return false;if(fc&&new Date(b.firstSeenAt||0).getTime()<fc)return false;if(lc&&new Date(b.lastSeenAt||0).getTime()<lc)return false;return true;});document.querySelector('#creator-metric-coverage').innerHTML=portfolioMarkup(rows)+portfolioConcentrationMarkup(rows);rows.sort((a,b)=>state.sort==='first-seen'?new Date(b.firstSeenAt||0)-new Date(a.firstSeenAt||0):state.sort==='changed'?new Date(b.lastChangeAt||0)-new Date(a.lastChangeAt||0):state.sort==='popular'?Number(b.messages||0)-Number(a.messages||0):state.sort==='top-rated'?Number(b.rating||0)-Number(a.rating||0):state.sort==='name'?String(a.name||'').localeCompare(String(b.name||'')):new Date(b.lastSeenAt||0)-new Date(a.lastSeenAt||0));const pages=Math.max(1,Math.ceil(rows.length/PAGE_SIZE));if(state.page>pages)state.page=pages;const start=(state.page-1)*PAGE_SIZE,visible=rows.slice(start,start+PAGE_SIZE);document.querySelectorAll('[data-view]').forEach(x=>x.classList.toggle('active',x.dataset.view===state.view));document.querySelector('#creator-results-title').textContent=state.view==='deleted'?'Deleted bots':state.view==='public'?'Public bots':'All archived bots';document.querySelector('#creator-count').textContent=rows.length?(start+1)+'–'+Math.min(rows.length,start+PAGE_SIZE)+' of '+rows.length.toLocaleString():'0 matches';document.querySelector('#creator-grid').innerHTML=visible.length?visible.map(x=>card(x,localStorage.getItem('sca-blur-nsfw')!=='0')).join(''):'<div class="empty">No bots match these filters.</div>';const pager=pagerMarkup(state.page,pages);document.querySelector('#creator-pager-top').innerHTML=pager;document.querySelector('#creator-pager-bottom').innerHTML=pager;setParams({name:creator,view:state.view,q:state.q,sort:state.sort,field:state.field,rating:state.rating,tag:state.tag,first:state.first,last:state.last,p:state.page});}
  document.querySelectorAll('[data-view]').forEach(b=>b.addEventListener('click',()=>{state.view=b.dataset.view;state.page=1;render();}));for(const id of['creator-search','creator-sort','creator-field','creator-rating','creator-tag','creator-first','creator-last'])document.querySelector('#'+id).addEventListener(id==='creator-search'?'input':'change',()=>{state.page=1;render();});bindPager(p=>render(p));render();
}

async function changesPage(){
  const runtime=await loadRuntime();
  const sinceParam=qs('since')||'';
  const state={q:qs('q')||'',creator:qs('creator')||'',field:qs('field')||'any',days:qs('days')||'30',since:sinceParam,page:Math.max(1,Number(qs('p'))||1)};
  const initialCut=state.since?new Date(state.since).getTime():state.days==='all'?0:Date.now()-Number(state.days)*86400000;
  let changes=await loadPreservedChanges(runtime,{since:Number.isFinite(initialCut)?initialCut:0,all:state.days==='all'});
  app.innerHTML='<section class="hero"><h1>Recently changed</h1><p>Meaningful archived bot edits. Message counts, ratings and ranking churn are left out; token count changes are kept because they can indicate definition edits even when the definition text is hidden. Older changes are preserved in monthly archive shards instead of being discarded when the fast 10,000-row index fills up.</p><div class="detail-actions"><a class="secondary-button" href="../activity/">Archive activity</a><a class="secondary-button" href="../explorer/">Archive Explorer</a></div></section><div class="changes-toolbar"><input id="changes-search" placeholder="Bot, creator, ID or text"><input id="changes-creator" placeholder="Creator username"><select id="changes-field"><option value="any">All fields</option><option>Title</option><option>Greeting</option><option>Personality</option><option>Scenario</option><option>Example Dialogue</option><option>Tags</option><option>Image</option><option>Token Count</option><option>Other</option></select><select id="changes-days"><option value="1">Last 24 hours</option><option value="7">Last 7 days</option><option value="30">Last 30 days</option><option value="all">All preserved changes</option></select><input id="changes-since" type="date" aria-label="Changes since date"></div><div class="results-head"><h2>Creator-content changes</h2><span id="changes-count"></span></div><div id="changes-pager-top" class="pager-wrap pager-top"></div><section id="changes-list" class="changes-list"></section><div id="changes-pager-bottom" class="pager-wrap"></div>';
  for(const [id,val]of[['changes-search',state.q],['changes-creator',state.creator],['changes-field',state.field],['changes-days',state.days],['changes-since',state.since]])document.querySelector('#'+id).value=val;
  async function ensureHistory(){state.since=document.querySelector('#changes-since').value;state.days=document.querySelector('#changes-days').value;const cut=state.since?new Date(state.since+'T00:00:00Z').getTime():state.days==='all'?0:Date.now()-Number(state.days)*86400000;changes=await loadPreservedChanges(runtime,{since:Number.isFinite(cut)?cut:0,all:state.days==='all'});}
  function render(next){if(next)state.page=next;state.q=document.querySelector('#changes-search').value.trim();state.creator=document.querySelector('#changes-creator').value.trim();state.field=document.querySelector('#changes-field').value;state.days=document.querySelector('#changes-days').value;state.since=document.querySelector('#changes-since').value;const q=state.q.toLowerCase(),creator=state.creator.toLowerCase(),cut=state.since?new Date(state.since+'T00:00:00Z').getTime():state.days==='all'?0:Date.now()-Number(state.days)*86400000;const rows=changes.filter(x=>(!creator||String(x.creator||'').toLowerCase()===creator)&&(state.field==='any'||changeCategory(x.path)===state.field)&&(!cut||new Date(x.at||0).getTime()>=cut)&&(!q||[x.id,x.name,x.creator,x.path,x.from,x.to].join(' ').toLowerCase().includes(q)));const pages=Math.max(1,Math.ceil(rows.length/PAGE_SIZE));if(state.page>pages)state.page=pages;const start=(state.page-1)*PAGE_SIZE,visible=rows.slice(start,start+PAGE_SIZE);document.querySelector('#changes-count').textContent=rows.length?(start+1)+'–'+Math.min(rows.length,start+PAGE_SIZE)+' of '+rows.length.toLocaleString():'0 matches';document.querySelector('#changes-list').innerHTML=visible.length?visible.map(renderChangeCard).join(''):'<div class="empty">No archived content changes match these filters.</div>';const pager=pagerMarkup(state.page,pages);document.querySelector('#changes-pager-top').innerHTML=pager;document.querySelector('#changes-pager-bottom').innerHTML=pager;setParams({q:state.q,creator:state.creator,field:state.field,days:state.days,since:state.since,p:state.page});}
  for(const id of['changes-search','changes-creator'])document.querySelector('#'+id).addEventListener('input',()=>{state.page=1;render();});
  document.querySelector('#changes-field').addEventListener('change',()=>{state.page=1;render();});
  for(const id of['changes-days','changes-since'])document.querySelector('#'+id).addEventListener('change',async()=>{state.page=1;if(id==='changes-since'&&document.querySelector('#changes-since').value)document.querySelector('#changes-days').value='all';await ensureHistory();render();});
  bindPager(p=>render(p));render();
}

async function restoredPage(){
  const runtime=await loadRuntime(),payload=await loadIndex(runtime,'restored.json'),bots=Array.isArray(payload.bots)?payload.bots:[];
  const state={q:qs('q')||'',creator:qs('creator')||'',rating:qs('rating')||'any',page:Math.max(1,Number(qs('p'))||1)};
  app.innerHTML='<section class="hero"><h1>Verified restored bots</h1><p>Only bots that were confirmed unavailable/deleted and then directly returned HTTP 200 from SpicyChat\'s Character API are shown here. Listing-only reappearances stay unverified candidates instead of being called restorations.</p><div class="detail-actions"><a class="secondary-button" href="../activity/?type=restore-candidate">Unverified candidates</a></div></section><div class="changes-toolbar"><input id="restored-search" placeholder="Search restored bots"><input id="restored-creator" placeholder="Creator username"><select id="restored-rating"><option value="any">SFW + NSFW</option><option value="sfw">SFW only</option><option value="nsfw">NSFW only</option></select></div><div class="results-head"><h2>Restored</h2><span id="restored-count"></span></div><div id="restored-pager-top" class="pager-wrap pager-top"></div><section class="grid" id="restored-grid"></section><div id="restored-pager-bottom" class="pager-wrap"></div>';
  for(const [id,val]of[['restored-search',state.q],['restored-creator',state.creator],['restored-rating',state.rating]])document.querySelector('#'+id).value=val;
  function render(next){if(next)state.page=next;state.q=document.querySelector('#restored-search').value.trim();state.creator=document.querySelector('#restored-creator').value.trim();state.rating=document.querySelector('#restored-rating').value;const q=state.q.toLowerCase(),creator=state.creator.toLowerCase();const rows=bots.filter(x=>(!creator||String(x.creator||'').toLowerCase()===creator)&&(state.rating!=='sfw'||x.isNsfw===false)&&(state.rating!=='nsfw'||x.isNsfw)&&(!q||[x.id,x.name,x.title,x.creator,...(x.tags||[])].join(' ').toLowerCase().includes(q)));const pages=Math.max(1,Math.ceil(rows.length/PAGE_SIZE));if(state.page>pages)state.page=pages;const start=(state.page-1)*PAGE_SIZE,visible=rows.slice(start,start+PAGE_SIZE);document.querySelector('#restored-count').textContent=rows.length?(start+1)+'–'+Math.min(rows.length,start+PAGE_SIZE)+' of '+rows.length.toLocaleString():'0 matches';document.querySelector('#restored-grid').innerHTML=visible.length?visible.map(x=>card(x,localStorage.getItem('sca-blur-nsfw')!=='0')).join(''):'<div class="empty">No restored bots match.</div>';const pager=pagerMarkup(state.page,pages);document.querySelector('#restored-pager-top').innerHTML=pager;document.querySelector('#restored-pager-bottom').innerHTML=pager;setParams({q:state.q,creator:state.creator,rating:state.rating,p:state.page});}
  for(const id of['restored-search','restored-creator'])document.querySelector('#'+id).addEventListener('input',()=>{state.page=1;render();});document.querySelector('#restored-rating').addEventListener('change',()=>{state.page=1;render();});bindPager(p=>render(p));render();
}

function dedupeActivityEvents(input){
  const rows=[...(input||[])].filter(Boolean).sort((a,b)=>new Date(b.at||0)-new Date(a.at||0));
  const latestCandidate=new Map(),latestLifecycle=new Map();
  for(const row of rows){
    const id=String(row.id||'').toLowerCase();if(!id)continue;
    if(row.type==='restore-candidate'){if(!latestCandidate.has(id))latestCandidate.set(id,row);continue;}
    if(['deleted','restored'].includes(row.type)&&!latestLifecycle.has(id))latestLifecycle.set(id,row);
  }
  const keepCandidate=new Set();
  for(const [id,row] of latestCandidate){
    const lifecycle=latestLifecycle.get(id);
    if(!lifecycle||new Date(row.at||0)>new Date(lifecycle.at||0))keepCandidate.add(row);
  }
  return rows.filter(row=>row.type!=='restore-candidate'||keepCandidate.has(row));
}
async function activityPage(){
  const runtime=await loadRuntime(),payload=await loadIndex(runtime,'activity.json'),events=dedupeActivityEvents(Array.isArray(payload.events)?payload.events:[]);
  const state={q:qs('q')||'',creator:qs('creator')||'',type:qs('type')||'any',days:qs('days')||'7',page:Math.max(1,Number(qs('p'))||1)};
  app.innerHTML='<section class="hero"><h1>Archive activity</h1><p>Newly captured bots, confirmed deletions, direct-API verified restorations, and suspicious listing-only restoration candidates.</p></section><div class="changes-toolbar"><input id="activity-search" placeholder="Bot, creator or ID"><input id="activity-creator" placeholder="Creator username"><select id="activity-type"><option value="any">All activity</option><option value="new">Newly captured</option><option value="deleted">Deleted</option><option value="restored">Verified restored</option><option value="restore-candidate">Unverified restore candidate</option></select><select id="activity-days"><option value="1">Last 24 hours</option><option value="7">Last 7 days</option><option value="30">Last 30 days</option><option value="all">All indexed activity</option></select></div><div class="results-head"><h2>Activity</h2><span id="activity-count"></span></div><div id="activity-pager-top" class="pager-wrap pager-top"></div><section id="activity-list" class="changes-list"></section><div id="activity-pager-bottom" class="pager-wrap"></div>';
  for(const [id,val] of [['activity-search',state.q],['activity-creator',state.creator],['activity-type',state.type],['activity-days',state.days]])document.querySelector('#'+id).value=val;
  const typeLabel=t=>t==='new'?'Newly captured':t==='deleted'?'Confirmed deleted':t==='restored'?'Verified restored':'Unverified restore candidate';
  const toBot=(record,event)=>{
    const lk=record&&record.lastKnown||{};
    return {id:event.id,name:lk.name||event.name||event.id,title:lk.title||lk.description||event.title||'',creator:lk.creator_username||lk.creator||event.creator||'',tags:Array.isArray(lk.tags)?lk.tags:[],status:'public',firstSeenAt:record?.firstSeenAt,isNsfw:lk.is_nsfw??null,avatar:lk.avatar_url||lk.avatar,avatarFallback:lk.avatarFallback,messages:lk.num_messages??lk.messages??event.messages??0,rating:lk.rating_score??lk.rating??event.rating,activityLabel:'Restore candidate · '+date(event.at),activityNote:'Not counted as restored until the Character API confirms it.'};
  };
  const candidateRecordCache=new Map();
  async function loadCandidateRecord(id){
    if(candidateRecordCache.has(id))return candidateRecordCache.get(id);
    const promise=fetchJson(archiveBotUrl(runtime,id)).then(restrictLegacySubmission).catch(()=>null);
    candidateRecordCache.set(id,promise);
    return promise;
  }
  let renderSerial=0;
  async function render(next){
    const serial=++renderSerial;if(next)state.page=next;
    state.q=document.querySelector('#activity-search').value.trim();state.creator=document.querySelector('#activity-creator').value.trim();state.type=document.querySelector('#activity-type').value;state.days=document.querySelector('#activity-days').value;
    const q=state.q.toLowerCase(),creator=state.creator.toLowerCase(),cut=state.days==='all'?0:Date.now()-Number(state.days)*86400000;
    const rows=events.filter(x=>(state.type==='any'||x.type===state.type)&&(!creator||String(x.creator||'').toLowerCase()===creator)&&(!cut||new Date(x.at||0).getTime()>=cut)&&(!q||[x.id,x.name,x.title,x.creator].join(' ').toLowerCase().includes(q)));
    const pages=Math.max(1,Math.ceil(rows.length/PAGE_SIZE));if(state.page>pages)state.page=pages;const start=(state.page-1)*PAGE_SIZE,visible=rows.slice(start,start+PAGE_SIZE),candidateCards=state.type==='restore-candidate';
    document.querySelector('#activity-count').textContent=rows.length?(start+1)+'–'+Math.min(rows.length,start+PAGE_SIZE)+' of '+rows.length.toLocaleString():'0 matches';
    const list=document.querySelector('#activity-list');list.className=candidateCards?'grid':'changes-list';
    if(candidateCards&&visible.length){
      list.innerHTML='<div class="loading">Loading archived bot cards…</div>';
      const records=await Promise.all(visible.map(x=>loadCandidateRecord(x.id)));
      if(serial!==renderSerial)return;
      list.innerHTML=visible.map((x,i)=>card(toBot(records[i],x),localStorage.getItem('sca-blur-nsfw')!=='0')).join('');
    }else{
      list.innerHTML=visible.length?visible.map(x=>'<article class="change-row"><div class="change-main"><a href="'+esc(detailHref(x.id))+'"><b>'+esc(x.name||x.id)+'</b></a>'+(x.creator?'<a class="creator-link" href="'+esc(creatorHref(x.creator))+'">@'+esc(x.creator)+'</a>':'')+'<span class="history-kind">'+esc(typeLabel(x.type))+' · '+date(x.at)+'</span></div></article>').join(''):'<div class="empty">No archive activity matches these filters.</div>';
    }
    const pager=pagerMarkup(state.page,pages);document.querySelector('#activity-pager-top').innerHTML=pager;document.querySelector('#activity-pager-bottom').innerHTML=pager;setParams({q:state.q,creator:state.creator,type:state.type,days:state.days,p:state.page});
  }
  for(const id of['activity-search','activity-creator'])document.querySelector('#'+id).addEventListener('input',()=>{state.page=1;void render();});
  for(const id of['activity-type','activity-days'])document.querySelector('#'+id).addEventListener('change',()=>{state.page=1;void render();});
  bindPager(p=>void render(p));void render();
}
async function explorerPage(){
  const runtime=await loadRuntime(),times=await loadIndex(runtime,'archive-times.json'),activityPayload=await loadIndex(runtime,'activity.json');
  const activity=dedupeActivityEvents(Array.isArray(activityPayload.events)?activityPayload.events:[]);
  const today=new Date().toISOString().slice(0,10);
  const state={at:qs('at')||today,q:qs('q')||'',creator:qs('creator')||'',status:qs('status')||'any',rating:qs('rating')||'any',page:Math.max(1,Number(qs('p'))||1)};
  app.innerHTML='<section class="hero explorer-hero"><div><h1>Archive Explorer</h1><p>Browse the archive as of a chosen date. Statuses only claim what the archive could support at that point in time; missing historical coverage stays separate from deletion.</p></div></section>'+
    '<div class="explorer-toolbar"><label>Date<input id="explorer-at" type="date"></label><input id="explorer-q" placeholder="Bot name, creator or UUID"><input id="explorer-creator" placeholder="Creator username"><select id="explorer-status"><option value="any">Any status at this date</option><option value="public">Public at this date</option><option value="deleted">Deleted at this date</option><option value="not-yet-observed">Not yet observed</option><option value="coverage-unknown">Coverage unknown</option></select><select id="explorer-rating"><option value="any">SFW + NSFW</option><option value="sfw">SFW only</option><option value="nsfw">NSFW only</option></select></div>'+
    '<section class="stats-grid" id="explorer-stats"></section>'+
    '<div class="results-head"><div><h2>Bots around this date</h2><p class="filter-note">Cards come from the deduplicated archive activity index. Exact UUID searches can also reconstruct a bot that is outside this activity window.</p></div><span id="explorer-count"></span></div>'+
    '<div id="explorer-pager-top" class="pager-wrap pager-top"></div><section class="grid" id="explorer-grid"></section><div id="explorer-pager-bottom" class="pager-wrap"></div>';

  for(const [id,val] of [['explorer-at',state.at],['explorer-q',state.q],['explorer-creator',state.creator],['explorer-status',state.status],['explorer-rating',state.rating]])document.querySelector('#'+id).value=val;

  const recordCache=new Map();
  async function recordFor(id){
    const key=String(id||'').toLowerCase();if(recordCache.has(key))return recordCache.get(key);
    const p=fetchJson(archiveBotUrl(runtime,key)).then(restrictLegacySubmission).catch(()=>null);recordCache.set(key,p);return p;
  }
  function statusFromEvents(rows,end){
    let latest=null;
    for(const row of rows){
      const t=new Date(row.at||0).getTime();if(!Number.isFinite(t)||t>end)continue;
      if(!latest||t>latest.t)latest={row,t};
    }
    if(!latest)return'coverage-unknown';
    if(latest.row.type==='deleted'||latest.row.type==='restore-candidate')return'deleted';
    if(latest.row.type==='new'||latest.row.type==='restored')return'public';
    return'coverage-unknown';
  }
  function statusLabel(status){
    return status==='public'?'Public at this date':status==='deleted'?'Deleted at this date':status==='not-yet-observed'?'Not yet observed':'Coverage unknown';
  }
  function eventBot(row,status){
    return{id:row.id,name:row.name||row.id,title:row.title||'',creator:row.creator||'',tags:[],status:status==='public'?'public':status==='deleted'?'deleted':'unknown',isNsfw:row.classificationVersion===1?row.isNsfw:null,activityLabel:statusLabel(status),activityNote:status==='coverage-unknown'?'The archive had captured this ID, but does not have enough availability evidence to claim public or deleted for this date.':''};
  }
  function enrich(baseBot,record,status){
    if(!record)return baseBot;
    const lk=record.lastKnown||{},avatar=record.avatarArchive||{},metrics=record.metrics?.latest||{};
    return {...baseBot,name:lk.name||baseBot.name,title:lk.title||lk.description||baseBot.title,creator:lk.creator_username||lk.creator||baseBot.creator,tags:Array.isArray(lk.tags)?lk.tags:[],isNsfw:lk.is_nsfw??null,avatar:avatar.publicUrl||lk.avatar_url||lk.avatar||lk.image,avatarFallback:lk.avatar_url||lk.avatar||lk.image,messages:metrics.num_messages,rating:metrics.rating_score,firstSeenAt:record.firstSeenAt,status:status==='public'?'public':status==='deleted'?'deleted':'unknown'};
  }
  let serial=0;
  async function render(next){
    const mine=++serial;if(next)state.page=next;
    state.at=document.querySelector('#explorer-at').value||today;state.q=document.querySelector('#explorer-q').value.trim();state.creator=document.querySelector('#explorer-creator').value.trim();state.status=document.querySelector('#explorer-status').value;state.rating=document.querySelector('#explorer-rating').value;
    const end=new Date(state.at+'T23:59:59.999Z').getTime(),timeRows=Object.entries(times.bots||{});
    let captured=0,later=0;
    for(const [,m] of timeRows){const first=Array.isArray(m)?Number(m[0]||0):0;if(first&&first<=end)captured++;else later++;}
    const byId=new Map();
    for(const row of activity){
      const t=new Date(row.at||0).getTime();if(!Number.isFinite(t)||t>end)continue;
      const id=String(row.id||'').toLowerCase();if(!id)continue;
      let entry=byId.get(id);if(!entry){entry={latest:row,events:[]};byId.set(id,entry);}
      entry.events.push(row);
      if(new Date(row.at||0)>new Date(entry.latest.at||0))entry.latest=row;
    }
    const exact=/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(state.q)?state.q.toLowerCase():'';
    if(exact&&!byId.has(exact)){
      const m=times.bots?.[exact];const first=Array.isArray(m)?Number(m[0]||0):0;
      byId.set(exact,{latest:{id:exact,name:exact,creator:'',title:'',isNsfw:null,at:first?new Date(first).toISOString():state.at},events:[],forcedStatus:first&&first>end?'not-yet-observed':'coverage-unknown'});
    }
    const q=state.q.toLowerCase(),creator=state.creator.toLowerCase();
    let rows=[...byId.values()].map(entry=>{
      const status=entry.forcedStatus||statusFromEvents(entry.events,end);
      return{...entry.latest,_statusAtDate:status};
    }).filter(row=>{
      if(state.status!=='any'&&row._statusAtDate!==state.status)return false;
      if(state.rating==='sfw'&&row.isNsfw!==false)return false;if(state.rating==='nsfw'&&!row.isNsfw)return false;
      if(creator&&String(row.creator||'').toLowerCase()!==creator)return false;
      if(q&&!exact&&![row.id,row.name,row.title,row.creator].join(' ').toLowerCase().includes(q))return false;
      if(exact&&String(row.id||'').toLowerCase()!==exact)return false;
      return true;
    });
    rows.sort((a,b)=>new Date(b.at||0)-new Date(a.at||0));
    const knownPublic=[...byId.values()].filter(x=>(x.forcedStatus||statusFromEvents(x.events,end))==='public').length;
    const knownDeleted=[...byId.values()].filter(x=>(x.forcedStatus||statusFromEvents(x.events,end))==='deleted').length;
    document.querySelector('#explorer-stats').innerHTML='<div class="stat"><b>'+fmt(captured)+'</b><span>Bot IDs captured by this date</span></div><div class="stat"><b>'+fmt(later)+'</b><span>Captured after this date / not yet observed</span></div><div class="stat"><b>'+fmt(knownPublic)+'</b><span>Public status supported in indexed activity</span></div><div class="stat"><b>'+fmt(knownDeleted)+'</b><span>Deleted status supported in indexed activity</span></div>';

    const pages=Math.max(1,Math.ceil(rows.length/PAGE_SIZE));if(state.page>pages)state.page=pages;
    const start=(state.page-1)*PAGE_SIZE,visible=rows.slice(start,start+PAGE_SIZE);
    document.querySelector('#explorer-count').textContent=rows.length?(start+1)+'–'+Math.min(rows.length,start+PAGE_SIZE)+' of '+fmt(rows.length):'0 matches';
    const grid=document.querySelector('#explorer-grid');
    if(!visible.length)grid.innerHTML='<div class="empty">No archived bots match these filters at this date.</div>';
    else{
      grid.innerHTML='<div class="loading">Loading archived bot cards…</div>';
      const records=await Promise.all(visible.map(x=>recordFor(x.id)));if(mine!==serial)return;
      grid.innerHTML=visible.map((row,i)=>card(enrich(eventBot(row,row._statusAtDate),records[i],row._statusAtDate),localStorage.getItem('sca-blur-nsfw')!=='0')).join('');
    }
    const p=pagerMarkup(state.page,pages);document.querySelector('#explorer-pager-top').innerHTML=p;document.querySelector('#explorer-pager-bottom').innerHTML=p;
    setParams({at:state.at===today?'':state.at,q:state.q,creator:state.creator,status:state.status,rating:state.rating,p:state.page});
  }
  for(const id of['explorer-q','explorer-creator'])document.querySelector('#'+id).addEventListener('input',()=>{state.page=1;void render();});
  for(const id of['explorer-at','explorer-status','explorer-rating'])document.querySelector('#'+id).addEventListener('change',()=>{state.page=1;void render();});
  bindPager(p=>void render(p));void render();
}

function fnv32(text){let h=2166136261>>>0;for(const b of new TextEncoder().encode(String(text))){h^=b;h=Math.imul(h,16777619)>>>0;}return h>>>0;}
function searchTokens(text){return [...new Set((String(text||'').toLowerCase().match(/[a-z0-9][a-z0-9_'’-]{2,}/g)||[]).map(x=>x.replaceAll('’',"'")))];}
function bloomHas(encoded,token,bytes=32,hashes=4){if(!encoded)return false;let raw;try{raw=atob(encoded);}catch{return false;}if(raw.length<bytes)return false;for(let seed=0;seed<hashes;seed++){const bit=fnv32(seed+':'+token)%(bytes*8);if(!(raw.charCodeAt(bit>>3)&(1<<(bit&7))))return false;}return true;}
function archiveBotUrl(runtime,id){const compact=String(id||'').replaceAll('-','').toLowerCase(),prefix=compact.slice(0,2)||'__';return base(runtime)+'/bots/'+prefix+'/'+encodeURIComponent(String(id||'').toLowerCase())+'.json';}
const SEARCH_GROUPS={
  any:['name','title','description','greeting','greetings','persona','personality','definition','character_definition','characterDefinition','scenario','dialogue','example_dialogue','example_dialogues'],
  greeting:['greeting','greetings'],
  personality:['persona','personality','definition','character_definition','characterDefinition'],
  scenario:['scenario'],
  dialogue:['dialogue','example_dialogue','example_dialogues'],
  title:['name','title','description']
};
function recordSearchText(record,field){
  const keys=new Set(SEARCH_GROUPS[field]||SEARCH_GROUPS.any),pieces=[],lk=record.lastKnown||{};
  for(const key of keys)if(lk[key]!=null)pieces.push(typeof lk[key]==='string'?lk[key]:JSON.stringify(lk[key]));
  for(const row of record.fieldHistory||[]){const leaf=String(row?.path||'').split('.').pop();if(!keys.has(leaf))continue;for(const v of [row.from,row.to])if(v!=null)pieces.push(typeof v==='string'?v:JSON.stringify(v));}
  return pieces.join('\n').toLowerCase();
}
async function advancedSearchPage(){
  const runtime=await loadRuntime(),manifest=await loadIndex(runtime,'text-search.json');
  const state={q:qs('q')||'',field:qs('field')||'any',exact:qs('exact')==='1'};
  app.innerHTML='<section class="hero"><h1>Archived content search</h1><p>Search saved Greeting, Personality, Scenario, Example Dialogue, title text, and historical before/after values. A compact Bloom index narrows candidates first; matching bot records are then checked directly so Bloom false positives are not shown as results.</p></section><div class="changes-toolbar"><input id="archive-text-q" placeholder="Search archived text, bot ID or link" aria-label="Search archived text, bot ID or link"><select id="archive-text-field"><option value="any">All archived text</option><option value="greeting">Greeting</option><option value="personality">Personality</option><option value="scenario">Scenario</option><option value="dialogue">Example Dialogue</option><option value="title">Name / title</option></select><label class="checkline"><input id="archive-text-exact" type="checkbox"> Exact phrase</label><button id="archive-text-run" class="primary-button" type="button">Search</button></div><p class="filter-note" id="archive-text-status">The search index covers '+fmt(manifest.botCount)+' detailed bot records.</p><section class="grid" id="archive-text-results"></section>';
  document.querySelector('#archive-text-q').value=state.q;document.querySelector('#archive-text-field').value=state.field;document.querySelector('#archive-text-exact').checked=state.exact;
  bindExactBotLookup(document.querySelector('#archive-text-q'));
  let shardRows=null;
  async function loadRows(){
    if(shardRows)return shardRows;
    const shards=Array.isArray(manifest.shards)?manifest.shards:[];
    const payloads=await Promise.all(shards.map(s=>fetchJson(base(runtime)+'/indexes/text-search/'+s+'.json').catch(()=>({bots:{}}))));
    shardRows=payloads.flatMap(p=>Object.entries(p.bots||{}).map(([id,m])=>({id,meta:m||[]})));
    return shardRows;
  }
  async function run(){
    state.q=document.querySelector('#archive-text-q').value.trim();state.field=document.querySelector('#archive-text-field').value;state.exact=document.querySelector('#archive-text-exact').checked;
    setParams({q:state.q,field:state.field,exact:state.exact?'1':''});
    const out=document.querySelector('#archive-text-results'),status=document.querySelector('#archive-text-status'),tokens=searchTokens(state.q);
    const id=exactBotId(state.q);
    if(id){location.href=detailHref(id);return;}
    if(!state.q||!tokens.length){out.innerHTML='';status.textContent='Enter at least one searchable word (3+ characters).';return;}
    status.textContent='Loading compact search shards…';const rows=await loadRows(),bytes=Number(manifest.bloomBytes||32),hashes=Number(manifest.hashes||4);
    let candidates=rows.filter(r=>tokens.every(t=>bloomHas(r.meta[4],t,bytes,hashes)));
    candidates.sort((a,b)=>new Date(b.meta[5]||0)-new Date(a.meta[5]||0));
    if(candidates.length>1200&&tokens.length<2){out.innerHTML='<div class="empty">That single term matches too many archived bots. Add another word to narrow it down.</div>';status.textContent=fmt(candidates.length)+' Bloom candidates; refine the query before detailed verification.';return;}
    const verify=candidates.slice(0,250);status.textContent='Verifying '+fmt(verify.length)+' of '+fmt(candidates.length)+' Bloom candidates against archived bot records…';
    const records=await Promise.all(verify.map(async r=>{try{return restrictLegacySubmission(await fetchJson(archiveBotUrl(runtime,r.id)));}catch{return null;}}));
    const needle=state.q.toLowerCase(),matched=[];
    for(const record of records){if(!record)continue;const text=recordSearchText(record,state.field),ok=state.exact?text.includes(needle):tokens.every(t=>text.includes(t));if(!ok)continue;const lk=record.lastKnown||{},metrics=record.metrics?.latest||{},avatar=record.avatarArchive||{};matched.push({id:record.id,name:lk.name||lk.title||'Unknown bot',title:lk.title||'',creator:lk.creator_username||lk.creator||'',tags:Array.isArray(lk.tags)?lk.tags:[],status:record.status?.current||'unknown',firstSeenAt:record.firstSeenAt,lastSeenAt:record.lastSeenAt,isNsfw:lk.is_nsfw??null,avatar:avatar.publicUrl||lk.avatar_url||lk.avatar||lk.image,avatarFallback:lk.avatar_url||lk.avatar||lk.image,messages:metrics.num_messages,rating:metrics.rating_score});}
    out.innerHTML=matched.length?matched.map(x=>card(x,localStorage.getItem('sca-blur-nsfw')!=='0')).join(''):'<div class="empty">No verified archived records matched this query.</div>';
    status.textContent=fmt(matched.length)+' verified matches shown · '+fmt(candidates.length)+' Bloom candidates'+(candidates.length>verify.length?' · first '+fmt(verify.length)+' newest candidates verified; refine to search deeper':'')+'.';
  }
  document.querySelector('#archive-text-run').addEventListener('click',run);document.querySelector('#archive-text-q').addEventListener('keydown',e=>{if(e.key==='Enter')run();});if(state.q)run();
}

async function healthPage(){
  const runtime=await loadRuntime();
  const [h,manifest,stats,outcome]=await Promise.all([
    loadIndex(runtime,'health.json'),
    fetchJson(asset('data/manifest.json')).catch(()=>({})),
    fetchJson(asset('data/stats.json')).catch(()=>({})),
    fetchJson(asset('data/last-exploration-status.json')).catch(()=>({}))
  ]);
  const keys=[['unreadableRecords','Unreadable bot records'],['missingId','Records missing an ID'],['deletedIndexMissingRecord','Deleted-index entries without a bot record'],['deletedStatusMismatch','Deleted-index/status disagreements'],['richFieldMismatches','Rich-field index mismatches'],['availabilityHistoryProblems','Availability-history problems']],issues=keys.filter(([k])=>Number(h[k]||0)>0);
  const total=Number(manifest.totalBots||stats.totalBots||0),detailed=Number(h.materializedBots||0),coverage=total?((detailed/total)*100).toFixed(1):'0.0',exploration=manifest.exploration||{},storage=manifest.storage||{},runRows=(stats.runs||[]).filter(x=>x.kind==='archive-run'),lastRun=runRows.at(-1)||{};
  const recentRuns=runRows.slice(-20).reverse(),regressions=[];for(const r of recentRuns){const ex=r.exploration||{};if(ex.partial||ex.timeLimited||(Array.isArray(ex.errors)&&ex.errors.length))regressions.push((r.at||'Unknown run')+': partial/error');}
  app.innerHTML='<section class="hero"><h1>Archive health & coverage</h1><p>What the crawler has captured, how much has full archived detail, and the consistency checks behind the public indexes. Health index generated '+date(h.generatedAt)+'.</p></section>'+
    '<section class="stats-grid"><div class="stat"><b>'+esc(h.status||'unknown')+'</b><span>Index consistency</span></div><div class="stat"><b>v'+fmt(h.schemaVersion)+'</b><span>Archive index schema</span></div><div class="stat"><b>'+fmt(total)+'</b><span>Total bot IDs captured</span></div><div class="stat"><b>'+fmt(manifest.activeBots||stats.publicIndexBots)+'</b><span>Public right now</span></div><div class="stat"><b>'+fmt(manifest.deletedBots||stats.deletedBots)+'</b><span>Confirmed deleted</span></div><div class="stat"><b>'+fmt(detailed)+'</b><span>Detailed bot records</span></div><div class="stat"><b>'+coverage+'%</b><span>Detailed-record coverage</span></div><div class="stat"><b>'+fmt(h.creatorCount)+'</b><span>Creators indexed</span></div><div class="stat"><b>'+fmt(h.restoredBots)+'</b><span>Verified restored bots</span></div><div class="stat"><b>'+fmt(h.unverifiedRestoreCandidates)+'</b><span>Unverified restore candidates</span></div><div class="stat"><b>'+fmt(h.changesPreserved)+'</b><span>Meaningful changes preserved</span></div><div class="stat"><b>'+fmt(h.stalePublicBots)+'</b><span>Public detail records stale &gt;30d</span></div><div class="stat"><b>'+fmt(h.repairQueueBots)+'</b><span>Queued coverage repairs</span></div></section>'+
    '<div class="stats-layout"><section class="table-card"><h2>Crawler position</h2><div class="recent-list"><div class="recent-run"><div><b>'+esc(exploration.mode||'unknown')+'</b><br><span>discovery mode</span></div><div><b>'+fmt(exploration.page)+'</b><br><span>next numbered page</span></div></div><div class="recent-run"><div><b>'+fmt(exploration.pass)+'</b><br><span>deep-search pass</span></div><div><b>'+fmt(exploration.found)+'</b><br><span>public rows reported at scan</span></div></div><div class="recent-run"><div><b>'+fmt(outcome.pagesCompleted)+' / '+fmt(outcome.pageBudget)+'</b><br><span>last exploration pages</span></div><div><b>'+date(outcome.at||stats.generatedAt)+'</b><br><span>last completed run</span></div></div><div class="recent-run"><div><b>'+(outcome.switchedToCursor?'yes':'no')+'</b><br><span>last run switched to cursor</span></div><div><b>'+(outcome.partial?'partial':'complete')+'</b><br><span>last exploration outcome</span></div></div></div></section>'+
    '<section class="table-card"><h2>Archive indexes + storage</h2><div class="recent-list"><div class="recent-run"><div><b>'+fmt(h.changesIndexed)+'</b><br><span>hot content changes indexed</span></div><div><b>'+fmt(h.changesPreserved)+'</b><br><span>full change history preserved</span></div></div><div class="recent-run"><div><b>'+fmt(h.activityEvents)+'</b><br><span>activity events indexed</span></div><div><b>'+fmt(h.richFieldIndexBots)+'</b><br><span>rich-field records indexed</span></div></div><div class="recent-run"><div><b>'+fmt(h.archiveTimesIndexed)+'</b><br><span>archive-time records indexed</span></div><div><b>'+fmt(h.deletedIndexEntries)+'</b><br><span>deleted-index entries checked</span></div></div><div class="recent-run"><div><b>'+fmt(storage.usedBytes)+'</b><br><span>R2 bytes used</span></div><div><b>'+fmt(storage.mediaBytes)+'</b><br><span>archived media bytes</span></div></div><div class="recent-run"><div><b>'+fmt(lastRun.enrichment?.enriched)+'</b><br><span>details refreshed last batch</span></div><div><b>'+fmt(lastRun.images?.saved)+'</b><br><span>images saved last batch</span></div></div></div></section></div>'+
    '<section class="table-card"><h2>Recent crawler runs</h2><div style="overflow:auto"><table class="stats-table"><thead><tr><th>Run</th><th>Added</th><th>Pages</th><th>Duration</th><th>Result</th></tr></thead><tbody>'+recentRuns.map(r=>{const ex=r.exploration||{},bad=ex.partial||ex.timeLimited||(Array.isArray(ex.errors)&&ex.errors.length);return '<tr><td>'+esc(date(r.at))+'</td><td>+'+fmt(r.addedSincePrevious||0)+'</td><td>'+fmt(ex.pagesCompleted)+' / '+fmt(ex.pageBudget)+'</td><td>'+fmt(r.runDurationSeconds)+'s</td><td>'+(bad?'partial / warning':'complete')+'</td></tr>';}).join('')+'</tbody></table></div></section>'+
    '<section class="table-card"><h2>Recent run regression watch</h2>'+(regressions.length?'<div class="health-issues">'+regressions.slice(0,10).map(x=>'<div class="health-issue"><span>'+esc(x)+'</span></div>').join('')+'</div>':'<div class="health-ok">No partial/error flags in the most recent recorded crawler runs.</div>')+'</section>'+
    '<section class="table-card"><h2>Consistency checks</h2>'+(issues.length?'<div class="health-issues">'+issues.map(([k,l])=>'<div class="health-issue"><b>'+fmt(h[k])+'</b><span>'+esc(l)+'</span></div>').join('')+'</div>':'<div class="health-ok">No hard index consistency problems were found in this check.</div>')+'<p class="filter-note">'+fmt(h.missingCreator)+' detailed records currently have no creator username and '+fmt(h.missingName)+' have no usable name. Those are data-coverage gaps, not necessarily archive corruption.</p></section>'+
    '<footer class="footer">A discovered bot ID is not automatically a full bot record. Creator pages, archived rich-field filters and version history use the detailed/materialized records the archive has actually fetched.</footer>';
}

(async()=>{try{if(page==='creator')await creatorPage();else if(page==='changes')await changesPage();else if(page==='activity')await activityPage();else if(page==='explorer')await explorerPage();else if(page==='search')await advancedSearchPage();else if(page==='restored')await restoredPage();else if(page==='health')await healthPage();}catch(e){console.error(e);app.innerHTML='<div class="error">Could not load this archive page: '+esc(e.message||e)+'</div>';}})();

