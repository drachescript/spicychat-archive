import {rulebookDownload,rulebookListingDownload,bindBookDownload} from './public-book-downloads.js';
import {readLanguageFilter,languageParams,mountLanguageFilter,languageMatches,addLanguageLabels} from './language-filter.js';
import {canonicalRulebookTag, parseRulebookTags, matchesRulebookTags, toggleRulebookTag, groupedRulebookTags, rulebookCoverSeedUrl, hasSavedPublicRuleContent} from './rulebook-filters.js';
// Public Rulebook metadata only. Private rule bodies and hidden values are
// intentionally not in the Archive's Rulebook data source.
const app = document.getElementById('app');
const isDetail = document.body.dataset.page === 'rulebook';
const removedView = document.body.dataset.page === 'deleted-rulebooks';
const params = new URLSearchParams(location.search);
const esc = value => String(value ?? '').replace(/[&<>"']/g, ch => ({
  '&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'
})[ch]);
const fmt = v => v == null || v === '' || !Number.isFinite(Number(v)) ? '—' : Number(v).toLocaleString();
const date = value => {
  if (!value) return 'Not available';
  const n = typeof value === 'string' && /^\d{10,13}$/.test(value) ? Number(value) : value;
  const d = new Date(typeof n === 'number' && n < 100000000000 ? n * 1000 : n);
  return Number.isFinite(d.getTime()) ? d.toLocaleString() : 'Not available';
};
async function fetchJson(url) {
  const res = await fetch(url, {cache: 'no-store'});
  if (!res.ok) throw new Error('HTTP ' + res.status);
  return res.json();
}
async function sourceBase() {
  const runtime = await fetchJson('../data/runtime.json');
  return String(runtime.publicDataBaseUrl || '').replace(/\/$/, '');
}
function detailHref(id) {return '../rulebook/?id=' + encodeURIComponent(id);}
async function publicCoverSeeds() {
  // The public browser capture stores only filenames, not media.
  // This fallback also works while a new R2 Rulebook scan is in progress.
  try {
    const value=await fetchJson('../data/rulebook-cover-seeds.json');
    return value?.schemaVersion===1 && value.covers && typeof value.covers==='object'
      ? value.covers : {};
  } catch {return {};}
}
function tagsHtml(values) {
  return (Array.isArray(values)?values:[]).slice(0,14).map(v=>'<span>'+esc(v)+'</span>').join('');
}
function imageUrl(raw) {
  const value = String(raw || '').trim();
  if (!value || value.length > 2048) return '';
  if (/^https:\/\//i.test(value)) {
    try {
      const host = new URL(value).hostname.toLowerCase();
      if (host === 'cdn.nd-api.com' || host === 'cms.cdn.nd-api.com' || host === 'spicychat.ai' || host.endsWith('.spicychat.ai')) return value;
    } catch {}
    return '';
  }
  if (/^(?:\/\/|[a-z]+:)/i.test(value) || value.includes('..') || !/^[\w/.%?&=+\-]+$/.test(value)) return '';
  return 'https://cdn.nd-api.com/' + value.replace(/^\/+/, '');
}
function savedCover(item) {
  for(const key of ['cover','cover_image_url','coverImageUrl','cover_url','coverUrl','cover_image','coverImage','cover_path','coverPath','avatar_url','image_url','thumbnail_url','avatar','image']) {
    const src = imageUrl(item?.[key]);
    if(src) return src;
  }
  return '';
}
function coverMarkup(url, name, large=false) {
  const src=imageUrl(url);
  return '<div class="rulebook-cover '+(large?'rulebook-detail-cover':'rulebook-card-cover')+'">'+
    '<div class="rulebook-cover-empty">RB</div>'+
    (src?'<img src="'+esc(src)+'" alt="Cover for '+esc(name)+'" loading="lazy" decoding="async" data-rulebook-cover>':'')+
    '</div>';
}
function bindBrokenCovers(root=document) {
  root.querySelectorAll('img[data-rulebook-cover]').forEach(img=>img.addEventListener('error',()=>img.remove(),{once:true}));
}
function card(x, seeds) {
  const gone=x.status==='not-public',name=x.name||x.id;
  const saved=Boolean(x.contentSaved);
  const href=(saved||gone)?detailHref(x.id):'https://spicychat.ai/rulebook/'+encodeURIComponent(x.id);
  const extra=(saved||gone)?'':' target="_blank" rel="noopener noreferrer"';
  const cover=savedCover(x)||rulebookCoverSeedUrl(x.id,seeds);
  return '<article class="lorebook-card rulebook-card" data-rulebook-id="'+esc(x.id)+'">'+
    '<a class="lorebook-cover" href="'+esc(href)+'"'+extra+'>'+coverMarkup(cover,name)+
      (x.isNsfw?'<span class="lorebook-nsfw">NSFW</span>':'')+'</a>'+
    '<div class="lorebook-card-body"><div class="lorebook-card-top">'+
    '<a class="lorebook-name" href="'+esc(href)+'"'+extra+'>'+esc(name)+'</a>'+
    (gone?'<span class="lorebook-status is-archived">No longer public</span>':'')+'</div>'+
    (x.creator?'<a class="creator-link" href="../creator/?name='+encodeURIComponent(x.creator)+'">@'+esc(x.creator)+'</a>':'')+
    '<p class="lorebook-description">'+esc(x.description||'No description saved.')+'</p>'+
    '<div class="lorebook-tags">'+tagsHtml(x.tags)+'</div>'+
    '<div class="lorebook-card-foot"><span>'+fmt(x.numRules)+' '+(Number(x.numRules)===1?'rule':'rules')+'</span>'+
    '<span>Last seen '+esc(date(x.lastSeenAt).split(',')[0])+'</span></div></div></article>';
}
function setParams(values) {
  const url=new URL(location.href);
  for(const [key,val] of Object.entries(values)){
    if(val==null||val===''||val===1||val==='newest')url.searchParams.delete(key);
    else url.searchParams.set(key,String(val));
  }
  history.replaceState(null,'',url);
}
function renderBrowse(payload, seeds) {
  const all=Array.isArray(payload.rulebooks)
    ?payload.rulebooks.filter(x=>x.status==='public'||x.status==='not-public'):[];
  const tags=[...new Set(all.flatMap(x=>Array.isArray(x.tags)?x.tags:[]).filter(t=>typeof t==='string'&&t.trim()))]
    .sort((a,b)=>String(a).localeCompare(String(b)));
  const only=removedView?'not-public':'public';
  const publicCount=all.filter(x=>x.status==='public').length;
  const unavailableCount=all.filter(x=>x.status==='not-public').length;
  const savedCount=all.filter(x=>x.contentSaved===true).length;
  const title=removedView?'Deleted / Unlisted Rulebooks':'Public Rulebooks';
  const summary=removedView
    ?'Previously public Rulebook listings absent after a complete scan. Names, covers and descriptions may remain even when the rule definitions were never captured; absence does not prove deletion.'
    :'Public Rulebooks directory. Only Rulebooks with actual captured public rule content count as saved archives; others link to SpicyChat.';
  const countByTag=new Map();
  app.innerHTML=
    '<section class="hero lorebook-hero"><div><h1>'+title+'</h1>'+
    '<p>'+summary+'</p>'+
    '<p class="filter-note">Public listing metadata is a directory entry, not an archived rule definition. Private rules and hidden values are never stored.</p>'+
    '<div class="detail-actions"><a class="secondary-button" href="../deleted-rulebooks/">No longer public</a>'+
    '<a class="secondary-button" href="../rulebooks/">Still public</a></div></div>'+
    '<div class="lorebook-hero-stats"><div><b>'+fmt(unavailableCount)+'</b><span>Listings no longer public</span></div>'+
    '<div><b>'+fmt(publicCount)+'</b><span>Still public</span></div>'+
    '<div><b>'+fmt(savedCount)+'</b><span>Saved rule content</span></div></div></section>'+
    '<div class="layout filters-collapsed rulebook-browse-layout" id="rb-layout">'+
    '<aside id="rb-filters" class="filters rulebook-filters" aria-label="Rulebook tag filters">'+
    '<section class="rulebook-tag-panel" aria-label="Filter Rulebooks by tags">'+
    '<div class="rulebook-tag-controls"><strong>Narrow by tag</strong>'+
    '<label for="rb-match">Match included tags <select id="rb-match" aria-label="Match included tags">'+
    '<option value="any">Any</option><option value="all">All</option></select></label>'+
    '<button id="rb-tag-clear" type="button" class="secondary-button">Clear tag filters</button></div>'+
    '<input id="rb-tag-search" type="search" placeholder="Search tags" aria-label="Search Rulebook tags">'+
    '<p id="rb-tag-summary" class="filter-note" aria-live="polite"></p>'+
    '<div id="rb-tag-groups" class="rulebook-tag-groups"></div></section></aside>'+
    '<section class="results rulebook-results">'+
    '<button type="button" id="rb-toggle-filters" class="secondary-button filter-panel-toggle" aria-controls="rb-filters" aria-expanded="false">Show filters</button>'+
    '<div class="lorebook-toolbar rulebook-toolbar">'+
    '<input id="rb-q" type="search" placeholder="Search Rulebooks or creators" aria-label="Search Rulebooks">'+
    '<select id="rb-status" aria-label="Public availability"><option value="'+only+'">'+(removedView?'No longer public':'Still public')+'</option>'+
    '<option value="all">All available listings and saved archives</option><option value="'+(removedView?'public':'not-public')+'">'+
    (removedView?'Still public':'No longer public')+'</option></select>'+
    '<select id="rb-sort" aria-label="Sort Rulebooks"><option value="newest">Newest created</option>'+
    '<option value="seen">Last seen</option><option value="name">Name</option><option value="rules">Most rules</option></select></div>'+
    '<div class="results-head"><h2>'+(removedView?'Previously public Rulebook listings':'Still-public Rulebooks')+'</h2>'+
    '<span id="rb-count"></span></div><div id="rb-pager-top" class="pager-wrap pager-top"></div>'+
    '<section id="rb-grid" class="lorebook-grid"></section><div id="rb-pager" class="pager-wrap"></div>'+
    '<p class="detail-sub">Last catalog check: '+esc(date(payload.generatedAt))+
    (payload.lastScanComplete===false?' (incomplete scan; older statuses were kept)':'')+'</p></section></div>';
  const q=document.getElementById('rb-q'),status=document.getElementById('rb-status'),
    sort=document.getElementById('rb-sort'),match=document.getElementById('rb-match'),
    tagSearch=document.getElementById('rb-tag-search'),tagGroups=document.getElementById('rb-tag-groups');
  q.value=params.get('q')||'';
  status.value=params.get('status')||only;
  sort.value=params.get('sort')||'newest';
  match.value=params.get('match')==='all'?'all':'any';
  let selectedInclude=parseRulebookTags(params.get('include')||params.get('tag')||'');
  let selectedExclude=parseRulebookTags(params.get('exclude')==='none'?'':(params.get('exclude')||''));
  let page=Math.max(1,Number(params.get('p'))||1);
  const langFilter=readLanguageFilter(params);const languageHost=document.createElement('div');sort.after(languageHost);mountLanguageFilter(languageHost,langFilter,()=>{page=1;render();});
  const layout=document.getElementById('rb-layout');
  const filterToggle=document.getElementById('rb-toggle-filters');
  const filters=document.getElementById('rb-filters');
  let filtersOpen=false;
  try{filtersOpen=localStorage.getItem('sca-rulebook-filters-open')==='1';}catch{}
  function updateFilters(){
    layout.classList.toggle('filters-collapsed',!filtersOpen);
    filters.classList.toggle('open',filtersOpen);
    filterToggle.textContent=filtersOpen?'Hide filters':'Show filters';
    filterToggle.setAttribute('aria-expanded',String(filtersOpen));
    try{localStorage.setItem('sca-rulebook-filters-open',filtersOpen?'1':'0');}catch{}
  }
  filterToggle.addEventListener('click',()=>{filtersOpen=!filtersOpen;updateFilters();});
  updateFilters();

  function renderTagPanel(){
    const keyword=canonicalRulebookTag(tagSearch.value);
    const visible=tags.filter(tag=>canonicalRulebookTag(tag).includes(keyword));
    const baseRows=all.filter(item=>status.value==='all'||item.status===status.value);
    countByTag.clear();
    for(const item of baseRows){
      for(const value of new Set(parseRulebookTags(item.tags))){
        countByTag.set(value,(countByTag.get(value)||0)+1);
      }
    }
    tagGroups.innerHTML=groupedRulebookTags(visible).map(([group,values])=>
      '<div class="rulebook-tag-group"><h3>'+esc(group)+'</h3>'+
      values.map(tag=>{
        const key=canonicalRulebookTag(tag),inc=selectedInclude.includes(key),exc=selectedExclude.includes(key);
        return '<div class="rulebook-tag-option"><span class="rulebook-tag-label">'+esc(tag)+'</span>'+
          '<span class="rulebook-tag-count">'+fmt(countByTag.get(key)||0)+'</span>'+
          '<button type="button" data-rb-action="include" data-rb-tag="'+esc(tag)+'" aria-label="Include '+esc(tag)+'" aria-pressed="'+inc+'" class="rulebook-tag-toggle '+(inc?'is-include':'')+'" title="Include '+esc(tag)+'">+</button>'+
          '<button type="button" data-rb-action="exclude" data-rb-tag="'+esc(tag)+'" aria-label="Exclude '+esc(tag)+'" aria-pressed="'+exc+'" class="rulebook-tag-toggle '+(exc?'is-exclude':'')+'" title="Exclude '+esc(tag)+'">−</button></div>';
      }).join('')+'</div>'
    ).join('')||'<div class="empty">No matching tags.</div>';
    document.getElementById('rb-tag-summary').textContent=
      selectedInclude.length+' included · '+selectedExclude.length+' excluded. '+
      'Exclusions always remove any Rulebook with a selected tag.';
  }
  function render(){
    const term=q.value.toLowerCase().trim();
    let rows=all.filter(x=>{
      if(status.value!=='all'&&x.status!==status.value)return false;
      if(!languageMatches(x,langFilter,'rulebook'))return false;
      const rowTags=Array.isArray(x.tags)?x.tags:[];
      if(!matchesRulebookTags(rowTags,selectedInclude,selectedExclude,match.value))return false;
      return !term||[x.id,x.name,x.description,x.creator,...rowTags].join(' ').toLowerCase().includes(term);
    });
    rows.sort((a,b)=>sort.value==='name'?String(a.name||'').localeCompare(String(b.name||'')):
      sort.value==='rules'?Number(b.numRules||0)-Number(a.numRules||0):
      sort.value==='seen'?String(b.lastSeenAt||'').localeCompare(String(a.lastSeenAt||'')):
      String(b.createdAt||b.firstSeenAt||'').localeCompare(String(a.createdAt||a.firstSeenAt||'')));
    const per=48,pages=Math.max(1,Math.ceil(rows.length/per));page=Math.min(page,pages);
    setParams({...languageParams(langFilter),q:q.value,tag:null,include:selectedInclude.join(',')||null,
      exclude:selectedExclude.join(',')||null,match:match.value==='all'?'all':null,
      status:status.value===only?'':status.value,sort:sort.value,p:page});
    document.getElementById('rb-count').textContent=fmt(rows.length)+' matches';
    const grid=document.getElementById('rb-grid');
    const visible=rows.slice((page-1)*per,page*per);
    grid.innerHTML=visible.map(x=>card(x,seeds)).join('')||
      '<div class="empty">'+(removedView?'No Rulebook listings have been confirmed absent after a complete scan yet.':'No Rulebooks match those filters.')+'</div>';
    addLanguageLabels(grid,visible,langFilter,'rulebook');bindBrokenCovers(grid);
    const pager=pages<=1?'':'<nav class="pager"><button data-rb-page="'+(page-1)+'" '+(page===1?'disabled':'')+'>Previous</button>'+
      '<span>Page '+page+' of '+pages+'</span><button data-rb-page="'+(page+1)+'" '+(page===pages?'disabled':'')+'>Next</button></nav>';
    for(const id of ['rb-pager-top','rb-pager'])document.getElementById(id).innerHTML=pager;
    document.querySelectorAll('button[data-rb-page]').forEach(button=>button.onclick=()=>{
      page=Number(button.dataset.rbPage);render();window.scrollTo({top:0,behavior:'smooth'});
    });
    renderTagPanel();
  }
  for(const el of [q,status,sort,match]){
    el.addEventListener(el===q?'input':'change',()=>{page=1;render();});
  }
  tagSearch.addEventListener('input',renderTagPanel);
  tagGroups.addEventListener('click',event=>{
    const button=event.target.closest('button[data-rb-action][data-rb-tag]');
    if(!button)return;
    const selection=toggleRulebookTag(selectedInclude,selectedExclude,
      button.dataset.rbTag,button.dataset.rbAction);
    selectedInclude=selection.include;selectedExclude=selection.exclude;page=1;render();
  });
  document.getElementById('rb-tag-clear').addEventListener('click',()=>{
    selectedInclude=[];selectedExclude=[];tagSearch.value='';match.value='any';page=1;render();
  });
  render();
}
function publicMeterPreview(entry) {
  const meters=Array.isArray(entry?.meterPreview)?entry.meterPreview:[];
  if(!meters.length)return '';
  return '<section class="table-card"><h2>Public meter preview</h2>'+
    '<p class="filter-note">Only meter names and publicly displayed level labels. No private triggers, AI conditions or instructions are included.</p>'+
    '<div class="lorebook-history-list">'+meters.map(meter=>
      '<details class="history-detail"><summary>'+esc(meter.label||'Untitled')+
      (meter.kind?' · '+esc(meter.kind):'')+'</summary>'+
      (Array.isArray(meter.levels)&&meter.levels.length?
        '<p>'+esc(meter.levels.join(' · '))+'</p>':
        '<p>Meter details were not publicly captured.</p>')+
      '</details>').join('')+'</div></section>';
}
function visibilityLabel(entry) {
  const type=entry?.definitionVisibility;
  return type==='shared'?'Definition shared when observed':
         type==='private'?'Definition private when observed':'Definition visibility unknown';
}
function renderListingOnlyDetail(entry, id, seeds) {
  const name=entry.name||id;
  document.title=name+' · SpicyChat Archive';
  const cover=entry.cover||rulebookCoverSeedUrl(id,seeds);
  app.innerHTML='<section class="lorebook-detail-hero rulebook-detail-hero">'+coverMarkup(cover,name,true)+'<div>'+
    '<div class="lorebook-detail-title"><h1>'+esc(name)+'</h1>'+
    (entry.status==='not-public'?'<span class="lorebook-status">No longer public</span>':'')+'</div>'+
    (entry.creator?'<span class="creator-link">@'+esc(entry.creator)+'</span>':'')+
    '<p>'+esc(entry.description||'No public description was recorded.')+'</p>'+
    '<div class="lorebook-tags">'+tagsHtml(entry.tags)+'</div>'+
    '<div class="detail-actions"><a class="secondary-button" href="../deleted-rulebooks/">Unlisted Rulebooks</a>'+
    '<a class="secondary-button" href="../rulebooks/">Public Rulebooks</a>'+
    '<a class="secondary-button" href="https://spicychat.ai/rulebook/'+esc(id)+'" target="_blank" rel="noopener noreferrer">Original SpicyChat page</a><button type="button" class="secondary-button" data-download-listing>Download listing metadata (JSON)</button></div></div></section>'+
    '<section class="table-card"><h2>Historical public listing only</h2>'+
    '<p>The Archive retained publicly listed information, not the Rulebook definitions, meter instructions or hidden settings. This is not a recoverable full Rulebook. A listing disappearing does not prove deletion.</p>'+
    '<div class="lorebook-meta-grid">'+
    '<div><span>Rule count shown in listing</span><b>'+fmt(entry.numRules)+'</b></div>'+
    '<div><span>Visible meters captured</span><b>'+fmt(entry.numVisibleMeters)+'</b></div>'+
    '<div><span>Definition visibility</span><b>'+esc(visibilityLabel(entry))+'</b></div>'+
    '<div><span>First observed</span><b>'+esc(date(entry.firstSeenAt))+'</b></div>'+
    '<div><span>Last seen public</span><b>'+esc(date(entry.lastSeenAt))+'</b></div>'+
    '<div><span>No longer listed since</span><b>'+esc(date(entry.unlistedSince))+'</b></div>'+
    '<div><span>Rulebook ID</span><b class="mono">'+esc(id)+'</b></div></div></section>'+
    publicMeterPreview(entry);
  bindBookDownload(app,"[data-download-listing]",rulebookListingDownload(entry,id),"rulebook-listing-"+id+".json");
  bindBrokenCovers(app);
}
function renderDetail(record, id, seeds) {
  const doc=record.listing||{}, tags=doc.tags||[], versions=record.versions||[],
    statuses=record.statusHistory||[], status=record.status?.current||'unknown';
  const name=doc.name||doc.title||id;
  if(!hasSavedPublicRuleContent(record)){
    app.innerHTML='<section class="table-card"><h1>Rule content was not archived</h1>'+
      '<p>Only a public listing was observed. Titles, tags, cover links and rule counts '+
      'do not preserve the rules themselves. This is not a recoverable Rulebook archive.</p>'+
      '<a class="secondary-button" target="_blank" rel="noopener noreferrer" href="https://spicychat.ai/rulebook/'+
      esc(id)+'">View original on SpicyChat</a></section>';
    return;
  }
  document.title=name+' · SpicyChat Archive';
  const image=savedCover(doc)||rulebookCoverSeedUrl(id,seeds);
  const download=rulebookDownload(record);
  app.innerHTML='<section class="lorebook-detail-hero rulebook-detail-hero">'+coverMarkup(image,name,true)+'<div>'+
    '<div class="lorebook-detail-title"><h1>'+esc(name)+'</h1>'+
    (status!=='public'?'<span class="lorebook-status">No longer public</span>':'')+'</div>'+
    (doc.creator_username?'<span class="creator-link">@'+esc(doc.creator_username)+'</span>':'')+
    '<p>'+esc(doc.description||'No description saved.')+'</p>'+
    '<div class="lorebook-tags">'+tagsHtml(tags)+'</div>'+
    '<div class="detail-actions"><a class="secondary-button" href="../deleted-rulebooks/">No longer public</a>'+
    '<a class="secondary-button" href="../rulebooks/">Still public</a>'+
    '<a class="secondary-button" href="https://spicychat.ai/rulebook/'+esc(id)+'" target="_blank" rel="noopener">Original SpicyChat page</a>'+(download?'<button type="button" class="secondary-button" data-download-rulebook>Download saved Rulebook (JSON)</button>':'')+'</div>'+
    (status==='not-public'?'<p class="filter-note">Not in the last complete public listing. This does not prove deletion.</p>':'')+
    '</div></section>'+
    '<section class="stats-grid lorebook-detail-stats">'+
    '<div class="stat"><b>'+fmt(doc.num_rules??doc.numRules??doc.rule_count)+'</b><span>Rules shown in listing</span></div>'+
    '<div class="stat"><b>'+fmt(versions.length)+'</b><span>Saved listing versions</span></div>'+
    '<div class="stat"><b>'+fmt(doc.numAttachedBots??doc.numAttachedCharacters)+'</b><span>Attached bots</span></div>'+
    '<div class="stat"><b>'+fmt(doc.numAttachedPersonas)+'</b><span>Attached personas</span></div></section>'+
    '<section class="table-card"><h2>Public visibility</h2><p>'+
    esc(visibilityLabel({definitionVisibility:doc.definition_visibility||doc.profile_visibility_at_capture}))+
    '</p></section>'+
    '<section class="table-card"><h2>Archive dates</h2><div class="lorebook-meta-grid">'+
    '<div><span>Created (SpicyChat)</span><b>'+esc(date(doc.createdAt))+'</b></div>'+
    '<div><span>First saved by Archive</span><b>'+esc(date(record.firstSeenAt))+'</b></div>'+
    '<div><span>Last observed</span><b>'+esc(date(record.lastObservedAt))+'</b></div>'+
    '<div><span>Last updated</span><b>'+esc(date(doc.updatedAt))+'</b></div>'+
    '<div><span>Rulebook ID</span><b class="mono">'+esc(id)+'</b></div></div></section>'+
    '<section class="table-card"><h2>Saved public Rulebook definition</h2>'+
    '<p>Shared public meter and rule instructions captured while available. Private and hidden configuration is not included.</p>'+
    '<div class="lorebook-history-list">'+record.publicDefinition.meters.map((meter,i)=>
      '<details class="history-detail"><summary>Meter '+(i+1)+': '+
      esc(meter.name||meter.label||meter.title||'Untitled meter')+'</summary><div class="pre">'+
      esc(JSON.stringify(meter,null,2))+'</div></details>').join('')+'</div></section>'+
    '<section class="table-card"><h2>Availability history</h2><div class="lorebook-history-list">'+
    (statuses.length?statuses.slice().reverse().map(x=>
      '<div class="recent-run"><span>'+esc(date(x.at))+'</span><b>'+
      esc(x.status==='not-public'?'No longer public':x.status)+'</b></div>').join(''):
      '<div class="empty">No changes in public listing status yet.</div>')+'</div></section>'+
    '<section class="table-card"><h2>Saved listing versions</h2><div class="lorebook-history-list">'+
    (versions.length?versions.slice().reverse().map((x,i)=>
      '<details class="history-detail"><summary>Listing '+esc(date(x.at))+'</summary>'+
      '<div class="pre">'+esc(JSON.stringify(x.metadata||{},null,2))+'</div></details>').join(''):
      '<div class="empty">No saved listing versions yet.</div>')+'</div></section>';
  bindBookDownload(app,"[data-download-rulebook]",download,"rulebook-"+id+".json");
  bindBrokenCovers(app);
}
async function main() {
  const [base, seeds]=await Promise.all([sourceBase(),publicCoverSeeds()]);
  if (!base) throw new Error('Archive data source is not configured');
  if(isDetail) {
    const id=String(params.get('id')||'').trim().toLowerCase();
    if(!/^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/.test(id)){
      app.innerHTML='<div class="error">A valid Rulebook ID is needed.</div>';return;
    }
    const catalog=await fetchJson(base+'/indexes/rulebooks.json');
    const listing=Array.isArray(catalog.rulebooks)
      ?catalog.rulebooks.find(row=>row.id===id):null;
    if(listing && !listing.contentSaved){
      renderListingOnlyDetail(listing,id,seeds);
      return;
    }
    const prefix=id.replaceAll('-','').slice(0,2);
    let record;
    try {
      record=await fetchJson(base+'/rulebooks/'+prefix+'/'+encodeURIComponent(id)+'.json');
    } catch(error) {
      if(String(error.message||error).includes('HTTP 404')) {
        app.innerHTML='<section class="table-card"><h1>No saved Rulebook definition</h1>'+
          '<p>This Rulebook had only listing metadata, not captured rules. It is not a recoverable archive.</p>'+
          '<a class="secondary-button" href="https://spicychat.ai/rulebook/'+esc(id)+
          '" target="_blank" rel="noopener noreferrer">Open original on SpicyChat</a></section>';
        return;
      }
      throw error;
    }
    renderDetail(record,id,seeds);
  } else {
    const index=await fetchJson(base+'/indexes/rulebooks.json');
    renderBrowse(index,seeds);
  }
}
main().catch(error=>{
  console.warn('Rulebook archive not ready',error);
  app.innerHTML='<section class="hero lorebook-hero"><div><h1>Rulebooks</h1>'+
    '<p>The Rulebook archive does not have a published catalog yet, or it could not be loaded.</p>'+
    '<a class="secondary-button" href="https://spicychat.ai/rulebooks/explore" target="_blank" rel="noopener">Explore public Rulebooks on SpicyChat</a></div></section>';
});
