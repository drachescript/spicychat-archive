// Read-only projection of the existing research exports. No crawler or network.
import {readFileSync,writeFileSync,renameSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
import {resolve} from 'node:path';
export function projectResearch(g,r){
 const assert=(ok,msg)=>{if(!ok)throw Error(msg)};
 assert(g.schemaVersion===1&&g.contract==="spicychat-character-optimization-guide-v1"&&r.schemaVersion===1,"Unsupported research version");
 assert(g.generatedAt===r.generatedAt&&JSON.stringify(g.datasetCoverage)===JSON.stringify(r.coverage),"Research/guide snapshot mismatch");
 const c=r.counts||{}, cov=r.coverage||{};
 const n=(k)=>{const x=c[k]??0;assert(Number.isSafeInteger(x)&&x>=0,"Invalid count: "+k);return x};
 const formats=["plist-candidate","wpp-candidate","attributes","json","yaml-candidate","markdown","dialogue-candidate","hybrid","prose-or-unclassified"];
 const bins=["16","32","64","128","256","512","1000","2000","4000","8000","16000","32000","64000","overflow"];
 const langs="ar cs de en es fr he hi hu id it ja ko ms nl pl pt ro ru sv th tr uk vi zh fil fa".split(" ");
 const types={chatbot:["name","title","greeting","personality","scenario","exampleDialogue","alternateGreeting","combinedAvailableFields"],lorebook:["name","description","entryName","entryContent","keyword"],rulebook:["name","description","ruleInstruction"],rulebookCatalogOnly:["name","description"]};
 const distribution=(p)=>{const samples=n(p+"/count");if(!samples)return null;return {samples,mean:Math.round(n(p+"/sum")/samples*100)/100,histogram:bins.map(upper=>[upper,n(p+"/hist/"+upper)]).filter(([,v])=>v>0)}};
 const cohorts={};
 for(const [type,fields] of Object.entries(types)){
  cohorts[type]={};
  for(const status of ["active","archived","unknown","history"]){
   if(status==="history"&&["rulebook","rulebookCatalogOnly"].includes(type))continue;
   const p=type+"/"+status, fieldStatistics={};
   for(const f of fields){const q=p+"/"+f,d=distribution(q+"/characters");if(!d)continue;
    fieldStatistics[f]={samples:d.samples,characters:d,estimatedTokens:distribution(q+"/estimate/qol"),referenceTokens:{"cl100k_base":distribution(q+"/tokenizer/cl100k_base"),"o200k_base":distribution(q+"/tokenizer/o200k_base")},formatSignals:d.samples>=20?Object.fromEntries(formats.map(k=>[k,n(q+"/formats/"+k)]).filter(([,v])=>v>0)):null};
   }
   const records=status==="history"?null:n(p+"/records");
   const row={records,fieldStatistics,confidence:records!==null&&records>=100?"descriptive": "limited-sample"};
   if(type==="chatbot"&&status!=="history")row.completeness={recordsWithText:n(p+"/recordsWithText"),allCoreFields:n(p+"/allCoreFields"),noEligibleSource:n(p+"/noEligibleSource"),nativeReportedScopeUnknown:distribution(p+"/nativeReportedScopeUnknown")};
   if(type==="lorebook")row.structure={entries:distribution(p+"/entryCount"),keywordsPerEntry:distribution(p+"/keywordCount"),recordsWithEntries:status==="history"?null:n(p+"/recordsWithEntries"),repeatedKeywordsWithinEntry:n(p+"/repeatedKeywordsWithinEntry"),overlappingKeywordsAcrossEntries:n(p+"/overlappingKeywordsAcrossEntries")};
   if(type==="rulebook"&&status!=="history"){
    const shared=n(p+"/recordsWithSharedDefinition");row.structure={sharedDefinitions:shared,meters:distribution(p+"/meterCount"),instructions:distribution(p+"/instructionCount"),meterTypes:shared>=20?Object.fromEntries(["clock","bar","number","select","boolean","text","counter","status","time","other"].map(k=>[k,n(p+"/meterType/"+k)]).filter(([,v])=>v>0)):null,meterCombinations:null};
   }
   if(type==="rulebookCatalogOnly")row.structure={reportedRules:distribution(p+"/numRules"),reportedVisibleMeters:distribution(p+"/numVisibleMeters"),definitionsAnalyzed:0};
   if(type==="lorebook"&&status==="active"){
    const q="activationSample/activeLorebook", groups=distribution(q+"/entriesPerExactKeyword");
    row.structure.lexicalActivationSample=groups?{eligibleIndexedBooks:n(q+"/eligibleIndexedBooks"),selectedBooks:n(q+"/selectedBooks"),unreadableBooks:n(q+"/unreadableBooks"),booksWithEntries:n(q+"/booksWithEntries"),truncatedBooks:n(q+"/truncatedBooks"),truncatedKeywordEntries:n(q+"/truncatedKeywordEntries"),sharedKeywordGroups:n(q+"/sharedKeywordGroups"),entriesPerExactKeyword:groups,estimatedEntryTokenSum:distribution(q+"/entryTokenSum/qol"),referenceEntryTokenSum:Object.fromEntries(["cl100k_base","o200k_base"].map(k=>[k,distribution(q+"/entryTokenSum/"+k)])),note:"Stable hash-ranked sample of up to 384 indexed public Lorebooks; exact normalized keyword match, not native runtime activation or context cost."}:null;
   }
   cohorts[type][status]=row;
  }
 }
 const languageBenchmarks={};
 for(const lang of langs){
  const p="chatbot/active/combinedAvailableFields/benchmark/", refs={};
  for(const ref of ["cl100k_base","o200k_base"]){
   const q=p+ref+"/qol/language-"+lang, samples=n(q+"/n");
   if(samples<20)continue;
   refs[ref]={samples,meanAbsoluteError:Math.round(n(q+"/absoluteError")/samples*100)/100,meanSignedError:Math.round((c[q+"/signedError"]??0)/samples*100)/100,meanReferenceTokens:Math.round(n(q+"/referenceTokens")/samples*100)/100};
  }
  if(Object.keys(refs).length)languageBenchmarks[lang]=refs;
 }
 const byCreationType={};for(const k of ["chatbot","lorebook","rulebook"]){const x=cov.byCreationType?.[k]??0;assert(Number.isSafeInteger(x)&&x>=0,"Bad coverage");byCreationType[k]=x;}
 const out={schemaVersion:1,contract:"spicychat-creation-assistant-research-v1",generatedAt:g.generatedAt,sourceGuideVersion:g.guideVersion,researchStatus:g.researchStatus,coverage:{analyzedRecords:cov.analyzedRecords,shardsAnalyzed:cov.shardsAnalyzed,shardsTotal:cov.shardsTotal,complete:cov.complete,byCreationType,rulebookCatalogOnlyListings:cov.rulebookCatalogOnlyListings??0,malformedRecords:cov.malformedRecords??0},cohorts,groupChat:{status:"not-measured",records:null,reason:"Public bot corpus excludes META; multi-character chatbot signals are not Group Chat counts.",templateSupport:true},languageBenchmarks,limitations:["Missing fields are not zero-length samples; format detectors overlap.","Known tokenizers are reference encodings, not confirmed native counts.",...((g.researchFindings||[]).some(x=>x.id==="native-context-behavior")?["Support reports chatbot/persona added at initialization, dynamic limited Lorebook/Rulebook inclusion, and creator-before/chat-after placeholder substitution. Exact budgets, activation/eviction and tokenizer identity remain unknown. Potential content is not active context usage."]:[]),"History rows are field/entry snapshots, not unique creations.","Rulebook meter-type counts require at least 20 shared definitions; combinations are not measured.","Language benchmarks require at least 20 active chatbot samples with reported language.","Aggregate frequency is not model quality or effectiveness." ]};
 assert(JSON.stringify(out).length<=262144,"Research summary exceeds consumer budget");return out;
}
if(process.argv[1]&&resolve(process.argv[1])===fileURLToPath(import.meta.url)){
 const root=fileURLToPath(new URL('../',import.meta.url));
 const read=p=>JSON.parse(readFileSync(resolve(root,p),'utf8'));
 const output=resolve(root,'data/creation-assistant/research-summary.json');
 const result=projectResearch(read('data/character-optimization-guide.json'),read('data/character-optimization-research.json'));
 const raw=JSON.stringify(result,null,2)+'\n';
 if(Buffer.byteLength(raw)>262144)throw Error('Research summary exceeds byte limit');
 if(readFileSync(output,'utf8')!==raw){writeFileSync(output+'.tmp',raw);renameSync(output+'.tmp',output);}
}
