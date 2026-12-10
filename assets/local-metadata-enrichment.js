// Portable local-only consumer of Archive's existing public metadata contracts.
import {languageEvidence} from './language-filter.js';
export const CONTRACT='archive-local-enrichment-v1';
export const LIMITS=Object.freeze({detailRequests:80,defaultDetailRequests:20});
const fields=['name','title','tags','description','creatorId','creatorUsername'];
const sources=new Set(['typesense','typesense:latest','typesense:explore','typesense:popular','typesense:trending','typesense:top-rated','character-api']);
const uuid=v=>typeof v==='string'&&/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(v)?v.toLowerCase():null;
const timestamp=v=>typeof v==='string'&&/^\d{4}-\d{2}-\d{2}T.+(?:Z|[+-]\d{2}:\d{2})$/.test(v)&&Number.isFinite(Date.parse(v))?new Date(v).toISOString():null;
const valid=(k,v)=>k==='tags'?Array.isArray(v)&&v.length<=80&&v.every(x=>typeof x==='string'&&x.length<=120):typeof v==='string'&&v.trim().length>0&&v.length<=(k==='description'?6000:240);
const norm=v=>v.normalize('NFKC').toLowerCase().replace(/’/g,"'").replace(/\s+/gu,' ').trim();
const escape=v=>v.replace(/[.*+?^$(){}|[\]\\]/g,'\\$&');
const copy=v=>Array.isArray(v)?[...v]:v;
function historical(k,o,origin){
  if(!o||!sources.has(o.nativeSource)||!timestamp(o.observedAt)||!valid(k,o.value))return null;
  return {value:copy(o.value),observedAt:timestamp(o.observedAt),nativeSource:o.nativeSource,origin,historical:true,currentVerified:'unknown'};
}
export function compileClassification(rules){
  if(rules?.contract!=='archive-public-classification-v1'||rules.rulesVersion!==1||!Array.isArray(rules.categories)||!Array.isArray(rules.exclusiveGroups))throw Error('Unsupported classification rules');
  const categories=rules.categories.map(c=>({id:c.id,labels:new Set(c.labels.map(norm)),patterns:c.labels.map(norm).map(label=>[label,new RegExp('(?<![\\p{L}\\p{N}_])'+escape(label)+'(?![\\p{L}\\p{N}_])','u')])}));
  return {categories,exclusiveGroups:rules.exclusiveGroups};
}
function classification(observations,compiled){
  const categories={};
  for(const c of compiled.categories){
    const hits=[];
    for(const k of ['name','title','tags']){
      const o=observations[k];if(!o)continue;
      const matches=k==='tags'?o.value.filter(t=>c.labels.has(norm(t))):[...new Set(c.patterns.filter(([,re])=>re.test(norm(o.value))).map(([label])=>label))];
      for(const label of matches)hits.push({field:k,label,kind:k==='tags'?'native-tag':'explicit-text-label-candidate',origin:o.origin,historical:o.historical,observedAt:o.observedAt,nativeSource:o.nativeSource});
    }
    if(hits.length)categories[c.id]=hits;
  }
  return {categories,potentialConflicts:compiled.exclusiveGroups.filter(g=>g.filter(c=>Object.hasOwn(categories,c)).length>1)};
}
// compact is the slot-6 payload for this already-resolved UUID, not an entire row.
export function enrichLocal({id,native={},compact=null,reference=null},compiled){
  id=uuid(id);if(!id)throw Error('Invalid character UUID');
  const compactOk=compact?.contract==='archive-compact-public-metadata-v1'&&compact.historical===true&&compact.currentVerified==='unknown'&&timestamp(compact.lastObservedPublicAt);
  const refOk=reference?.contract==='archive-reference-metadata-v1'&&reference.schemaVersion===1&&reference.result==='found'&&reference.resource?.creationType==='chatbot'&&uuid(reference.resource.id)===id&&reference.availability?.historicallyPublic===true&&reference.availability.currentVerified==='unknown';
  const observations={},conflicts=[];
  for(const k of fields){
    if(valid(k,native?.[k])){observations[k]={value:copy(native[k]),origin:'native-local',historical:false,observedAt:null,nativeSource:null};continue;}
    const candidates=[];
    if(compactOk){
      const c=historical(k,compact.fields?.[k],'compact');if(c)candidates.push(c);
      for(const h of Array.isArray(compact.history)?compact.history.slice(-4):[]){
        if(h?.field===k){const v=historical(k,h,'compact-history');if(v)candidates.push(v);}
      }
    }
    if(refOk){
      const o=reference.metadata?.[k];
      if(o?.state==='observed'&&o.historical===true&&o.source==='archive-public-crawler'){
        const v=historical(k,o,'reference');if(v)candidates.push(v);
      }
    }
    candidates.sort((a,b)=>b.observedAt.localeCompare(a.observedAt));
    if(candidates.length){
      const c=candidates[0];
      if(candidates.some(x=>x.observedAt===c.observedAt&&JSON.stringify(x.value)!==JSON.stringify(c.value)))conflicts.push(k);
      else observations[k]=c;
    }
  }
  // Run detection on the selected fields, then attach provenance per evidence item.
  // Mixed dates and sources are not a coherent historical snapshot.
  const values=Object.fromEntries(Object.entries(observations).map(([k,o])=>[k,o.value]));
  const reported=native?.language||native?.languageCode;
  if(typeof reported==='string'&&reported.length<=120)values.language=reported;
  const language=languageEvidence(values);
  language.evidence=language.evidence.map(e=>({...e,origin:e.field==='language'?'native-local':observations[e.field]?.origin,historical:e.field==='language'?false:observations[e.field]?.historical,observedAt:observations[e.field]?.observedAt??null,nativeSource:observations[e.field]?.nativeSource??null}));
  const availability=refOk&&timestamp(reference.availability.lastObservedAt)&&['public','deleted'].includes(reference.availability.lastObservedStatus)?{lastObservedStatus:reference.availability.lastObservedStatus,lastObservedAt:timestamp(reference.availability.lastObservedAt),historical:true,currentVerified:'unknown'}:{lastObservedStatus:'unknown',lastObservedAt:null,currentVerified:'unknown'};
  return {contract:CONTRACT,id,observations,conflicts,missing:fields.filter(k=>!observations[k]&&!conflicts.includes(k)),language,classification:classification(observations,compiled),availability};
}
// Local preview only: no membership changes. Unknown/conflicting evidence never matches.
export function suggestMatch(result,rule){
  if(!rule||!['all','any'].includes(rule.mode)||!Array.isArray(rule.conditions)||!rule.conditions.length)return false;
  const tests=rule.conditions.map(c=>{
    if(typeof c?.value!=='string'||!c.value.trim())return false;
    const o=result.observations;
    if(c.kind==='language')return result.language.state==='identified'&&!result.language.ambiguous.length&&result.language.codes[0]===c.value;
    if(c.kind==='category')return !result.classification.potentialConflicts.some(g=>g.includes(c.value))&&Object.hasOwn(result.classification.categories,c.value);
    if(c.kind==='tag')return !!o.tags?.value.some(t=>norm(t)===norm(c.value));
    if(c.kind==='creatorId')return o.creatorId?.value===c.value;
    if(c.kind==='creatorUsername')return typeof o.creatorUsername?.value==='string'&&norm(o.creatorUsername.value)===norm(c.value);
    if(c.kind==='historicalStatus')return result.availability.lastObservedStatus!=='unknown'&&result.availability.lastObservedStatus===c.value;
    if(c.kind==='text')return ['name','title','description'].some(k=>typeof o[k]?.value==='string'&&norm(o[k].value).includes(norm(c.value)));
    return false;
  });
  return rule.mode==='all'?tests.every(Boolean):tests.some(Boolean);
}
// A planner is not a downloader: callers supply already-cached metadata, choose IDs
// explicitly, then execute individual existing lookups within their own shared budget.
export function planDetailLookups(rows,{explicit=false,budget=LIMITS.defaultDetailRequests,fieldsNeeded=['name','title','tags'],alreadyAttempted=[]}={}){
  const limit=explicit&&Number.isSafeInteger(budget)?Math.max(0,Math.min(budget,LIMITS.detailRequests)):0;
  const requested=new Set(fieldsNeeded.filter(k=>fields.includes(k)));
  const attempted=new Set(alreadyAttempted.map(uuid).filter(Boolean)),seen=new Set(),queue=[];
  const diagnostics={input:0,invalid:0,duplicates:0,complete:0,alreadyAttempted:0,unresolved:0,planned:0,deferred:0,nativeEvidenceRows:0,archiveCacheEvidenceRows:0,compactEvidenceRows:0,referenceEvidenceRows:0};
  for(const r of rows){
    diagnostics.input++;const id=uuid(r?.id);
    if(!id){diagnostics.invalid++;continue;}if(seen.has(id)){diagnostics.duplicates++;continue;}seen.add(id);
    const origins=new Set(Object.values(r.observations||{}).map(o=>o?.origin));
    if(origins.has('native-local'))diagnostics.nativeEvidenceRows++;
    if(origins.has('compact')||origins.has('compact-history'))diagnostics.compactEvidenceRows++;
    if(origins.has('reference'))diagnostics.referenceEvidenceRows++;
    if(origins.has('compact')||origins.has('compact-history')||origins.has('reference'))diagnostics.archiveCacheEvidenceRows++;
    if(![...requested].some(k=>!r.observations?.[k]||r.conflicts?.includes(k))){diagnostics.complete++;continue;}
    diagnostics.unresolved++;
    if(attempted.has(id)){diagnostics.alreadyAttempted++;continue;}
    if(queue.length<limit)queue.push(id);else diagnostics.deferred++;
  }
  diagnostics.planned=queue.length;
  return {contract:CONTRACT,queue,diagnostics};
}
