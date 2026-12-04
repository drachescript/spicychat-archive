import test from "node:test";
import assert from "node:assert/strict";
import {publicMetricPoints,metricWindow,metricSummary,metricCsv,indexedPortfolio} from "../assets/bot-metric-history.js";
const t1="2026-12-01T00:00:00Z",t2="2026-12-03T00:00:00Z",t3="2026-12-04T00:00:00Z";
const base={id:"test",status:{current:"public"},availabilityHistory:[{status:"public",source:"typesense",from:t1}],metrics:{latest:{num_messages:99999},history:[
  {at:t1,source:"typesense",num_messages:0,rating_score:0},{at:t2,source:"typesense",num_messages:10,rating_count:2},
  {at:t2,source:"typesense:popular",num_messages:50},
  {at:t1,source:"character-api",num_messages:9999},
  {at:t3,source:"qol-bot-status-import",num_messages:9999},
  {at:t3,source:"typesense",rating_score:"90",num_messages:-1}
]},current:{typesense:{num_messages:7}, "character-api":{visibility:"public",num_messages:12}},sources:{typesense:{lastSeenAt:t3},"character-api":{lastSeenAt:t3}}};
test("zero, explicit public detail, source separation, snapshot cutoff",()=>{
 const points=publicMetricPoints(base),rows=metricWindow(points,"num_messages","typesense");
 assert.deepEqual(rows.map(p=>p.value),[0,10,7]);assert.equal(metricSummary(rows).delta,7);
 assert.equal(metricSummary(metricWindow(points,"num_messages","typesense",1)).delta,-3);
 assert.deepEqual(metricWindow(points,"num_messages","character-api").map(p=>p.value),[12]);
 assert.equal(metricSummary(metricWindow(points,"num_messages","typesense:popular")).delta,null);
 assert.deepEqual(metricWindow(publicMetricPoints(base,t2),"num_messages","typesense").map(p=>p.value),[0,10]);
 assert.deepEqual(publicMetricPoints(base,"invalid"),[]);
 assert.doesNotMatch(metricCsv(points),/9999|qol-bot-status-import/);
 assert.equal(metricWindow(points,"rating_score","typesense")[0].value,0);
});
test("reject unverified/private records and absent public proof",()=>{
 for(const r of [{...base,status:{current:"unverified-import"}},{...base,status:{current:"private"}},{...base,availabilityHistory:[]}])assert.deepEqual(publicMetricPoints(r),[]);
 const r={...base,current:{...base.current,"character-api":{num_messages:12}}};
 assert.equal(metricWindow(publicMetricPoints(r),"num_messages","character-api").length,0);
});
test("conflicting source/time/field fails closed; duplicates collapse",()=>{
 const r=structuredClone(base);
 r.metrics.history.push({at:t1,source:"typesense",num_messages:0},{at:t2,source:"typesense",num_messages:99});
 assert.deepEqual(metricWindow(publicMetricPoints(r),"num_messages","typesense").map(p=>p.value),[0,7]);
});
test("portfolio coverage excludes unknown and imported statuses; distinguishes zero",()=>{
 assert.deepEqual(indexedPortfolio([{status:"public",messages:0,rating:0},{status:"deleted",messages:10},{status:"public",messages:null},{status:"unknown",messages:99},{status:"unverified-import",messages:123}]),{eligible:3,knownMessages:2,missingMessages:1,medianMessages:5,knownRawRatings:1});
});
