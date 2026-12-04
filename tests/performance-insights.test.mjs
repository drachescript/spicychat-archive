import test from 'node:test';import assert from 'node:assert/strict';
import {milestones,editComparisons,concentration,freshness,botCohort,classificationMarkup} from '../assets/performance-insights.js';
const at=n=>new Date(Date.UTC(2026,11,n)).toISOString();
const row=(n,v)=>({at:at(n),value:v,source:'typesense',field:'num_messages'});
test('milestones do not invent crossing times; concentration preserves zero',()=>{
 const m=milestones([row(1,150),row(2,1500)],[100,1000,10000]);
 assert.equal(m[0].alreadyReached,true);assert.equal(m[1].previousBelow,at(1));assert.equal(m.length,2);
 assert.equal(concentration([{status:'public',messages:0},{status:'deleted',messages:10},{status:'unknown',messages:100}]).top1,1);
 assert.equal(concentration([{status:'public',messages:0}]).top1,null);
 assert.equal(freshness(at(1),Date.parse(at(2))),'1 day old');
});
test('edit comparison needs real endpoints and excludes neighboring changes',()=>{
 const rows=[row(1,0),row(3,20),row(5,30),row(7,70)];
 const e={source:'typesense',path:'greeting',kind:'changed',at:at(4),from:'a',to:'b'};
 const record={fieldHistory:[e]};
 assert.equal(editComparisons(record,rows)[0].before,10);assert.equal(editComparisons(record,rows)[0].after,20);
 assert.deepEqual(editComparisons({fieldHistory:[e,{...e,at:at(5)}]},rows),[]);
 assert.deepEqual(editComparisons(record,[rows[0],rows[3]]),[]);
});
test('peer cohort requires native creation from the dated metric snapshot',()=>{
 const r={status:{current:'public'},current:{typesense:{num_messages:10,createdAt:at(1),definition_size_category:'small'}},sources:{typesense:{lastSeenAt:at(3)}}};
 assert.equal(botCohort(r,[row(3,10)]).band,'0-7d');
 assert.equal(botCohort({...r,current:{typesense:{num_messages:10}},firstSeenAt:at(1)},[row(3,10)]),null);
});

test('classification denominators and absent coverage',()=>{
 const r={coverage:{byCreationType:{chatbot:100}},counts:{'classification/records':10,'classification/wlw/nativeTagOnly':2,'classification/wlw/textLabelOnly':1,'classification/wlw/both':1}};
 const html=classificationMarkup(r);assert.match(html,/10 \/ 100/);assert.match(html,/40%/);assert.match(classificationMarkup({}),/unavailable/);
});
test('historical edit window ignores future edit evidence and rejects counter reversals',()=>{
 const edit={source:'typesense',path:'greeting',kind:'changed',at:at(4),from:'a',to:'b'};
 const rows=[row(1,0),row(3,20),row(5,30),row(7,70)];
 const record={fieldHistory:[edit,{...edit,at:at(9)}]};
 assert.equal(editComparisons(record,rows,7,at(7)).length,1);
 assert.equal(editComparisons(record,[row(1,0),row(2,40),row(3,20),row(5,30),row(7,70)],7,at(7)).length,0);
});
