"""Conservative source-attributed content-change evidence; no private data exported."""
from public_metadata_enrichment import SOURCES, iso

PUBLIC_FIELDS = {"name", "title", "description", "greeting", "tags", "scenario", "personality", "persona", "lorebooks", "has_lorebooks"}
DEFINITION_FIELDS = {"scenario", "personality", "persona"}

def public_doc(doc, source, bot_id):
    return (source in SOURCES and isinstance(doc, dict) and doc.get("type") != "META"
            and doc.get("visibility") in (None, "public")
            and (source != "character-api" or doc.get("visibility") == "public")
            and (not doc.get("character_id") or doc["character_id"] == bot_id))

def comparable(v):
    return isinstance(v, (str, list, bool, dict)) and v is not None and v != ""

def note_change(record, before, after, source, at):
    """Only compare two actual observations from the same trusted public source."""
    if not iso(at) or not public_doc(before, source, record.get("id")) or not public_doc(after, source, record.get("id")):
        return False
    prior_at = iso((record.get("sources", {}).get(source) or {}).get("lastSeenAt"))
    if not prior_at or prior_at >= iso(at):
        return False
    fields = []
    for name in PUBLIC_FIELDS:
        if name in DEFINITION_FIELDS and not (before.get("definition_visible") is True and after.get("definition_visible") is True):
            continue
        if name in before and name in after and comparable(before[name]) and comparable(after[name]):
            a, b = before[name], after[name]
            if name == "tags" and isinstance(a,list) and isinstance(b,list):
                if all(isinstance(x,str) for x in a+b):
                    a,b=sorted(set(a)),sorted(set(b))
            if a != b:
                fields.append(name)
    if not fields:
        return False
    previous = record.get("publicContentChange") or {}
    if iso(previous.get("at")) and iso(previous["at"]) > iso(at):
        return False
    record["publicContentChange"] = {"at":iso(at),"previousObservedAt":prior_at,"source":source,"fields":sorted(fields),"method":"same-source-public-snapshot"}
    return True

def detected_change(record):
    change = record.get("publicContentChange") or {}
    if (change.get("method") == "same-source-public-snapshot" and change.get("source") in SOURCES
        and iso(change.get("at")) and iso(change.get("previousObservedAt"))
        and iso(change["previousObservedAt"]) < iso(change["at"])
        and isinstance(change.get("fields"), list) and change["fields"] and all(x in PUBLIC_FIELDS for x in change["fields"])):
        return iso(change["at"])
    return None
