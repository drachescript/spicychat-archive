import assert from 'node:assert/strict';
import test from 'node:test';
import {readFileSync} from 'node:fs';
const source=readFileSync(new URL('../worker/src/index.js',import.meta.url),'utf8');
const base='https://test.invalid/api/archive/recommendations/v1';
const AT='2026-12-18T00:00:00Z', ID='aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', ID2='bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
const PREFIX='indexes/recommendations/v1/';
const key=(id)=>'bots/'+id.slice(0,2)+'/'+id+'.json';
const bucket=(v,mask=63)=>{let h=2166136261;for(const b of new TextEncoder().encode(v))h=Math.imul(h^b,16777619)>>>0;return (h&mask).toString(16).padStart(2,'0');};
const manifest={schemaVersion:1,contract:'archive-recommendations-v1',snapshot:AT,generatedAt:AT,shards:64,poolLimit:150,coverage:{eligiblePublicRows:2}};
const records=(doc,source='typesense',status='public',id=ID)=>({id,status:{current:status},availabilityHistory:[{status:'public',from:AT,source}],
  current:{[source]:doc},sources:{[source]:{lastSeenAt:AT}},lastKnown:{description:'private wolf'},metrics:{history:[]}});
async function harness(data){
  const {default:worker}=await import('data:text/javascript;base64,'+Buffer.from(source+'\n// '+Math.random()).toString('base64'));
  const reads=[],cache=new Map();
  globalThis.caches={default:{async match(r){return cache.get(r.url)?.clone()||null;},async put(r,v){cache.set(r.url,v.clone());}}};
  const env={ARCHIVE_BUCKET:{async get(k){reads.push(k);if(!Object.hasOwn(data,k))return null;const raw=Buffer.from(JSON.stringify(data[k]));return {size:raw.length,body:new Response(raw).body};}}};
  return {reads,get:(path,opts)=>worker.fetch(new Request(base+path,opts),env),reference:(id)=>worker.fetch(new Request("https://test.invalid/api/archive/reference/chatbot/"+id),env)};
}
test('static public API descriptor matches live limits and routes',async()=>{
  const d=JSON.parse(readFileSync(new URL('../data/qol-for-you-contract.json',import.meta.url),'utf8'));
  const h=await harness({});
  const m=await (await h.get('/manifest')).json();
  assert.equal(d.contract,m.contract);
  for(const [k,v] of Object.entries(m.limits))assert.equal(d.limits[k],v);
  assert.equal(d.endpoints.metadata,d.baseUrl+m.endpoints.metadata.replace('/api/archive/recommendations/v1',''));
  assert.equal(d.endpoints.candidates,d.baseUrl+m.endpoints.candidates.replace('/api/archive/recommendations/v1',''));
});
test('static timestamp capabilities and synthetic fixture fields match live shape',async()=>{
  const d=JSON.parse(readFileSync(new URL('../data/qol-for-you-contract.json',import.meta.url),'utf8'));
  const examples=JSON.parse(readFileSync(new URL('../data/qol-for-you-examples.json',import.meta.url),'utf8'));
  const h=await harness({});
  const m=await (await h.get('/manifest')).json();
  assert.deepEqual(m.timestampCapabilities,d.timestampCapabilities);
  const g=(await (await h.get('/timestamps?type=groupChat&ids='+ID)).json()).results[0];
  for(const field of d.timestampFields)assert.deepEqual(g.timestamps[field],examples.examples[1].response.results[0].timestamps[field]);
});
test('shared classification rules have exact versioned parity',()=>{
  const rules=JSON.parse(readFileSync(new URL('../data/public-classification-rules.json',import.meta.url),'utf8'));
  const embedded=JSON.parse(source.match(/const REC_RULES = (.+);/)[1]);
  assert.deepEqual(embedded,{rulesVersion:rules.rulesVersion,categories:rules.categories,exclusiveGroups:rules.exclusiveGroups});
});
test('bulk metadata is bounded, source dated and excludes hidden/unverified definition text',async()=>{
  const doc={name:'Dragon',title:'Fantasy',description:'A vampire appears',greeting:'A fairy greets you',personality:'SECRET werewolf',scenario:'SECRET demon',definition_visible:false,visibility:'public',rating_count:0,num_messages:7};
  const h=await harness({[key(ID)]:records(doc),[key(ID2)]:records({...doc,visibility:'private'},'character-api','public',ID2)});
  assert.equal((await h.get('/metadata?ids='+ID+','+ID)).status,400);assert.equal(h.reads.length,0);
  const r=await h.get('/metadata?ids='+ID+','+ID2);assert.equal(r.status,200);const j=await r.json();
  const a=j.results[0];assert.equal(a.result,'found');assert.equal(a.classification.metrics.ratingCount.value,0);
  assert.equal(a.classification.metrics.messageCount.value,7);
  const cats=a.classification.categories.map(c=>c.id);
  assert.ok(['dragon','fantasy','vampire','fairy'].every(c=>cats.includes(c)));
  assert.ok(!cats.includes('werewolf')&&!cats.includes('demon'));
  assert.doesNotMatch(JSON.stringify(j),/SECRET|private wolf/);
  assert.equal(j.results[1].classification??null,null);
  assert.equal(j.results[1].metadata?.name.value??null,null);
  const readCount=h.reads.length;await h.get('/metadata?ids='+ID);assert.equal(h.reads.length,readCount);
  assert.equal((await h.get('/metadata?ids='+Array.from({length:21},(_,i)=>i.toString(16).padStart(8,'0')+'-aaaa-4aaa-8aaa-aaaaaaaaaaaa').join(','))).status,400);
});
test('existing reference v1 retains exact response fields in both cache orders',async()=>{
  const h=await harness({[key(ID)]:records({name:'Dragon',visibility:'public'})});
  const expected=['schemaVersion','contract','resource','result','servedAt','metadata','metrics','availability','archive','associations','history','coverage'].sort();
  const ref1=await (await h.reference(ID)).json();assert.deepEqual(Object.keys(ref1).sort(),expected);
  const bulk=(await (await h.get('/metadata?ids='+ID)).json()).results[0];assert.ok(bulk.classification);
  const ref2=await (await h.reference(ID)).json();assert.deepEqual(Object.keys(ref2).sort(),expected);
  assert.equal(h.reads.length,2);
});
test('definition visible content is classified, never returned verbatim',async()=>{
  const h=await harness({[key(ID)]:records({name:'Name',visibility:'public',definition_visible:true,personality:'SECRET werewolf',scenario:'SECRET demon'},'character-api')});
  const a=(await (await h.get('/metadata?ids='+ID)).json()).results[0];
  assert.deepEqual(a.classification.categories.map(c=>c.id),['werewolf','demon']);
  assert.doesNotMatch(JSON.stringify(a),/SECRET/);
});
test('bounded candidate page and snapshot checks',async()=>{
  const shard=PREFIX+bucket('tag:fantasy')+'.json';
  const h=await harness({[PREFIX+'manifest.json']:manifest,[shard]:{schemaVersion:1,contract:manifest.contract,snapshot:AT,facets:{'tag:fantasy':{matchedIndexed:2,pools:{relevant:[ID,ID2],recent:[ID], 'lesser-known':[ID2]}}}}});
  assert.equal((await h.get('/candidates?kind=tag&key=fantasy&limit=51')).status,400);
  assert.equal((await h.get('/candidates?kind=tag&key=fantasy&offset=1')).status,400);
  assert.equal(h.reads.length,0);
  const a=await (await h.get('/candidates?kind=tag&key=Fantasy&limit=1')).json();
  assert.deepEqual(a.ids,[ID]);assert.equal(a.nextOffset,1);assert.equal(a.currentVerified,'unknown');
  const b=await (await h.get('/candidates?kind=tag&key=Fantasy&limit=1&offset=1&snapshot='+encodeURIComponent(AT))).json();
  assert.deepEqual(b.ids,[ID2]);assert.equal(b.nextOffset,null);assert.deepEqual(h.reads,[PREFIX+'manifest.json',shard]);
  assert.equal((await h.get('/candidates?kind=tag&key=fantasy&snapshot=2026-12-17T00%3A00%3A00Z')).status,409);
  assert.equal((await h.get('/metadata?ids='+ID,{method:'POST'})).status,405);
});
test('creator portfolio is scoped to trusted matching creator and returns partial stats',async()=>{
  const h=await harness({['indexes/creators/'+bucket('creator',255)+'.json']:{schemaVersion:3,generatedAt:AT,creators:{creator:{bots:{
    [ID]:{status:'public',recommendationPublic:{schemaVersion:1,creator:'Creator',observedAt:AT,messages:0}},
    [ID2]:{status:'public',recommendationPublic:{schemaVersion:1,creator:'Not creator',observedAt:AT,messages:123}}
  }}}}});
  const a=await (await h.get('/candidates?kind=creator&key=Creator&pool=lesser-known')).json();
  assert.deepEqual(a.ids,[ID]);assert.equal(a.creatorStats.eligiblePublicRows,1);assert.equal(a.creatorStats.sumObservedMessages,0);assert.equal(h.reads.length,1);
});
test('missing candidate publication is explicit, not an empty complete corpus',async()=>{
  const h=await harness({});
  const m=await (await h.get('/manifest')).json();assert.equal(m.candidateIndex.status,'temporarily-unavailable');
  assert.equal((await h.get('/candidates?kind=all&key=all')).status,503);
  assert.equal((await h.get('/vocabulary')).status,302);
});
test('timestamps distinguish activity, archive detection, absence and historical attachments',async()=>{
  const book='cccccccc-cccc-4ccc-8ccc-cccccccccccc';
  const bot=records({name:'Dragon',created_at:'2026-01-01T00:00:00Z',updated_at:AT,lorebooks:[{lorebook_id:book}],has_lorebooks:true});
  bot.publicContentChange={method:'same-source-public-snapshot',source:'typesense',at:'2026-12-17T00:00:00Z',previousObservedAt:'2026-12-16T00:00:00Z',fields:['title']};
  const h=await harness({[key(ID)]:bot,'indexes/lorebooks.json':{schemaVersion:1,generatedAt:AT,lorebooks:[{id:book,status:'public',lastSeenAt:AT,updatedAt:'2026-12-16T00:00:00Z',publicContentChangedAt:'2026-12-15T00:00:00Z'}]}});
  const a=(await (await h.get('/timestamps?ids='+ID)).json()).results[0].timestamps;
  assert.equal(a.contract,'archive-entity-timestamps-v1');
  assert.equal(a.nativeCreatedAt.value,'2026-01-01T00:00:00.000Z');
  assert.equal(a.nativePublishedAt.value,null);
  assert.equal(a.nativeUpdatedAt.value,'2026-12-18T00:00:00.000Z');
  assert.equal(a.archiveLastContentChangeAt.value,'2026-12-17T00:00:00.000Z');
  assert.equal(a.latestAttachedLorebookUpdateAt.value,'2026-12-16T00:00:00.000Z');
  assert.equal(a.latestAttachedLorebookContentChangeAt.value,'2026-12-15T00:00:00.000Z');
  assert.equal(a.effectiveUpdatedAt.value,null);
  assert.equal(a.effectiveUpdatedAtLowerBound.value,a.nativeUpdatedAt.value);
  assert.equal(a.attachments.complete,false);
  const before=h.reads.length;await h.get('/metadata?ids='+ID);assert.equal(h.reads.length,before);
  const g=(await (await h.get('/timestamps?type=groupChat&ids='+ID)).json()).results[0];assert.equal(g.result,'no-public-evidence');
});
test('explicit no attachments permits observed direct effective update but metrics never count as edit',async()=>{
  const r=records({name:'Name',updatedAt:AT,has_lorebooks:false,lorebooks:[]});
  r.fieldHistory=[{at:AT,source:'typesense',path:'num_messages',kind:'value',from:1,to:2}];
  const h=await harness({[key(ID)]:r});
  const t=(await (await h.get('/timestamps?ids='+ID)).json()).results[0].timestamps;
  assert.equal(t.attachments.complete,true);assert.equal(t.effectiveUpdatedAt.value,t.nativeUpdatedAt.value);
  assert.equal(t.archiveLastContentChangeAt.value,null);
  assert.equal(t.effectiveContentChangeAt.value,null);
  assert.equal(h.reads.length,1);
});
test('expanded strict fandom uses exact facet, scoped date range and snapshot pagination',async()=>{
  const p='indexes/recommendations/expanded/v1/',facet='fandom:harry-potter';
  const m={schemaVersion:1,contract:'archive-expanded-candidates-v1',snapshot:AT,shards:64,poolLimit:600,kinds:["fandom"],pools:["relevant","recently-created"],datePools:{"recently-created":"createdAt"},coverage:{eligiblePublicRows:2}};
  const h=await harness({[p+'manifest.json']:m,[p+bucket(facet)+'.json']:{contract:m.contract,schemaVersion:1,snapshot:AT,facets:{[facet]:{matchedIndexed:2,pools:{'recently-created':[[ID,AT],[ID2,'2026-01-01T00:00:00Z']]}}}}});
  assert.equal((await h.get('/expanded-candidates?kind=fandom&key=harry-potter&from=2026-01-01')).status,400);
  const a=await (await h.get('/expanded-candidates?kind=fandom&key=harry-potter&pool=recently-created&from=2026-12-01&to=2026-12-20')).json();
  assert.deepEqual(a.ids,[ID]);assert.equal(a.dateField,'createdAt');assert.equal(a.coverage.rangeScope,'sample-only');
  assert.equal((await h.get('/expanded-candidates?kind=fandom&key=harry-potter&pool=recently-effective-changed')).status,400);
  assert.equal((await h.get('/expanded-candidates?kind=fandom&key=harry-potter&offset=1')).status,400);
  assert.equal((await h.get('/expanded-candidates?kind=fandom&key=harry-potter&snapshot=2026-12-17T00:00:00Z')).status,409);
});
test('expanded creator pools honor manifest and historical partial effective bounds',async()=>{
  const path='indexes/recommendations/expanded/v1/manifest.json';
  const m={schemaVersion:1,contract:'archive-expanded-candidates-v1',snapshot:AT,shards:64,poolLimit:600,kinds:['creator'],
    pools:['recently-effective-changed','recently-effective-changed-lower-bound'],datePools:{'recently-effective-changed':'effectiveContentChangeAt','recently-effective-changed-lower-bound':'effectiveContentChangeAtLowerBound'},coverage:{}};
  const p={schemaVersion:1,source:'typesense',creator:'Creator',observedAt:AT};
  const h=await harness({[path]:m,['indexes/creators/'+bucket('creator',255)+'.json']:{schemaVersion:3,generatedAt:AT,creators:{creator:{bots:{
    [ID]:{status:'public',recommendationPublic:{...p,attachmentEvidence:{coverage:'partial-historical',publicChangeBound:AT}}},
    [ID2]:{status:'public',recommendationPublic:{...p,attachmentEvidence:{coverage:'explicit-none-observed'},contentChangedAt:'2026-12-17T00:00:00Z'}}
  }}}}});
  const a=await (await h.get('/expanded-candidates?kind=creator&key=Creator&pool=recently-effective-changed')).json();
  assert.deepEqual(a.ids,[ID2]);
  const b=await (await h.get('/expanded-candidates?kind=creator&key=Creator&pool=recently-effective-changed-lower-bound&limit=1')).json();
  assert.deepEqual(b.ids,[ID]);assert.equal(b.nextOffset,1);
  const c=await (await h.get('/expanded-candidates?kind=creator&key=Creator&pool=recently-effective-changed-lower-bound&limit=1&offset=1&snapshot='+AT)).json();
  assert.deepEqual(c.ids,[ID2]);assert.equal(c.nextOffset,null);
});

