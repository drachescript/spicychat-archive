import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
const source=readFileSync(new URL('../worker/src/index.js',import.meta.url),'utf8');
const {evaluateSubmissionQuota,default:worker}=await import('data:text/javascript;base64,'+Buffer.from(source).toString('base64'));
const now=Date.parse('2026-12-31T22:00:00Z');
const good={schemaVersion:1,checkedAt:'2026-12-31T21:30:00Z',monthStart:'2026-12-28T00:00:00Z',billingCycleVerified:true,billingWindowAllowed:true,selectedMode:'r2',usage:{classA:129715,classB:577137,storageBytes:6155937840},limits:{classAPause:995000,classBPause:6000000,storagePauseBytes:9400000000}};
test('fresh verified usage authorizes uploads, but not stale or future metrics',()=>{
  assert.equal(evaluateSubmissionQuota(good,now).acceptingUploads,true);
  for(const checkedAt of ['2026-12-31T19:59:59Z','2026-12-31T22:00:01Z','invalid',undefined])
    assert.equal(evaluateSubmissionQuota({...good,checkedAt},now).acceptingUploads,false);
});
test('billing, fallback, incomplete metrics and all cutoff boundaries fail closed',()=>{
  for(const bad of [{billingWindowAllowed:false},{billingCycleVerified:false},{selectedMode:'github'},{monthStart:'2026-11-28T00:00:00Z'},{usage:undefined},{limits:undefined}])
    assert.equal(evaluateSubmissionQuota({...good,...bad},now).acceptingUploads,false);
  for(const usage of [{classA:980000},{classA:-1},{classA:'1'},{classB:6000000},{storageBytes:9400000000}])
    assert.equal(evaluateSubmissionQuota({...good,usage:{...good.usage,...usage}},now).acceptingUploads,false);
  assert.equal(evaluateSubmissionQuota({...good,usage:{...good.usage,classA:979999}},now).acceptingUploads,true);
});
test('public upload status uses dedicated snapshot and never touches R2',async()=>{
  const oldFetch=globalThis.fetch;
  try{
    globalThis.fetch=async url=>{
      assert.match(url,/raw\.githubusercontent\.com\/drachescript\/spicychat-archive\/main\/data\/r2-submission-usage\.json$/);
      return Response.json({selectedMode:'github',checkedAt:new Date().toISOString()});
    };
    const response=await worker.fetch(new Request('https://example.invalid/api/submissions/status'),{});
    assert.equal(response.status,200);
    assert.equal((await response.json()).acceptingUploads,false);
    globalThis.fetch=async()=>new Response('',{status:404});
    const unavailable=await worker.fetch(new Request('https://example.invalid/api/submissions/status'),{});
    assert.equal((await unavailable.json()).reason,'quota_snapshot_unavailable');
    const blocked=await worker.fetch(new Request('https://example.invalid/api/submissions/bot-status',{method:'POST',headers:{'X-Install-Id':'example-install-id'},body:'{}'}),{});
    assert.equal(blocked.status,503);
    assert.equal((await blocked.json()).error,'archive_writes_temporarily_paused');
  }finally{globalThis.fetch=oldFetch;}
});
