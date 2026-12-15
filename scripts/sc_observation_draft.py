"""Offline-only draft exchange validation; no network, persistence or native source promotion."""
from datetime import datetime, timezone
import hashlib
import json
import math
import re
from archive_takedowns import suppressed

UUID=re.compile(r"^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$")
CONTRACT="sc-public-observation-v1"
FIELDS={"num_messages","num_messages_24h","rating_score","rating_count"}
MAX_ROWS=1000

def stamp(value):
    if not isinstance(value,str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}T.+(?:Z|[+-]\d{2}:\d{2})",value):raise ValueError("dated observation required")
    return datetime.fromisoformat(value.replace("Z","+00:00")).astimezone(timezone.utc).isoformat()

def validate(row,now):
    if not isinstance(row,dict) or set(row)!={"schemaVersion","contract","characterId","characterType","observedAt","receivedAt","source","metrics","visibilityEvidence"}:
        raise ValueError("unexpected fields")
    if type(row["schemaVersion"]) is not int or row["schemaVersion"]!=1 or row["contract"]!=CONTRACT:raise ValueError("contract")
    id=row["characterId"]
    if not isinstance(id,str) or not UUID.fullmatch(id) or suppressed(id):raise ValueError("invalid or suppressed ID")
    if row["characterType"] not in ("STANDARD","META") or row["visibilityEvidence"]!="public-index":raise ValueError("public index evidence required")
    source=row["source"]
    if not isinstance(source,dict) or set(source)!={"project","upstream","collection"} or source["project"] not in ("sc-creators","spicychat-archive") or source["upstream"]!="spicychat-typesense" or source["collection"]!="public_characters_alias":raise ValueError("source")
    observed,received=stamp(row["observedAt"]),stamp(row["receivedAt"])
    if not observed<=received<=stamp(now):raise ValueError("time ordering")
    metrics=row["metrics"]
    if not isinstance(metrics,dict) or not metrics or not set(metrics)<=FIELDS:raise ValueError("metrics")
    for k,v in metrics.items():
        if k=="rating_score":
            if type(v) not in (int,float) or not math.isfinite(v):raise ValueError("raw rating")
        elif type(v) is not int or not 0<=v<=2**53-1:raise ValueError("counter")
    normalized={**row,"observedAt":observed,"receivedAt":received,"metrics":dict(metrics),"source":dict(source)}
    # Ingestion time never participates in identity. Keep originating project.
    identity={k:normalized[k] for k in ("characterId","characterType","observedAt","source")}
    def digest(v):return hashlib.sha256(json.dumps(v,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
    return normalized,digest(identity),digest({**identity,"metrics":metrics})

def preview(rows,now):
    if not isinstance(rows,list) or len(rows)>MAX_ROWS:raise ValueError("bounded pilot")
    seen={};duplicates=conflicts=rejected=0
    for row in rows:
        try:_,identity,payload=validate(row,now)
        except (ValueError,TypeError,OverflowError):rejected+=1;continue
        group=seen.setdefault(identity,set())
        if payload in group:duplicates+=1
        elif group:conflicts+=1
        group.add(payload)
    return {"received":len(rows),"uniqueObservations":sum(map(len,seen.values())),"duplicates":duplicates,"conflicts":conflicts,"rejected":rejected,"persisted":0}