test('native integer dates, typed public group timestamp lookup, and exact reference compatibility',async()=>{
  const created=Date.parse('2026-01-01T00:00:00Z'),updated=Date.parse(AT);
  const chatbot=records({name:'Bot',type:'STANDARD',createdAt:created,updatedAt:updated});
  const group=records({type:'META',visibility:'public',name:'Unexported group',createdAt:created,updatedAt:updated,has_lorebooks:false,lorebooks:[]},'typesense','public',ID2);
  const h=await harness({[key(ID)]:chatbot,[key(ID2)]:group});
  const a=(await (await h.get('/metadata?ids='+ID)).json()).results[0];
  assert.equal(a.timestamps.nativeCreatedAt.value,new Date(created).toISOString());
  assert.equal(a.timestamps.nativeUpdatedAt.value,new Date(updated).toISOString());
  assert.equal(a.metadata.createdAt.value,new Date(created).toISOString());
  const b=(await (await h.get('/timestamps?type=groupChat&ids='+ID2)).json()).results[0];
  assert.equal(b.result,'found');assert.equal(b.timestamps.resource.creationType,'groupChat');
  assert.equal(b.timestamps.effectiveUpdatedAt.value,new Date(updated).toISOString());assert.doesNotMatch(JSON.stringify(b),/Unexported group/);
  const ordinary=(await (await h.get('/metadata?ids='+ID2)).json()).results[0];assert.equal(ordinary.result,'no-public-evidence');
  const manifest=(await (await h.get('/manifest')).json());
  assert.equal(manifest.timestampCapabilities.groupCatalogIndexed,false);
});
test('private group snapshots are not timestamp evidence and numeric seconds are not guessed',async()=>{
  const h=await harness({[key(ID)]:records({type:'META',visibility:'private',createdAt:Date.parse(AT)}),
    [key(ID2)]:records({name:'Bot',createdAt:1760000000,updatedAt:'1760000000000'},'typesense','public',ID2)});
  const a=(await (await h.get('/timestamps?type=groupChat&ids='+ID)).json()).results[0];assert.equal(a.result,'no-public-evidence');assert.equal(a.timestamps.nativeCreatedAt.value,null);
  const b=(await (await h.get('/timestamps?ids='+ID2)).json()).results[0];assert.equal(b.timestamps.nativeCreatedAt.value,null);assert.equal(b.timestamps.nativeUpdatedAt.value,null);
});
test('shared public Lorebook lookup and conditional refresh, no private book timestamps',async()=>{
  const book='cccccccc-cccc-4ccc-8ccc-cccccccccccc',hidden='dddddddd-dddd-4ddd-8ddd-dddddddddddd';
  const make=id=>records({name:'Bot',lorebooks:[book,book,hidden]},'typesense','public',id);
  const h=await harness({[key(ID)]:make(ID),[key(ID2)]:make(ID2),
    'indexes/lorebooks.json':{schemaVersion:1,generatedAt:AT,lorebooks:[{id:book,status:'public',updatedAt:Date.parse(AT),lastSeenAt:AT},{id:hidden,status:'not-public',updatedAt:Date.parse(AT)}]}});
  const path='/timestamps?ids='+ID+','+ID2;
  const response=await h.get(path),data=await response.json(),etag=response.headers.get('ETag');
  assert.ok(etag);assert.equal(data.complete,true);
  for(const r of data.results){assert.equal(r.timestamps.attachments.publicResolvedCount,1);assert.equal(r.timestamps.attachments.unresolvedCount,1);assert.equal(r.timestamps.latestAttachedLorebookUpdateAt.value,new Date(AT).toISOString());}
  assert.equal(h.reads.filter(x=>x==='indexes/lorebooks.json').length,1);
  const conditional=await h.get(path,{headers:{'If-None-Match':etag}});assert.equal(conditional.status,304);
  assert.equal(h.reads.length,3);
  const privateBook=(await (await h.get('/timestamps?type=lorebook&ids='+hidden)).json()).results[0];assert.equal(privateBook.result,'no-public-evidence');
  const publicBook=(await (await h.get('/timestamps?type=lorebook&ids='+book)).json()).results[0];assert.equal(publicBook.timestamps.nativeUpdatedAt.value,new Date(AT).toISOString());
  assert.equal(h.reads.length,3);
});
test('missing attachment catalog retries are coalesced and incomplete responses have no ETag',async()=>{
  const book='cccccccc-cccc-4ccc-8ccc-cccccccccccc';
  const group=records({name:'Bot',lorebooks:[book]});
  const h=await harness({[key(ID)]:group,[key(ID2)]:records({name:'Other',lorebooks:[book]},'typesense','public',ID2)});
  const res=await h.get('/timestamps?ids='+ID+','+ID2),data=await res.json();
  assert.equal(data.complete,false);assert.equal(res.headers.get('ETag'),null);
  assert.equal(h.reads.filter(x=>x==='indexes/lorebooks.json').length,1);
  assert.equal(data.results[0].timestamps.attachments.lookupState,'temporarily-unavailable');
});
test('topic candidate hashes resolve exact lexical terms and support date pools',async()=>{
  const digest=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode('ichigo kurosaki'))),v=>v.toString(16).padStart(2,'0')).join('').slice(0,16);
  const p='indexes/recommendations/expanded/v1/',facet='topic:'+digest;
  const m={schemaVersion:1,contract:'archive-expanded-candidates-v1',snapshot:AT,shards:64,poolLimit:600,kinds:['topic'],pools:['recently-created'],datePools:{'recently-created':'createdAt'},coverage:{}};
  const h=await harness({[p+'manifest.json']:m,[p+bucket(facet)+'.json']:{contract:m.contract,schemaVersion:1,snapshot:AT,facets:{[facet]:{matchedIndexed:1,pools:{'recently-created':[[ID,AT]]}}}}});
  const a=await (await h.get('/expanded-candidates?kind=topic&key=Ichigo%20Kurosaki&pool=recently-created')).json();
  assert.deepEqual(a.ids,[ID]);assert.equal(a.key,'ichigo kurosaki');
});

