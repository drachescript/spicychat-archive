import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
const source=readFileSync(new URL('../worker/src/index.js',import.meta.url),'utf8');
const {evaluateSubmissionQuota,submissionQuotaStatus,parseUploadQuotaAnalytics,default:worker}=await import('data:text/javascript;base64,'+Buffer.from(source).toString('base64'));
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
      assert.match(url,/raw\.githubusercontent\.com\/drachescript\/spicychat-archive\/main\/data\/(?:r2-submission-usage|r2-usage)\.json$/);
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

test('uses freshest scanner snapshot and does not override explicit quota pause',async()=>{
 const old=globalThis.fetch;
 try{
  globalThis.fetch=async url=>Response.json(url.includes('r2-submission-usage')?{...good,checkedAt:'2026-12-31T19:00:00Z'}:good);
  assert.equal((await submissionQuotaStatus({},now)).source,'scanner');
  globalThis.fetch=async url=>Response.json(url.includes('r2-submission-usage')?good:{...good,checkedAt:'2026-12-31T21:45:00Z',selectedMode:'github'});
  assert.equal((await submissionQuotaStatus({R2_ANALYTICS_READ_TOKEN:'test'},now)).acceptingUploads,false);
 }finally{globalThis.fetch=old;}
});
const analytics={data:{viewer:{accounts:[{r2OperationsAdaptiveGroups:[
 {dimensions:{actionType:'PutObject'},sum:{requests:135000}},
 {dimensions:{actionType:'GetObject'},sum:{requests:600000}},
 {dimensions:{actionType:'DeleteObject'},sum:{requests:400}},
 {dimensions:{actionType:'Unknown'},sum:{requests:1}}],
 r2StorageAdaptiveGroups:[
 {dimensions:{bucketName:'a',datetime:'2026-12-31T21:40:00Z'},max:{payloadSize:6000000000,metadataSize:100}},
 {dimensions:{bucketName:'a',datetime:'2026-12-31T20:40:00Z'},max:{payloadSize:7000000000,metadataSize:100}},
 {dimensions:{bucketName:'b',datetime:'2026-12-31T21:40:00Z'},max:{payloadSize:20,metadataSize:10}}]}]}}};
test('analytics parser counts account-wide usage and rejects incomplete responses',()=>{
 assert.deepEqual(parseUploadQuotaAnalytics(analytics),{classA:135001,classB:600000,storageBytes:6000000130});
 assert.throws(()=>parseUploadQuotaAnalytics({errors:[{}]}));
 const bad=structuredClone(analytics);bad.data.viewer.accounts[0].r2StorageAdaptiveGroups=[];
 assert.throws(()=>parseUploadQuotaAnalytics(bad));
});
test('direct fallback refreshes real metrics only with verified policy and scoped credential',async()=>{
 const old=globalThis.fetch;let calls=0;
 try{
  globalThis.fetch=async(url,options)=>{
   if(url.includes('api.cloudflare.com')){calls++;assert.equal(options.headers.Authorization,'Bearer read-only');return Response.json(analytics);}
   return Response.json({...good,checkedAt:'2026-12-31T19:00:00Z'});
  };
  assert.equal((await submissionQuotaStatus({},now)).acceptingUploads,false);
  const env={R2_ANALYTICS_READ_TOKEN:'read-only',R2_ANALYTICS_ACCOUNT_ID:'test'};
  const result=await submissionQuotaStatus(env,now);
  assert.equal(result.acceptingUploads,true);assert.equal(result.source,'cloudflare-analytics');
  await submissionQuotaStatus(env,now);assert.equal(calls,1);
 }finally{globalThis.fetch=old;}
});
