// Reader compatibility only. Production storage remains in its legacy format.
const MARKER="archiveSnapshotEncoding",TABLE="archiveSnapshotTable",REF="archiveSnapshotRef";
const LIMIT=64*1024*1024,MAX=10000;
const object=v=>v!==null&&typeof v==="object"&&!Array.isArray(v);
const has=(v,k)=>Object.hasOwn(v,k);
const size=v=>new TextEncoder().encode(JSON.stringify(v)).length;
export function decodeLorebookSnapshots(record){
  if(!object(record))throw Error("Invalid Lorebook record");
  if(!has(record,MARKER)){
    if(has(record,TABLE))throw Error("Unmarked snapshot table");
    return record;
  }
  if(record[MARKER]!=="archive-lorebook-snapshot-table-v1")throw Error("Unknown snapshot encoding");
  const table=record[TABLE],rows=record.versions;
  if(!Array.isArray(table)||!Array.isArray(rows)||!table.length||table.length>rows.length||rows.length>MAX)throw Error("Invalid snapshot table");
  const sizes=table.map(size),used=new Set();
  const rest=Object.fromEntries(Object.entries(record).filter(([k])=>![MARKER,TABLE,"versions"].includes(k)));
  let bytes=size(rest);
  for(const v of rows){
    if(!object(v)||has(v,"snapshot")||!Number.isSafeInteger(v[REF])||v[REF]<0||v[REF]>=table.length)throw Error("Invalid snapshot reference");
    used.add(v[REF]);bytes+=sizes[v[REF]]+size(v)+32;
    if(bytes>LIMIT)throw Error("Expanded snapshot byte limit exceeded");
  }
  if(used.size!==table.length)throw Error("Unused snapshot table entries");
  return {...structuredClone(rest),versions:rows.map(v=>({...structuredClone(Object.fromEntries(Object.entries(v).filter(([k])=>k!==REF))),snapshot:structuredClone(table[v[REF]])}))};
}
