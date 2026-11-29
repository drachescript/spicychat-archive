// Reference implementation. Pure local matching; no fetch, editor writes or AI.
const TYPES=new Set(["chatbot","lorebook","rulebook","groupChat"]);
const norm=x=>String(x??"").normalize("NFKC").toLocaleLowerCase("en").replace(/[^\p{L}\p{N}]+/gu," ").trim();
const terms=x=>Array.isArray(x)?x.filter(v=>typeof v==="string").slice(0,20).map(v=>norm(v.slice(0,100))).filter(Boolean):[];
const has=(text,word)=>word&&(" "+text+" ").includes(" "+word+" ");
const integer=x=>Number.isSafeInteger(x)&&x>=0;
const STOP=new Set(["a","an","the","i","want","would","like","make","create","with","and","for","of","to","is","in","my","bot","character","please"]);
const MATCH_FIELDS=["terms","traits","nativeTagCandidates","settingIdeas","themeIdeas","memberRoleIdeas","keywordIdeas","entryIdeas","meterConcepts","formatApproaches","greetingStructures"];
const EXCLUDE_FIELDS=[...MATCH_FIELDS,"outline","scenarioHooks"];
const labelsFor=(t,fields)=>[t.title,...fields.flatMap(k=>t[k]||[])].map(norm).filter(Boolean);
function parseQuery(q,knownPhrases){
 const s=norm(typeof q==="string"?q.slice(0,500):"");
 // Recognize exact known phrases after simple negation markers, longest first.
 // This is not a general natural-language or multilingual negation parser.
 const negative=[];
 const tokens=s.split(" ").filter(Boolean), positive=[];
 const markers=new Set(["no","not","without","exclude","avoid"]);
 for(let i=0;i<tokens.length;i++){
  if(!markers.has(tokens[i])||i+1===tokens.length){positive.push(tokens[i]);continue;}
  const rest=tokens.slice(i+1).join(" ");
  const phrase=knownPhrases.find(p=>rest===p||rest.startsWith(p+" "))||tokens[i+1];
  negative.push(phrase);i+=phrase.split(" ").length;
 }
 return {positive:positive.join(" "),negative};
}
export function getLanguageGuidance(language,summary){
 const lang=typeof language==="string"?language.trim().toLowerCase().split(/[-_]/)[0]:"";
 if(!/^[a-z]{2,3}$/.test(lang))return null;
 const benchmarks={};
 if(summary?.schemaVersion===1&&summary?.contract==="spicychat-creation-assistant-research-v1"){
  const data=summary.languageBenchmarks?.[lang];
  for(const ref of ["cl100k_base","o200k_base"]){
   const v=data?.[ref];
   if(!v||!integer(v.samples)||v.samples<20||!Number.isFinite(v.meanAbsoluteError)||v.meanAbsoluteError<0||!Number.isFinite(v.meanSignedError)||!Number.isFinite(v.meanReferenceTokens)||v.meanReferenceTokens<0)continue;
   benchmarks[ref]={samples:v.samples,meanAbsoluteError:v.meanAbsoluteError,meanSignedError:v.meanSignedError,meanReferenceTokens:v.meanReferenceTokens};
  }
 }
 return {language:lang,templateLanguage:"en",status:Object.keys(benchmarks).length?"reference-evidence":"not-measured",benchmarks,observedAt:Object.keys(benchmarks).length&&typeof summary.generatedAt==="string"?summary.generatedAt:null,advice:lang==="en"?"Use a named tokenizer and review clarity before shortening.":"Write in the intended language; do not translate or remove nuance merely to lower token estimates. English templates may require adaptation.",basis:"QoL estimate compared with reference tokenizers on active chatbot fields; not native accuracy or writing quality"};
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
export function recommendCreationIdeas(request,catalog,vocab={},tagOverview=null,researchSummary=null){
 if(catalog?.schemaVersion!==1||catalog?.contract!=="spicychat-creation-assistant-templates-v1"||!Array.isArray(catalog.templates)||catalog.templates.length>100)throw Error("Unsupported template catalog");
 const kind=request?.creationType??"chatbot";
 if(!TYPES.has(kind))throw Error("Unsupported creation type");
 const vocabulary=kind==="lorebook"?new Map():getVocabulary(kind,vocab);
 const phrases=[...new Set([...vocabulary.keys(),...catalog.templates.filter(t=>t?.creationType===kind).flatMap(t=>labelsFor(t,MATCH_FIELDS))])].filter(x=>x.includes(" ")&&x.length<=100).sort((a,b)=>b.length-a.length||a.localeCompare(b));
 const {positive,negative}=parseQuery(request?.query,phrases);
 const include=terms(request?.include);
 const exclude=[...new Set([...terms(request?.exclude),...negative])];
 const words=[...new Set(positive.split(" ").filter(x=>x.length>=2&&!STOP.has(x)))];
 const limit=Number.isInteger(request?.limit)?Math.max(1,Math.min(12,request.limit)):6;
 const rows=[];
 for(const t of catalog.templates){
  if(t?.creationType!==kind||t?.provenance!=="original-template"||typeof t.id!=="string")continue;
  const labels=labelsFor(t,MATCH_FIELDS);
  const exclusionLabels=labelsFor(t,EXCLUDE_FIELDS);
  const matches=x=>labels.some(y=>has(y,x)||has(x,y));
  if(exclude.some(x=>exclusionLabels.some(y=>has(y,x)||has(x,y))))continue;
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
 return {schemaVersion:1,creationType:kind,matchMode:found?"lexical-match":"browse-only",inspirationOnly:true,generatedContent:false,results:selected.map(({template:t,score,matchedTerms})=>({templateId:t.id,title:t.title,score,matchedTerms,outline:t.outline,traits:t.traits,greetingStructures:t.greetingStructures,formatApproaches:t.formatApproaches,settingIdeas:t.settingIdeas,themeIdeas:t.themeIdeas,scenarioHooks:t.scenarioHooks,...(t.entryIdeas?{entryIdeas:t.entryIdeas}:{}),...(t.memberRoleIdeas?{memberRoleIdeas:t.memberRoleIdeas}:{}),...(t.keywordIdeas?{keywordIdeas:t.keywordIdeas}:{}),...(t.meterConcepts?{meterConcepts:t.meterConcepts}:{}),provenance:"original-template",confidence:"editorial"})),tagRecommendations:tags,observedTagPairs:pairs.slice(0,12),languageGuidance:getLanguageGuidance(request?.language,researchSummary),notices:["Scores are lexical relevance, not quality or probability.","English templates; simple known-phrase negation only. Complex negation and multilingual intent are not reliably parsed. Use explicit filters.","Review all choices locally. Nothing is written to a draft or sent to Archive."]};
}
