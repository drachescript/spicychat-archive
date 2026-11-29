import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {recommendCreationIdeas,getLanguageGuidance} from '../assets/creation-assistant.mjs';
import {projectResearch} from '../scripts/project_creation_assistant.mjs';
const load=p=>JSON.parse(readFileSync(new URL('../'+p,import.meta.url),'utf8'));
const manifest=load('data/creation-assistant/manifest.json');
const catalog=load('data/creation-assistant/templates.json');
const summary=load('data/creation-assistant/research-summary.json');
const vocab={chatbot:load('data/tags.json'),rulebook:load('rulebook-tags.json')};
test('contract, limits and provenance',()=>{
 assert.equal(manifest.schemaVersion,1);
 assert.equal(manifest.privacy.promptProcessing,'local-only');
 assert.equal(manifest.privacy.automaticRequestsContainingDrafts,false);
 assert.equal(new Set(catalog.templates.map(t=>t.id)).size,catalog.templates.length);
 for(const kind of manifest.creationTypes)assert.ok(catalog.templates.some(t=>t.creationType===kind));
 for(const t of catalog.templates){assert.equal(t.provenance,'original-template');assert.equal(t.sampleSize,null);assert.equal(t.confidence,'editorial');assert.ok(Array.isArray(t.settingIdeas));assert.ok(Array.isArray(t.scenarioHooks));assert.ok(!('definition' in t));assert.ok(!('greeting' in t))}
 assert.ok(Buffer.byteLength(JSON.stringify(summary,null,2))<=manifest.resources.researchSummary.maxBytes);
});
test('local idea matching is bounded, typed, explainable and review only',()=>{
 const r=recommendCreationIdeas({creationType:'chatbot',query:'a quiet patient scholar in a fantasy world',limit:2},catalog,vocab);
 assert.equal(r.matchMode,'lexical-match');assert.equal(r.results[0].templateId,'quiet-guide');assert.ok(r.results[0].matchedTerms.includes('patient'));assert.ok(r.results.length<=2);assert.equal(r.inspirationOnly,true);assert.equal(r.generatedContent,false);
 assert.ok(r.tagRecommendations.every(t=>vocab.chatbot.tags.includes(t.tag)));
 const g=recommendCreationIdeas({creationType:'groupChat',query:'mystery team'},catalog,vocab);
 assert.equal(g.results[0].templateId,'mystery-team');assert.ok(g.results[0].memberRoleIdeas.length);
});
test('exclusions, fallback, retired tags and no automatic irrelevant pairs',()=>{
 const x=recommendCreationIdeas({query:'mystery detective without mystery',exclude:['detective'],include:['Step-Family'],limit:100},catalog,vocab);
 assert.ok(!x.results.some(r=>r.templateId==='mystery-investigator'));
 assert.ok(!x.tagRecommendations.some(r=>r.tag==='Step-Family'));
 assert.ok(x.results.length<=12);
 const y=recommendCreationIdeas({query:'zzzzunknown'},catalog,vocab);
 assert.equal(y.matchMode,'browse-only');assert.equal(y.tagRecommendations.length,0);
 const z=recommendCreationIdeas({query:'fantasy guide',include:['Fantasy','Adventure']},catalog,vocab,{schemaVersion:1,generatedAt:'2026-11-29',coverage:{taggedBots:1000},topPairs:[{a:'Fantasy',b:'Adventure',count:100},{a:'Fantasy',b:'NSFW',count:500}]});
 assert.equal(z.observedTagPairs.length,1);assert.equal(z.observedTagPairs[0].count,100);
});
test('projection reproduces existing evidence, excludes raw records, keeps unknown groups unknown',()=>{
 const g=load('data/character-optimization-guide.json'),r=load('data/character-optimization-research.json');
 const actual=projectResearch(g,r);
 assert.equal(actual.coverage.analyzedRecords,g.datasetCoverage.analyzedRecords);
 assert.equal(actual.groupChat.records,null);
 assert.equal(actual.cohorts.rulebook.active.structure.meterCombinations,null);
 assert.equal(actual.cohorts.chatbot.active.completeness.allCoreFields,r.counts['chatbot/active/allCoreFields']||0);
 const bad=structuredClone(r);bad.generatedAt='different';assert.throws(()=>projectResearch(g,bad),/snapshot mismatch/);
 const extra=structuredClone(r);extra.counts['private/raw-secret']=123;
 assert.deepEqual(projectResearch(g,extra),actual);
});

test('known-phrase exclusions and exclusions inside returned content',()=>{
 const x=structuredClone(catalog);
 x.templates.find(t=>t.id==='quiet-guide').terms.push('mind control');
 const r=recommendCreationIdeas({query:'quiet scholar without mind control'},x,vocab);
 assert.ok(!r.results.some(t=>t.templateId==='quiet-guide'));
 x.templates.find(t=>t.id==='quiet-guide').scenarioHooks.push('A hidden avalanche threatens the road.');
 const y=recommendCreationIdeas({query:'quiet scholar',exclude:['avalanche']},x,vocab);
 assert.ok(!y.results.some(t=>t.templateId==='quiet-guide'));
});
test('language guidance is explicitly selected, bounded and not native calibration',()=>{
 const data={schemaVersion:1,contract:'spicychat-creation-assistant-research-v1',generatedAt:'2026-11-29',languageBenchmarks:{ja:{cl100k_base:{samples:22,meanAbsoluteError:8,meanSignedError:-2,meanReferenceTokens:50},o200k_base:{samples:2,meanAbsoluteError:4,meanSignedError:1,meanReferenceTokens:20}}}};
 const x=getLanguageGuidance('ja-JP',data);
 assert.equal(x.status,'reference-evidence');assert.deepEqual(Object.keys(x.benchmarks),['cl100k_base']);assert.equal(x.templateLanguage,'en');
 assert.equal(getLanguageGuidance('ko',data).status,'not-measured');
 assert.equal(getLanguageGuidance('arbitrary draft text',data),null);
 assert.equal(recommendCreationIdeas({query:'scholar',language:'ja'},catalog,vocab,null,data).languageGuidance.language,'ja');
});
