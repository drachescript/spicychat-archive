"""Independent native classification evidence; never infer from tags or avatars."""
from copy import deepcopy
from datetime import datetime, timezone
FIELDS=("is_nsfw","avatar_is_nsfw","tags")
def valid(k,v):
    return isinstance(v,list) and all(isinstance(t,str) for t in v) if k=="tags" else type(v) is bool

def date_key(at):
    try:
        t=datetime.fromisoformat(at.replace("Z","+00:00"))
        return t.astimezone(timezone.utc).isoformat() if t.tzinfo else ""
    except (ValueError,AttributeError,TypeError):return ""

def evidence(record):
    saved=record.get("classificationEvidence") or {}
    out={k:deepcopy(v) for k,v in saved.items() if k in FIELDS and isinstance(v,dict) and valid(k,v.get("value"))}
    # Once captured, only an explicit new native observation can advance the
    # evidence timestamp. A collapsed/partial snapshot may contain older fields.
    persisted=set(out)
    def offer(k,v,source,at,verified=False):
        if k in persisted or not valid(k,v):return
        old=out.get(k,{})
        if k not in out or date_key(at)>date_key(old.get("observedAt")):
            out[k]={"value":deepcopy(v),"source":source,"observedAt":at,"publicVerified":verified}
    for source,doc in (record.get("current") or {}).items():
        if not isinstance(doc,dict) or doc.get("visibility") not in (None,"public"):continue
        at=(record.get("sources",{}).get(source) or {}).get("lastSeenAt")
        for k in FIELDS:offer(k,doc.get(k),source,at,trusted(source,doc))
    for e in record.get("fieldHistory") or []:
        if not isinstance(e,dict):continue
        k=e.get("path")
        if k in FIELDS and e.get("kind","value")=="value":offer(k,e.get("to"),e.get("source"),e.get("at"))
    for source,stamp in (("listing","lastObservedAt"),("detail","detailObservedAt")):
        doc=record.get(source) or {}
        if not isinstance(doc,dict) or doc.get("visibility") not in (None,"public"):continue
        for k in FIELDS:offer(k,doc.get(k),source,record.get(stamp))
        if source=="listing" and "is_nsfw" not in doc:offer("is_nsfw",doc.get("isNsfw"),source,record.get(stamp))
    for k in FIELDS:offer(k,(record.get("lastKnown") or {}).get(k),None,None)
    return out

def trusted(source,doc):
    return (source=="character-api" and doc.get("visibility")=="public") or (source in {"typesense","typesense:latest","typesense:explore","typesense:popular","typesense:trending","typesense:top-rated"} and doc.get("visibility") in (None,"public")) or (source in {"typesense:lorebooks_public","lorebook-api","rulebook-listing"} and doc.get("visibility") in (None,"public"))

def capture(record,doc,source,at):
    out=evidence(record)
    for k in FIELDS:
        v=doc.get(k)
        if valid(k,v) and doc.get("visibility") in (None,"public") and date_key(at) >= date_key(out.get(k,{}).get("observedAt")):
            verified=trusted(source,doc)
            if out.get(k,{}).get("publicVerified") is True and not verified:continue
            out[k]={"value":deepcopy(v),"source":source,"observedAt":at,"publicVerified":verified}
    record["classificationEvidence"]=out

def transitions(record):
    """Counts retained explicit boolean/tag transitions, not creator edits."""
    history=record.get("fieldHistory")
    if not isinstance(history,list):return None
    counts={}
    seen=set()
    for event in history:
        if not isinstance(event,dict) or event.get("kind","value")!="value":continue
        k=event.get("path");old=event.get("from");new=event.get("to")
        if k not in FIELDS or not valid(k,old) or not valid(k,new) or not date_key(event.get("at")):continue
        if k=="tags":
            old=any(x.strip().casefold()=="nsfw" for x in old)
            new=any(x.strip().casefold()=="nsfw" for x in new)
        if old==new:continue
        key=(k,old,new,date_key(event["at"]))
        if key in seen:continue
        seen.add(key)
        label=k+(":toTrue" if new else ":toFalse")
        counts[label]=counts.get(label,0)+1
    return counts

def projection(record):
    e=evidence(record)
    def val(k):return e.get(k,{}).get("value")
    tags=val("tags")
    return {"classificationVersion":1,"classificationTransitions":transitions(record),"isNsfw":val("is_nsfw"),"avatarIsNsfw":val("avatar_is_nsfw"),
            "publicNsfwTag":any(t.strip().casefold()=="nsfw" for t in tags) if isinstance(tags,list) else None,
            "classificationEvidence":{k:{**v,"freshness":"historical" if v.get("observedAt") else "unknown"} for k,v in e.items() if k!="tags"},
            "publicTagsEvidence":{k:v for k,v in e.get("tags",{}).items() if k!="value"}}
