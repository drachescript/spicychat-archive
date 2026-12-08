import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import zlib from "node:zlib";
import {CONTRACT,companionReports,renderCompanionReport,mountCompanionResearch} from "../assets/web-api-companions.js";
const files=["inspector-v028-aggregate-expectations.json.gz.b64","inspector-v029-duration-expectations.json.gz.b64","inspector-v028-final-header-expectations.json.gz.b64"];
const originals=files.flatMap(file=>JSON.parse(zlib.gunzipSync(Buffer.from(fs.readFileSync(new URL("./fixtures/"+file,import.meta.url),"utf8").trim(),"base64"))).cases.map(row=>row.expectedCompanion));
const final=doc=>({...structuredClone(doc),contract:CONTRACT,contractStatus:"finalized"});
test("all 21 reviewed fixture candidates render independently",()=>{
  assert.equal(originals.length,21);
  for(const original of originals){
    const doc=final(original),before=structuredClone(doc);
    assert.equal(companionReports({apiVersionResearchCompanions:[doc]}).length,1);
    const html=renderCompanionReport(doc);
    for(const label of ["Header quality","Request / API pairing","API version observations","Response duration distributions","HTTP status distributions","Evidence coverage and producer provenance"])assert.ok(html.includes(label),label);
    assert.ok(html.includes("including failures"));
    assert.ok(html.includes("Pooled durations are descriptive only"));
    assert.ok(!html.includes("NaN")&&!html.includes("Infinity")&&!html.includes("undefined"));
    assert.deepEqual(doc,before);
    assert.deepEqual(companionReports({apiVersionResearchCompanions:[original]}),[]);
  }
});
test("optional, old or malformed collections cannot become evidence",()=>{
  for(const catalog of [{},{apiVersionObservations:originals},{apiVersionResearchCompanions:null},{apiVersionResearchCompanions:{}},{apiVersionResearchCompanions:[null,{},originals[0],{...final(originals[0]),schemaVersion:"1"}]}])assert.deepEqual(companionReports(catalog),[]);
  assert.match(renderCompanionReport({}),/No eligible finalized companion report/);
});
test("reports stay separate; same observations with distinct dates are not summed",()=>{
  const a=final(originals[0]),b={...final(originals[0]),reportDate:"2099-12-31"};
  const catalog={apiVersionResearchCompanions:[a,b],currentObservedVersion:"1.2.3",apiVersionObservations:[{producerVersion:null}]};
  const before=structuredClone(catalog),rows=companionReports(catalog);
  assert.equal(rows.length,2);assert.equal(rows[0],b);assert.equal(rows[1],a);assert.deepEqual(catalog,before);
});
test("zero samples, unknown producer, hostile fields and percentages are safe",()=>{
  const doc=final(originals.find(v=>v.coverage.eligibleResponses===0)??originals[0]);
  doc.producerVersion=null;doc.exporterVersion='<img src=x onerror=alert(1)>';
  doc.reportDate="<script>";doc.observedFrom="<svg>";doc.versionPairs.push({requestAppVersion:"<script>",responseApiVersion:"1.2.3",responseCount:1});
  doc.overall.httpStatusCounts["<script>"]=1;doc.coverage.producerVersionCounts["<script>"]=1;
  const html=renderCompanionReport(doc);
  assert.ok(html.includes("Unknown"));assert.ok(!html.includes("<script>")&&!html.includes("<img")&&!html.includes("<svg")&&!html.includes("NaN"));
});
test("mount only renders selected report and preserves an empty state",()=>{
  const nodes={choice:{value:"0",addEventListener(type,fn){this.change=fn;}},detail:{innerHTML:""}};
  const root={children:[],ownerDocument:{createElement(){return {innerHTML:"",querySelector(s){return s==="#api-companion-choice"?nodes.choice:nodes.detail;}};}},append(x){this.children.push(x);}};
  mountCompanionResearch(root,{});assert.match(root.children[0].innerHTML,/No reviewed finalized companion reports/);
  const first={...final(originals[0]),reportDate:"2026-12-10"},second={...final(originals[1]),reportDate:"2026-12-09"};
  mountCompanionResearch(root,{apiVersionResearchCompanions:[first,second]});
  assert.match(nodes.detail.innerHTML,/Report date: 2026-12-10/);
  nodes.choice.value="1";nodes.choice.change();assert.match(nodes.detail.innerHTML,/Report date: 2026-12-09/);
  assert.doesNotMatch(nodes.detail.innerHTML,/Report date: 2026-12-10/);
});
