"""Lossless, versioned, opt-in Lorebook snapshot encoding.

Readers accept old records and the explicit new representation. The production
writer intentionally still emits legacy records. No network or migration here.
"""
from copy import deepcopy
import gzip
import json

ENCODING="archive-lorebook-snapshot-table-v1"
MARKER="archiveSnapshotEncoding"
TABLE="archiveSnapshotTable"
REF="archiveSnapshotRef"
MAX_VERSIONS=10000
MAX_EXPANDED_BYTES=64*1024*1024

def canonical(v):
    return json.dumps(v,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False)

def encode(record):
    if not isinstance(record,dict) or MARKER in record or TABLE in record:
        raise ValueError("Invalid legacy record or reserved field collision")
    versions=record.get("versions")
    if not isinstance(versions,list) or not versions or len(versions)>MAX_VERSIONS:
        raise ValueError("No eligible version history or version limit exceeded")
    table=[];lookup={};rows=[]
    for v in versions:
        if not isinstance(v,dict) or REF in v or "snapshot" not in v:
            raise ValueError("Unsupported version row")
        raw=canonical(v["snapshot"])
        if raw not in lookup:
            lookup[raw]=len(table)
            table.append(deepcopy(v["snapshot"]))
        rows.append({**{k:deepcopy(x) for k,x in v.items() if k!="snapshot"},REF:lookup[raw]})
    packed={**deepcopy(record),MARKER:ENCODING,TABLE:table,"versions":rows}
    if canonical(decode(packed))!=canonical(record):
        raise ValueError("Snapshot roundtrip mismatch")
    return packed

def decode(record):
    if not isinstance(record,dict):raise ValueError("Invalid Lorebook record")
    if MARKER not in record:
        if TABLE in record:raise ValueError("Unmarked snapshot table")
        return record
    if record[MARKER]!=ENCODING:raise ValueError("Unknown snapshot encoding")
    table,rows=record.get(TABLE),record.get("versions")
    if not isinstance(table,list) or not isinstance(rows,list) or not 0<len(table)<=len(rows)<=MAX_VERSIONS:
        raise ValueError("Invalid snapshot table")
    sizes=[len(canonical(x).encode("utf-8")) for x in table]
    total=len(canonical({k:v for k,v in record.items() if k not in (TABLE,"versions")}).encode("utf-8"))
    used=set()
    for v in rows:
        if not isinstance(v,dict) or "snapshot" in v or type(v.get(REF)) is not int or not 0<=v[REF]<len(table):
            raise ValueError("Invalid snapshot reference")
        used.add(v[REF]);total+=sizes[v[REF]]+len(canonical(v).encode("utf-8"))+32
        if total>MAX_EXPANDED_BYTES:raise ValueError("Expanded snapshot byte limit exceeded")
    if len(used)!=len(table):raise ValueError("Unused snapshot table entries")
    out={k:deepcopy(v) for k,v in record.items() if k not in (MARKER,TABLE,"versions")}
    out["versions"]=[{**{k:deepcopy(x) for k,x in v.items() if k!=REF},"snapshot":deepcopy(table[v[REF]])} for v in rows]
    return out

def gzip_size(record):
    return len(gzip.compress(canonical(record).encode("utf-8"),compresslevel=6,mtime=0))

def candidate(record):
    """Return a compact candidate only when it actually saves compressed bytes."""
    encoded=encode(record)
    return encoded if gzip_size(encoded)<gzip_size(record) else record
