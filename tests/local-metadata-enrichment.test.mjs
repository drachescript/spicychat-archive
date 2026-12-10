import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {compileClassification,enrichLocal,suggestMatch,planDetailLookups} from '../assets/local-metadata-enrichment.js';
const rules=JSON.parse(fs.readFileSync(new URL('../data/public-classification-rules.json',import.meta.url)));
const compiled=compileClassification(rules);
const at='2026-12-01T00:00:00Z', id='aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
const obs=value=>({value,observedAt:at,nativeSource:'typesense'});
const compact=(fields,history=[])=>({contract:'archive-compact-public-metadata-v1',fields,history,historical:true,currentVerified:'unknown',lastObservedPublicAt:at});
const enrich=x=>enrichLocal({id,...x},compiled);
test('native empty tags remain authoritative; historical language and category evidence are dated',()=>{
 const r=enrich({native:{tags:[]},compact:compact({name:obs('[de] Dragon'),tags:obs(['FemalePOV'])})});
 assert.deepEqual(r.observations.tags.value,[]);assert.equal(r.classification.categories['female-pov'],undefined);
 assert.equal(r.language.codes[0],'de');assert.equal(r.language.evidence[0].historical,true);
 assert.equal(r.classification.categories.dragon[0].origin,'compact');
 assert.equal(suggestMatch(r,{mode:'all',conditions:[{kind:'category',value:'dragon'},{kind:'language',value:'de'}]}),true);
});
test('history fallback, field conflict and unsupported source',()=>{
 const r=enrich({compact:compact({name:obs('A'),title:{...obs('private'),nativeSource:'qol-bot-status-import'}},[{field:'name',...obs('B')},{field:'tags',...obs(['MalePOV'])}])});
 assert.deepEqual(r.conflicts,['name']);assert.equal(r.observations.title,undefined);assert.equal(r.observations.tags.origin,'compact-history');
});
test('reference identity and dated public provenance required; creator and status remain historical',()=>{
 const reference={contract:'archive-reference-metadata-v1',schemaVersion:1,result:'found',resource:{id,creationType:'chatbot'},metadata:{creatorId:{...obs('creator'),source:'archive-public-crawler',state:'observed',historical:true}},availability:{historicallyPublic:true,currentVerified:'unknown',lastObservedStatus:'deleted',lastObservedAt:at}};
 const r=enrich({reference});assert.equal(r.observations.creatorId.value,'creator');assert.equal(r.availability.currentVerified,'unknown');assert.equal(r.availability.lastObservedStatus,'deleted');
 assert.equal(enrich({reference:{...reference,resource:{...reference.resource,id:'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb'}}}).observations.creatorId,undefined);
});
test('ambiguous language and contradictory POV are not assignment matches',()=>{
 const r=enrich({compact:compact({name:obs('龍鳳天地'),tags:obs(['MalePOV','FemalePOV'])})});
 assert.equal(suggestMatch(r,{mode:'all',conditions:[{kind:'category',value:'male-pov'}]}),false);
 assert.equal(suggestMatch(r,{mode:'all',conditions:[{kind:'language',value:'zh'}]}),false);
});
test('30,589 synthetic IDs, duplicates, cache completeness and explicit hard ceiling',()=>{
 const rows=Array.from({length:30589},(_,i)=>({id:'aaaaaaaa-aaaa-4aaa-8aaa-'+i.toString(16).padStart(12,'0'),observations:i%2?{name:{value:'Known'}}:{}}));
 rows.push(rows[0],{id:'bad'});
 const silent=planDetailLookups(rows,{fieldsNeeded:['name']});assert.equal(silent.queue.length,0);
 const p=planDetailLookups(rows,{fieldsNeeded:['name'],explicit:true,budget:999,alreadyAttempted:[rows[0].id]});
 assert.equal(p.queue.length,80);assert.equal(p.diagnostics.duplicates,1);assert.equal(p.diagnostics.invalid,1);assert.equal(p.diagnostics.complete,15294);assert.equal(p.diagnostics.alreadyAttempted,1);assert.equal(p.diagnostics.deferred,15214);
 assert.equal(new Set(p.queue).size,80);
});

test('all shared Python classification fixtures match the portable consumer',()=>{
 const fixtures=JSON.parse(fs.readFileSync(new URL('../data/public-classification-fixtures.json',import.meta.url)));
 for(const c of fixtures.cases){
  const result=enrich({native:c.fields});
  assert.deepEqual(Object.keys(result.classification.categories).sort(),c.expected,c.id);
  assert.equal(Boolean(result.classification.potentialConflicts.length),Boolean(c.conflict),c.id);
 }
});
test('native reported language is labeled locally, cached field evidence counted once per ID',()=>{
 const a=enrich({native:{language:'German',title:'Quiet forest'},compact:compact({name:obs('Tree')})});
 assert.equal(a.language.codes[0],'de');assert.equal(a.language.evidence[0].origin,'native-local');
 const d=planDetailLookups([a,a],{fieldsNeeded:['name']}).diagnostics;
 assert.equal(d.nativeEvidenceRows,1);assert.equal(d.archiveCacheEvidenceRows,1);assert.equal(d.compactEvidenceRows,1);assert.equal(d.referenceEvidenceRows,0);assert.equal(d.complete,1);
});