test('saved native date evidence preserves original observation date through partial source replacement',async()=>{
  const r=records({name:'Bot'});
  r.publicNativeDates={createdAt:{value:'2026-01-01T00:00:00Z',source:'typesense',observedAt:'2026-12-17T00:00:00Z',nativeField:'createdAt',entityType:'chatbot'}};
  const h=await harness({[key(ID)]:r});
  const a=(await (await h.get('/metadata?ids='+ID)).json()).results[0];
  assert.equal(a.timestamps.nativeCreatedAt.value,'2026-01-01T00:00:00.000Z');
  assert.equal(a.timestamps.nativeCreatedAt.observedAt,'2026-12-17T00:00:00.000Z');
  assert.equal(a.metadata.createdAt.value,a.timestamps.nativeCreatedAt.value);
});

test('content matching per field, title phrases, observed definition metrics and visibility',async()=>{
  const h=await harness({[key(ID)]:records({title:'The Crimson Detective',visibility:'public',greeting:'A childhood friend arrives',scenario:'Arranged marriage',personality:'Shy and loyal',definition_visible:true,definition_size_category:'medium',token_count:420,image_generation_enabled:true},'character-api'),
    [key(ID2)]:records({visibility:'public',definition_visible:false,personality:'Shy',scenario:'Arranged marriage',definition_size_category:'low',token_count:'420'},'character-api','public',ID2)});
  const j=await (await h.get('/metadata?ids='+ID+','+ID2)).json();
  const a=j.results[0].classification.contentMatching,b=j.results[1].classification.contentMatching;
  assert.ok(a.fields.greeting.themes.includes('childhood-friends'));
  assert.ok(a.fields.scenario.themes.includes('arranged-marriage'));
  assert.deepEqual(a.fields.personality.themes,['loyal','shy']);
  assert.ok(a.titlePhrases.includes('crimson detective'));assert.ok(!a.titleKeywords.includes('the'));
  assert.equal(a.definitionSizeCategory.value,'medium');assert.equal(a.tokenCount.value,420);
  assert.equal(a.imageGeneration.value,true);assert.equal(a.imageGeneration.rankingSignal,false);
  assert.equal(b.fields.personality.state,'not-publicly-visible');assert.deepEqual(b.fields.scenario.themes,[]);
  assert.equal(b.tokenCount.value,null);assert.equal(b.definitionSizeCategory.value,'low');
});
test('expanded public filters apply before pagination; unknown evidence fails closed',async()=>{
  const prefix='indexes/recommendations/expanded/v1/',facet='all:all';
  const m={schemaVersion:1,contract:'archive-expanded-candidates-v1',snapshot:AT,shards:64,poolLimit:600,kinds:['all'],pools:['relevant'],datePools:{},coverage:{},contentMatching:{version:1,filters:{tagVocabulary:['fantasy','drama','romantic'],definitionSizesAvailable:['small','medium']}}};
  const shard=prefix+bucket(facet)+'.json';
  const h=await harness({[prefix+'manifest.json']:m,[shard]:{schemaVersion:1,contract:m.contract,snapshot:AT,facets:{[facet]:{matchedIndexed:2,pools:{relevant:[[ID,null],[ID2,null]]}}},filterMeta:{[ID]:[['fantasy','drama'],'medium']}}});
  const query='/expanded-candidates?kind=all&key=all';
  const a=await (await h.get(query+'&includeTags=Fantasy,Drama&excludeTags=Romantic&definitionSizes=medium')).json();
  assert.deepEqual(a.ids,[ID]);assert.equal(a.poolSize,1);
  assert.deepEqual((await (await h.get(query+'&excludeTags=romantic')).json()).ids,[ID]);
  assert.deepEqual((await (await h.get(query)).json()).ids,[ID,ID2]);
  assert.equal((await h.get(query+'&includeTags=fantasy&excludeTags=fantasy')).status,400);
  assert.equal((await h.get(query+'&definitionSizes=unknown')).status,400);
  assert.deepEqual(h.reads,[prefix+'manifest.json',shard]);
});
