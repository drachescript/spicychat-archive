import {test} from 'node:test';
import assert from 'node:assert/strict';
import {lorebookDownload,rulebookDownload,rulebookListingDownload} from '../assets/public-book-downloads.js';
test('large archived public Lorebook exports every entry without truncation',()=>{
  const entries=Array.from({length:4100},(_,i)=>({id:String(i),name:'Entry '+i,keywords:['x'],content:'Text',activationDuration:3,privateValue:'never'}));
  const result=lorebookDownload({status:{current:'not-public'},detailObservedAt:'2026-12-01',detail:{name:'Book',visibility:'public',num_entries:4100,entries}},'book');
  assert.equal(result.entries.length,4100);
  assert.equal(result.entries[4099].id,'4099');
  assert.equal(result.entries[0].activationDuration,3);
  assert.equal(result.archive.coverage,'count-matches');
  assert.ok(!JSON.stringify(result).includes('privateValue'));
});
test('missing detail, historical fallback and partial coverage are explicit',()=>{
  assert.equal(lorebookDownload({listing:{name:'Only listing'}},'id'),null);
  assert.equal(lorebookDownload({detail:{visibility:'private',entries:[]}},'id'),null);
  const result=lorebookDownload({versions:[{at:'earlier',snapshot:{visibility:'public',num_entries:10,entries:[{content:'saved'}]}}]},'id');
  assert.equal(result.archive.capturedAt,'earlier');assert.equal(result.archive.coverage,'partial-or-mismatch');
});
test('rulebooks export shared native draft or labeled public listing only',()=>{
  assert.equal(rulebookDownload({publicDefinition:{visibility:'private',format:'rulebook/v1-draft',meters:[]}}),null);
  const draft={format:'rulebook/v1-draft',visibility:'shared',meters:[{raises:['condition']}]};
  assert.deepEqual(rulebookDownload({publicDefinition:draft}),draft);
  assert.deepEqual(rulebookListingDownload({name:'Listing',privateRules:['secret']},'id'),{format:'archive-public-rulebook-listing-v1',id:'id',contentSaved:false,name:'Listing'});
});

test('explicitly nonpublic entry text cannot be exported',()=>{
 const result=lorebookDownload({detail:{visibility:'public',num_entries:4,entries:[{content:'allowed'}, {visibility:'private',content:'hidden-private'}, {hidden:true,content:'hidden-flag'}, {visibility:'unlisted',content:'unlisted-entry'}]}},'id');
 assert.equal(result.entries.length,1);
 assert.equal(result.archive.coverage,'partial-or-mismatch');
 assert.equal(result.archive.fullContentVerified,false);
 assert.ok(!JSON.stringify(result).includes('hidden-private'));
});
