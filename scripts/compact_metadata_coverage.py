"""Aggregate existing public shard metadata; never expose identities or text."""
import json
from collections import Counter

def summary(payload):
    if not isinstance(payload,dict) or payload.get("schemaVersion")!=3 or not isinstance(payload.get("bots"),dict):
        raise ValueError("Invalid text-search shard")
    rows=payload["bots"]
    c=Counter()
    for row in rows.values():
        if not isinstance(row,list) or len(row)<7 or not isinstance(row[6],dict):continue
        m=row[6]
        if m.get("contract")!="archive-compact-public-metadata-v1" or m.get("historical") is not True or m.get("currentVerified")!="unknown" or not isinstance(m.get("fields"),dict):continue
        c["compactRows"]+=1
        for field in ("name","title","tags"):
            if isinstance(m["fields"].get(field),dict) and m["fields"][field].get("observedAt") and m["fields"][field].get("nativeSource"):
                c[field+"Rows"]+=1
        if m.get("history"):c["historyRows"]+=1
    return {"generatedAt":payload.get("generatedAt"),"rows":len(rows),
            **{k:c[k] for k in ("compactRows","nameRows","titleRows","tagsRows","historyRows")}}

def measure_for_publish(payload):
    return {**summary(payload),"decodedBytes":len(json.dumps(payload,ensure_ascii=False,separators=(",",":")).encode("utf-8"))}

def manifest_coverage(previous,measured,counts):
    current={k:v for k,v in (previous or {}).items() if k in counts and isinstance(v,dict) and v.get("rows")==counts[k]}
    current.update(measured)
    return {"contract":"archive-compact-metadata-coverage-v1","shardsMeasured":len(current),"shardsTotal":len(counts),
            "measuredRows":sum(v["rows"] for v in current.values()),
            "compactRows":sum(v.get("compactRows",0) for v in current.values()),
            "byShard":current}
