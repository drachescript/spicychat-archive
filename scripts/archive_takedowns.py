"""Permanent safety suppression. Store only UUID digests in the public registry."""
import hashlib
import json
import re
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
UUID=re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}",re.I)
def registry():
    data=json.loads((ROOT/".github/archive-takedowns.json").read_text())
    if data.get("schemaVersion")!=1 or not isinstance(data.get("entries"),list): raise ValueError("invalid takedown registry")
    result={}
    for e in data["entries"]:
        h=e["sha256"]; p=e["prefix"]
        if not re.fullmatch(r"[a-f0-9]{64}",h) or not re.fullmatch(r"[a-f0-9]{2}",p): raise ValueError("invalid takedown entry")
        result[h]=p
    return result
HASHES=registry()
def suppressed(id):
    return isinstance(id,str) and UUID.fullmatch(id.strip()) is not None and hashlib.sha256(id.strip().lower().encode()).hexdigest() in HASHES
def contains_id(value):
    return isinstance(value,str) and any(suppressed(x.group()) for x in UUID.finditer(value))
def redact(value):
    """Remove the entire identified row, or exact matching map key/list member.
    Return (value, changed); None is a removed row only when changed is True.
    """
    if isinstance(value,str): return (None,True) if contains_id(value) else (value,False)
    if isinstance(value,list):
        out=[]; changed=False
        for item in value:
            v,c=redact(item);changed|=c
            if not(c and v is None):out.append(v)
        return out,changed
    if isinstance(value,dict):
        identity=("id","character_id","characterId","botId","bot_id","uuid")
        if any(suppressed(value.get(k)) for k in identity):return None,True
        if any(isinstance(value.get(k),dict) and any(suppressed(value[k].get(i)) for i in identity) for k in ("bot","character")):return None,True
        out={};changed=False
        for k,v in value.items():
            if contains_id(k):changed=True;continue
            nv,c=redact(v);changed|=c
            if not(c and nv is None):out[k]=nv
        if changed and isinstance(out.get("records"),dict) and "count" in out:out["count"]=len(out["records"])
        if changed and isinstance(out.get("bots"),dict) and "count" in out:out["count"]=len(out["bots"])
        return out,changed
    return value,False
