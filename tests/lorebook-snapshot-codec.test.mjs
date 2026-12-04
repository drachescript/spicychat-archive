import test from 'node:test';
import assert from 'node:assert/strict';
import {decodeLorebookSnapshots} from '../assets/lorebook-snapshot-codec.js';
const make=()=>({schemaVersion:1,id:'synthetic',archiveSnapshotEncoding:'archive-lorebook-snapshot-table-v1',archiveSnapshotTable:[{entries:[{content:'世界',sortPriority:0}]},{entries:[]}],versions:[{at:'one',archiveSnapshotRef:0},{at:'two',archiveSnapshotRef:0},{at:'three',archiveSnapshotRef:1}],history:[{orderOnly:true}]});
test('preserves history, order and independent copies',()=>{
 const p=make(),d=decodeLorebookSnapshots(p);
 assert.equal(d.versions.length,3);assert.equal(d.versions[1].snapshot.entries[0].content,'世界');
 assert.deepEqual(d.history,p.history);assert.equal(d.archiveSnapshotTable,undefined);
 d.versions[0].snapshot.entries.length=0;assert.equal(d.versions[1].snapshot.entries.length,1);
 const legacy={versions:[]};assert.equal(decodeLorebookSnapshots(legacy),legacy);
});
test('rejects malformed or future encodings',()=>{
 for(const value of [true,-1,99,1.5]){
  const p=make();p.versions[0].archiveSnapshotRef=value;assert.throws(()=>decodeLorebookSnapshots(p));
 }
 const p=make();p.archiveSnapshotTable.push({});assert.throws(()=>decodeLorebookSnapshots(p));
 assert.throws(()=>decodeLorebookSnapshots({archiveSnapshotEncoding:'future'}));
});
