import assert from 'node:assert/strict';
import test from 'node:test';
import {readFileSync} from 'node:fs';
import {gzipSync} from 'node:zlib';
const source=readFileSync(new URL('../worker/src/index.js',import.meta.url),'utf8');
const ID='aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
const at='2026-12-02T06:00:00Z';
const botKey='bots/aa/'+ID+'.json';
async function harness(data,{gzip=false}={}){
  const {default:worker}=await import('data:text/javascript;base64,'+Buffer.from(source+'\n// '+Math.random()).toString('base64'));
  const reads=[], cache=new Map();
  globalThis.caches={default:{async match(r){return cache.get(r.url)?.clone()||null;},async put(r,v){cache.set(r.url,v.clone());}}};
  const env={ARCHIVE_BUCKET:{async get(key){reads.push(key);if(!Object.hasOwn(data,key))return null;
    const raw=Buffer.from(JSON.stringify(data[key]));const bytes=gzip?gzipSync(raw):raw;
    return {size:bytes.length,body:new Response(bytes).body};
  }}};
  const get=(type='chatbot',id=ID,suffix='')=>worker.fetch(new Request('https://test.invalid/api/archive/reference/'+type+'/'+id+suffix),env);
  return {get,reads};
}
const record={id:ID,status:{current:'deleted'},availabilityHistory:[{status:'public',from:at,source:'typesense'},
  {status:'deleted',from:'2026-12-03T00:00:00Z',source:'character-api:repeated-404'}],
  sources:{typesense:{lastSeenAt:at}},current:{typesense:{name:'Public name',tags:[],visibility:'public',creator_username:'creator',persona:'SECRET_DEFINITION'},
    'qol-bot-status-import':{name:'SECRET_IMPORT',description:'SECRET_IMPORT'},'character-api':{description:'SECRET_UNVERIFIED'}},
  lastKnown:{description:'SECRET_LASTKNOWN'},metrics:{latest:{num_messages:9999},history:[
    {source:'typesense',at,num_messages:0,rating_score:0},
    {source:'qol-bot-status-import',at,num_messages:9999,rating_score:9999}]}};
test('metadata-only bot projection preserves zero and historical status',async()=>{
  const h=await harness({[botKey]:record},{gzip:true});
  const r=await h.get();assert.equal(r.status,200);const text=await r.text(),j=JSON.parse(text);
  assert.equal(j.metadata.name.value,'Public name');assert.equal(j.metadata.description.value,null);
  assert.equal(j.metrics.messageCount.value,0);assert.equal(j.metrics.ratingScoreRaw.value,0);
  assert.equal(j.availability.currentVerified,'unknown');assert.equal(j.availability.lastObservedStatus,'deleted');
  assert.equal(j.history.observations.length,2);assert.doesNotMatch(text,/SECRET|9999/);
  assert.equal(j.metadata.tags.state,'observed');assert.deepEqual(j.metadata.tags.value,[]);
  assert.equal((await h.get()).status,200);assert.deepEqual(h.reads,[botKey]);
});
test('reject unverified imports and explicit private records',async()=>{
  for(const r of [{...record,status:{current:'unverified-import'}},{...record,status:{current:'private'}},
    {...record,availabilityHistory:[{status:'public',from:at,source:'qol-bot-status-import'}]}]){
    const h=await harness({[botKey]:r});assert.equal((await h.get()).status,404);
  }
});
test('book catalog lookup never loads definitions or turns fallback counts into zero',async()=>{
  const h=await harness({'indexes/rulebooks.json':{schemaVersion:1,generatedAt:at,rulebooks:[
    {id:ID,status:'not-public',name:ID,description:'',tags:[],numRules:0,lastSeenAt:at,publicDefinition:'SECRET'}]}});
  const r=await h.get('rulebook');assert.equal(r.status,200);const text=await r.text(),j=JSON.parse(text);
  assert.equal(j.metadata.name.state,'ambiguous');assert.equal(j.metadata.tags.state,'ambiguous');
  assert.equal(j.metadata.description.state,'ambiguous');
  assert.equal(j.metrics.messageCount.state,'not-applicable');assert.equal(j.availability.lastObservedAt,null);
  assert.equal(j.availability.currentVerified,'unknown');assert.equal(j.availability.lastObservedStatus,'not-public');
  assert.doesNotMatch(text,/SECRET|numRules/);assert.deepEqual(h.reads,['indexes/rulebooks.json']);
  const absent=await h.get('rulebook','bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb');assert.equal(absent.status,404);
  assert.equal(h.reads.length,1);
});
test('invalid, unsupported and missing inputs do not initiate scans',async()=>{
  const h=await harness({});
  assert.equal((await h.get('chatbot','invalid')).status,400);
  assert.equal((await h.get('chatbot',ID,'?notes=secret')).status,400);
  assert.equal((await h.get('persona')).status,200);
  assert.equal((await h.get('groupChat')).status,200);
  assert.equal(h.reads.length,0);assert.equal((await h.get()).status,404);
  assert.equal((await h.get('lorebook')).status,503);
});
test('duplicate catalog UUID fails closed',async()=>{
  const row={id:ID,status:'public',name:'name'};
  const h=await harness({'indexes/lorebooks.json':{schemaVersion:1,generatedAt:at,lorebooks:[row,row]}});
  assert.equal((await h.get('lorebook')).status,503);
});
test('metric history bounded and invalid numbers ignored',async()=>{
  const rows=Array.from({length:120},(_,i)=>({source:'typesense',at:new Date(Date.parse(at)+i*1000).toISOString(),num_messages:i,rating_score:i/10}));
  rows.push({source:'typesense',at:'2026-12-03T01:00:00Z',num_messages:'0',rating_score:null});
  const h=await harness({[botKey]:{...record,metrics:{history:rows}}});
  const j=await (await h.get()).json();assert.equal(j.history.truncated,true);assert.equal(j.history.observations.length,100);
  assert.equal(j.metrics.messageCount.value,119);assert.equal(j.metrics.ratingScoreRaw.value,11.9);
});

test('explicit public detail snapshot does not retroactively verify older detail metrics',async()=>{
  const h=await harness({[botKey]:{...record,
    sources:{typesense:{lastSeenAt:at},'character-api':{lastSeenAt:at}},
    current:{...record.current,'character-api':{visibility:'public',description:'Public detail'}},
    metrics:{history:[{source:'character-api',at:'2026-12-01T00:00:00Z',num_messages:9988},
      {source:'character-api',at,num_messages:0}]}}});
  const j=await (await h.get()).json();
  assert.equal(j.metadata.description.nativeSource,'character-api');
  assert.equal(j.metrics.messageCount.value,0);
  assert.equal(j.metrics.messageCount.nativeSource,'character-api');
  assert.equal(j.history.observations.length,1);
});
