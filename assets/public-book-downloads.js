// Export only captured public content; never fetch native/private endpoints.
const obj=v=>v!==null&&typeof v==='object'&&!Array.isArray(v);
const pick=(v,keys)=>Object.fromEntries(keys.filter(k=>Object.hasOwn(v||{},k)).map(k=>[k,v[k]]));
const BOOK=['name','description','tags','avatar_url','is_nsfw','num_entries','version','createdAt','updatedAt','archiveEntryOrder'];
const ENTRY=['id','entry_id','entryId','lorebook_id','lorebookId','name','keywords','content','version','is_nsfw','status','sortPriority','priority','createdAt','created_at','updatedAt','updated_at','activationDuration','activation_duration','duration','activationWindow','activation_window','enabled','caseSensitive','case_sensitive','matchWholeWords','match_whole_words','wildcard','useRegex','use_regex'];
export const isPublicLorebookEntry=v=>obj(v)&&(v.visibility==null||v.visibility==='public')&& !['hidden','is_hidden','is_private'].some(k=>v[k]===true);
const publicBook=v=>obj(v)&&(v.visibility==null||v.visibility==='public')&&Array.isArray(v.entries);
export function lorebookDownload(record,id){
  // Prefer the last captured detail (even for a currently unlisted book).
  // If only a historical snapshot has entries, explicitly identify that date.
  let source=record.detail, capturedAt=record.detailObservedAt||null;
  if(!publicBook(source)){
    const version=[...(record.versions||[])].reverse().find(v=>publicBook(v?.snapshot));
    source=version?.snapshot;capturedAt=version?.at||null;
  }
  if(!publicBook(source))return null;
  const entries=source.entries.filter(isPublicLorebookEntry).map(v=>pick(v,ENTRY));
  const count=Number.isSafeInteger(source.num_entries)?source.num_entries:null;
  return {format:'archive-public-lorebook-v1',id,...pick(source,BOOK),
    entries,archive:{capturedAt,expectedEntries:count,savedEntries:entries.length,
      fullContentVerified:false, contentCoverage:source.entryContentCoverage||(entries.filter(e=>typeof e.content==="string"&&e.content.length===100).length>=Math.max(2,Math.ceil(entries.length/2))?"suspected-preview":"unknown"),
      coverage:count===null?'unknown':count===entries.length?'count-matches':'partial-or-mismatch'}};
}
export function rulebookDownload(record){
  const def=record?.publicDefinition;
  if(!obj(def)||def.visibility!=='shared'||def.format!=='rulebook/v1-draft'||!Array.isArray(def.meters))return null;
  // This exact shared draft was captured by the public profile exporter.
  return def;
}
export function rulebookListingDownload(entry,id){
  return {format:'archive-public-rulebook-listing-v1',id,contentSaved:false,
    ...pick(entry,['name','description','creator','tags','cover','status','numRules','numVisibleMeters','definitionVisibility','firstSeenAt','lastSeenAt','unlistedSince'])};
}
export function bindBookDownload(root,selector,payload,filename){
  const button=root.querySelector(selector);
  if(!button||!payload)return;
  button.addEventListener('click',()=>{
    let url;
    try{
      url=URL.createObjectURL(new Blob([JSON.stringify(payload,null,2)+'\n'],{type:'application/json'}));
      const link=document.createElement('a');
      link.href=url;link.download=filename;
      document.body.append(link);link.click();link.remove();
      // Keep URL alive for browsers that begin the download asynchronously.
      const saved=url;setTimeout(()=>URL.revokeObjectURL(saved),30000);
    }catch(error){
      if(url)URL.revokeObjectURL(url);
      console.error('Archive download failed',error);
      button.textContent='Download failed — retry';
    }
  });
}

