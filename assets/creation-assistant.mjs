// Reference implementation. Pure local matching; no fetch, editor writes or AI.
const TYPES=new Set(["chatbot","lorebook","rulebook","groupChat"]);
const norm=x=>String(x??"").normalize("NFKC").toLocaleLowerCase("en").replace(/[^\p{L}\p{N}]+/gu," ").trim();
const terms=x=>Array.isArray(x)?x.filter(v=>typeof v==="string").slice(0,20).map(v=>norm(v.slice(0,100))).filter(Boolean):[];
const has=(text,word)=>word&&(" "+text+" ").includes(" "+word+" ");
const integer=x=>Number.isSafeInteger(x)&&x>=0;
const STOP=new Set(["a","an","the","i","want","would","like","make","create","with","and","for","of","to","is","in","my","bot","character","please"]);
function parseQuery(q){
 const s=norm(String(q??"").slice(0,500));
 // Deliberately limited negation support. Explicit exclusions take precedence.
 const negative=[];const positive=s.replace(/\b(?:no|not|without|exclude|avoid)\s+([\p{L}\p{N}]+)/gu,(_,w)=>{negative.push(w);return " "});
 return {positive:norm(positive),negative};
}
function getVocabulary(kind,vocab){
 const isRule=kind==="rulebook";
 const data=isRule?vocab?.rulebook:vocab?.chatbot;
 if(data?.schemaVersion!==1)return new Map();
 const list=isRule?(Array.isArray(data.groups)?data.groups.flatMap(g=>Array.isArray(g.tags)?g.tags:[]):[]):data.tags;
 if(!Array.isArray(list))return new Map();
 const retired=new Set((Array.isArray(data.archivedOnlyTags)?data.archivedOnlyTags:[]).map(x=>norm(x?.tag)));
 return new Map(list.filter(x=>typeof x==="string"&&!retired.has(norm(x))).slice(0,500).map(x=>[norm(x),x]));
}
export function recommendCreationIdeas(request,catalog,vocab={},tagOverview=null){
 if(catalog?.schemaVersion!==1||catalog?.contract!=="spicychat-creation-assistant-templates-v1"||!Array.isArray(catalog.templates)||catalog.templates.length>100)throw Error("Unsupported template catalog");
 const kind=request?.creationType??"chatbot";
 if(!TYPES.has(kind))throw Error("Unsupported creation type");
 const {positive,negative}=parseQuery(request?.query);
 const include=terms(request?.include);
 const exclude=[...new Set([...terms(request?.exclude),...negative])];
 const words=[...new Set(positive.split(" ").filter(x=>x.length>=2&&!STOP.has(x)))];
 const limit=Number.isInteger(request?.limit)?Math.max(1,Math.min(12,request.limit)):6;
 const rows=[];
 for(const t of catalog.templates){
  if(t?.creationType!==kind||t?.provenance!=="original-template"||typeof t.id!=="string")continue;
  const labels=[t.title,...(t.terms||[]),...(t.traits||[]),...(t.nativeTagCandidates||[]),...(t.settingIdeas||[]),...(t.themeIdeas||[]),...(t.memberRoleIdeas||[])].map(norm);
  const matches=x=>labels.some(y=>has(y,x)||has(x,y));
  if(exclude.some(matches))continue;
  const matched=[];
  let score=0;
  for(const k of include)if(matches(k)){score+=6;matched.push(k)}
  for(const k of words)if(matches(k)){score+=2;matched.push(k)}
  for(const k of (t.terms||[]).map(norm))if(k.includes(" ")&&has(positive,k)){score+=4;matched.push(k)}
  rows.push({template:t,score,matchedTerms:[...new Set(matched)]});
 }
 rows.sort((a,b)=>b.score-a.score||a.template.id.localeCompare(b.template.id));
 const found=rows.some(r=>r.score>0);
 // No pretend understanding: unmatched results are explicitly browse-only.
 const selected=(found?rows.filter(r=>r.score>0):rows).slice(0,limit);
 const vocabulary=kind==="lorebook"?new Map():getVocabulary(kind,vocab);
 const suggested=new Map();
 function suggest(label,reason){
  const key=norm(label);
  if(!vocabulary.has(key)||exclude.some(x=>has(key,x)||has(x,key)))return;
  if(!suggested.has(key))suggested.set(key,{tag:vocabulary.get(key),reason});
 }
 for(const k of include)suggest(k,"selected-preference");
 for(const [k,v] of vocabulary)if(has(positive,k))suggest(v,"explicit-query-match");
 // Do not promote unmatched browsing cards into tag recommendations.
 if(found)for(const {template:t} of selected)for(const tag of t.nativeTagCandidates||[])suggest(tag,"matched-template");
 const tags=[...suggested.values()].slice(0,12);
 const tagKeys=new Set(tags.map(x=>norm(x.tag)));
 const pairs=[];
 if((kind==="chatbot"||kind==="groupChat")&&tagOverview?.schemaVersion===1&&Array.isArray(tagOverview.topPairs)&&integer(tagOverview.coverage?.taggedBots)){
  for(const p of tagOverview.topPairs.slice(0,75)){
   const a=norm(p?.a),b=norm(p?.b);
   if(a===b||!tagKeys.has(a)||!tagKeys.has(b)||!integer(p.count)||p.count<20||p.count>tagOverview.coverage.taggedBots)continue;
   pairs.push({a:vocabulary.get(a),b:vocabulary.get(b),count:p.count,denominator:tagOverview.coverage.taggedBots,observedAt:typeof tagOverview.generatedAt==="string"?tagOverview.generatedAt:null,basis:"archived tag co-occurrence; not quality"});
  }
  pairs.sort((a,b)=>b.count-a.count);
 }
 return {schemaVersion:1,creationType:kind,matchMode:found?"lexical-match":"browse-only",inspirationOnly:true,generatedContent:false,results:selected.map(({template:t,score,matchedTerms})=>({templateId:t.id,title:t.title,score,matchedTerms,outline:t.outline,traits:t.traits,greetingStructures:t.greetingStructures,formatApproaches:t.formatApproaches,settingIdeas:t.settingIdeas,themeIdeas:t.themeIdeas,scenarioHooks:t.scenarioHooks,...(t.entryIdeas?{entryIdeas:t.entryIdeas}:{}),...(t.memberRoleIdeas?{memberRoleIdeas:t.memberRoleIdeas}:{}),...(t.keywordIdeas?{keywordIdeas:t.keywordIdeas}:{}),...(t.meterConcepts?{meterConcepts:t.meterConcepts}:{}),provenance:"original-template",confidence:"editorial"})),tagRecommendations:tags,observedTagPairs:pairs.slice(0,12),notices:["Scores are lexical relevance, not quality or probability.","English templates; complex negation and multilingual intent are not reliably parsed. Use explicit filters.","Review all choices locally. Nothing is written to a draft or sent to Archive."]};
}
