"""Public discovery hints cannot establish public field visibility."""
from copy import deepcopy
import re
SOURCE="qol-bot-status-import"
UUID=re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
DEFINITION={"persona","personality","scenario","definition","character_definition","characterDefinition","dialogue","example_dialogue","example_dialogues","system_prompt","post_history_instructions"}
PUBLIC_SOURCES={"character-api","typesense","typesense:latest","typesense:explore","typesense:trending","typesense:popular","typesense:top-rated"}

def has_legacy_import(record):
    return isinstance(record,dict) and record.get("importPrivacyVersion")!=2 and (SOURCE in (record.get("current") or {}) or bool((record.get("imports") or {}).get("qolBotStatus")))

def trusted_row(source,row):
    return source in PUBLIC_SOURCES and isinstance(row,dict) and (row.get("visibility")=="public" if source=="character-api" else row.get("visibility") in (None,"public"))

def scrub_imported_record(record):
    """Restrict unattributed mixed-source records without claiming private exposure."""
    if not has_legacy_import(record):return record,False
    r=deepcopy(record)
    known=r.get("lastKnown") or {}
    rows=[(source,row) for source,row in (r.get("current") or {}).items() if trusted_row(source,row) and all(row.get(k) in (None,r.get("id")) for k in ("character_id","characterId","uuid"))]
    rows.sort(key=lambda item:str((r.get("sources") or {}).get(item[0],{}).get("lastSeenAt") or ""))
    verified={source:{k:v for k,v in row.items() if k not in DEFINITION or row.get("definition_visible") is True} for source,row in rows}
    proven={}
    for row in verified.values():
        proven.update({k:deepcopy(v) for k,v in row.items() if v is not None})
    history=[]
    history_months=sorted({str(e.get("at") or "")[:7] for e in r.get("fieldHistory") or [] if isinstance(e,dict) and re.fullmatch(r"\d{4}-\d{2}",str(e.get("at") or "")[:7])})
    for e in r.get("fieldHistory") or []:
        if not isinstance(e,dict):continue
        source=e.get("source");k=e.get("path")
        # History's cross-source previous value is not an independent observation.
        if not isinstance(k,str) or "." in k or source not in PUBLIC_SOURCES or "to" not in e:continue
        matched=k in verified.get(source,{}) and e["to"]==verified[source][k]
        if not matched and (source=="character-api" or k in DEFINITION):continue
        history.append({key:deepcopy(e[key]) for key in ("path","source","at","kind","to") if key in e})
    r["current"]=verified
    r["lastKnown"]={"character_id":r.get("id"),**proven}
    r["fieldHistory"]=history
    r["everTags"]=list(dict.fromkeys(t for row in verified.values() for t in (row.get("tags") if isinstance(row.get("tags"),list) else []) if isinstance(t,str)))
    avatar=r.get("avatarArchive") or {}
    if avatar.get("originalUrl") not in [row.get(k) for row in verified.values() for k in ("avatar_url","avatar","image") if row.get(k)]:r["avatarArchive"]={}
    evidence=r.get("classificationEvidence") or {}
    r["classificationEvidence"]={k:v for k,v in evidence.items() if isinstance(v,dict) and v.get("publicVerified") is True and v.get("source") in PUBLIC_SOURCES}
    # Remove derived content signals whose provenance cannot be established.
    for key in ("contentChange","contentChanges","nativeDates","timestamps","richFields","contentHash"):
        r.pop(key,None)
    metrics=r.get("metrics") or {}
    metrics["history"]=[e for e in metrics.get("history") or [] if isinstance(e,dict) and e.get("source") in verified]
    metrics["latest"]={k:v for row in metrics["history"] for k,v in row.items() if k in ("num_messages","num_messages_24h","rating_score","rating_count","token_count")}
    r["metrics"]=metrics
    imports=(r.get("imports") or {}).get("qolBotStatus")
    if isinstance(imports,dict):imports["snapshots"]=[{"at":e.get("at")} for e in imports.get("snapshots") or [] if isinstance(e,dict)]
    r["importPrivacyVersion"]=2
    r["importPrivacyReview"]={"state":"unverified-provenance-restricted","removedFieldCount":sum(k not in proven for k in known),"notProofOfPrivateExposure":True,"historyMonths":history_months}
    return r,True
