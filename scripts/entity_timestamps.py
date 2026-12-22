"""Conservative source-attributed content-change evidence; no private data exported."""
from public_metadata_enrichment import SOURCES, iso, snapshot_rows, native_iso, NATIVE_DATE_ALIASES
import re
UUID=re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")

PUBLIC_FIELDS = {"name", "title", "description", "greeting", "tags", "scenario", "personality", "persona", "lorebooks", "has_lorebooks"}
DEFINITION_FIELDS = {"scenario", "personality", "persona"}

def public_doc(doc, source, bot_id):
    return (source in SOURCES and isinstance(doc, dict) and (doc.get("type") != "META" or doc.get("visibility") == "public")
            and doc.get("visibility") in (None, "public")
            and (source != "character-api" or doc.get("visibility") == "public")
            and (not doc.get("character_id") or doc["character_id"] == bot_id))

def capture_native_dates(record,before,after,source,at):
    """Keep source-proven dates through later partial snapshots.
    Does not request a write itself; stored only with ordinary record saves.
    """
    prior=(record.get("sources") or {}).get(source,{}).get("lastSeenAt")
    for doc,observed in ((before,prior),(after,at)):
        if not iso(observed) or not public_doc(doc,source,record.get("id")):continue
        for field,aliases in NATIVE_DATE_ALIASES.items():
            present=[k for k in aliases if doc.get(k) is not None]
            if not present:continue
            values=[native_iso(doc[k]) for k in present]
            value=values[0] if values[0] and all(v==values[0] for v in values) else None
            dates=record.setdefault("publicNativeDates",{})
            prev=dates.get(field) or {}
            if iso(prev.get("observedAt")) and iso(prev["observedAt"])>iso(observed):continue
            if iso(prev.get("observedAt"))==iso(observed) and prev.get("value")!=value:value=None
            dates[field]={"value":value,"source":source,"observedAt":iso(observed),"nativeField":present[0],"entityType":"groupChat" if doc.get("type")=="META" else "chatbot"}

def comparable(field,v):
    if field=="tags":return isinstance(v,list) and all(isinstance(x,str) for x in v)
    if field=="lorebooks":return isinstance(v,list)
    if field=="has_lorebooks":return type(v) is bool
    return isinstance(v,str)

def attachment_ids(items):
    if not isinstance(items,list) or len(items)>32:return None
    ids=set()
    for item in items:
        raw=item if isinstance(item,str) else (item.get("lorebook_id") or item.get("lorebookId") or (item.get("id") if item.get("type") in (None,"lorebook") else None)) if isinstance(item,dict) else None
        if not isinstance(raw,str) or not UUID.fullmatch(raw):return None
        ids.add(raw)
    return ids

def note_change(record, before, after, source, at):
    """Only compare two actual observations from the same trusted public source."""
    if not iso(at) or not public_doc(before, source, record.get("id")) or not public_doc(after, source, record.get("id")):
        return False
    group=after.get("type")=="META"
    if group!=(before.get("type")=="META"):return False
    prior_at = iso((record.get("sources", {}).get(source) or {}).get("lastSeenAt"))
    if not prior_at or prior_at >= iso(at):
        return False
    fields = []
    for name in PUBLIC_FIELDS:
        if name in DEFINITION_FIELDS and not (before.get("definition_visible") is True and after.get("definition_visible") is True):
            continue
        if name in before and name in after and comparable(name,before[name]) and comparable(name,after[name]):
            a, b = before[name], after[name]
            if name == "tags" and isinstance(a,list) and isinstance(b,list):
                if all(isinstance(x,str) for x in a+b):
                    a,b=sorted(set(a)),sorted(set(b))
            if name == "lorebooks":
                a,b=attachment_ids(a),attachment_ids(b)
                if a is None or b is None:continue
            if a != b:
                fields.append(name)
    if not fields:
        return False
    previous = record.get("publicContentChange") or {}
    if iso(previous.get("at")) and iso(previous["at"]) > iso(at):
        return False
    record["publicContentChange"] = {"at":iso(at),"previousObservedAt":prior_at,"source":source,"fields":sorted(fields),"method":"same-source-public-snapshot"}
    if group:record["publicContentChange"]["entityType"]="groupChat"
    return True

def detected_change(record):
    change = record.get("publicContentChange") or {}
    if (change.get("entityType")!="groupChat" and change.get("method") == "same-source-public-snapshot" and change.get("source") in SOURCES
        and iso(change.get("at")) and iso(change.get("previousObservedAt"))
        and iso(change["previousObservedAt"]) < iso(change["at"])
        and isinstance(change.get("fields"), list) and change["fields"] and all(x in PUBLIC_FIELDS for x in change["fields"])):
        return iso(change["at"])
    # Same conservative legacy evidence as the Worker: never compare merged "from".
    snapshots,_=snapshot_rows(record)
    seen={}; latest=None
    events=record.get("fieldHistory") or []
    for e in sorted((e for e in events if isinstance(e,dict) and iso(e.get("at"))),key=lambda e:iso(e["at"])):
        at=iso(e["at"]);source=e.get("source");field=e.get("path");v=e.get("to")
        if field not in ("name","title","description","tags") or source not in SOURCES or e.get("kind")!="value" or not isinstance(v,(str,list)):continue
        if source=="character-api" and not any(t==at and s==source for t,s,_ in snapshots):continue
        if field=="tags" and isinstance(v,list) and all(isinstance(x,str) for x in v):v=sorted(set(v))
        prev=seen.get((source,field))
        if prev and prev[0]<at and prev[1]!=v:latest=at
        seen[(source,field)]=(at,v)
    return latest
