"""Public-only metadata projection and classification research. No network or new index."""
import json
import re
import unicodedata
from language_evidence import evidence as detect_language
from datetime import datetime, timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
RULES=json.loads((ROOT/"data/public-classification-rules.json").read_text())
SOURCES={"typesense","typesense:latest","typesense:explore","typesense:popular","typesense:trending","typesense:top-rated","character-api"}
def iso(v):
    if not isinstance(v,str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT.+(?:Z|[+-]\d\d:\d\d)",v):return None
    try:return datetime.fromisoformat(v.replace("Z","+00:00")).astimezone(timezone.utc).isoformat().replace("+00:00","Z")
    except (ValueError,OverflowError):return None
def native_iso(v):
    """Native date fields may be ISO or documented Unix milliseconds.
    Do not interpret seconds, numeric strings, or archive observation fields.
    """
    if type(v) is int and 946684800000 <= v < 4102444800000:
        return datetime.fromtimestamp(v//1000,timezone.utc).replace(microsecond=(v%1000)*1000).isoformat().replace("+00:00","Z")
    return iso(v)

NATIVE_DATE_ALIASES={"createdAt":("createdAt","created_at"),"publishedAt":("publishedAt","published_at"),"nativeUpdatedAt":("updatedAt","updated_at")}
def native_date(rows,keys,record=None):

    picks=[]
    for at,source,doc in rows:
        values=[native_iso(doc[k]) for k in keys if doc.get(k) is not None]
        if values:picks.append((at,values[0] if values[0] and all(v==values[0] for v in values) else None))
    if record:
        field=next((k for k,v in NATIVE_DATE_ALIASES.items() if v==keys),None)
        e=(record.get("publicNativeDates") or {}).get(field)
        if isinstance(e,dict) and e.get("source") in SOURCES and iso(e.get("observedAt")) and e.get("nativeField") in keys and e.get("entityType","chatbot")=="chatbot":
            picks.append((iso(e["observedAt"]),native_iso(e.get("value"))))
    picks.sort(key=lambda x:datetime.fromisoformat(x[0]),reverse=True)
    if not picks or not picks[0][1] or any(at==picks[0][0] and value!=picks[0][1] for at,value in picks):
        return None
    return picks[0][1]

def value(field,v):
    if field=="tags":
        return v if isinstance(v,list) and len(v)<=80 and all(isinstance(x,str) and len(x)<=120 for x in v) else None
    return v if isinstance(v,str) and v.strip() and len(v)<=240 else None
def snapshot_rows(record):
    if (record.get("status") or {}).get("current") not in ("public","deleted"):return [],[]
    events=[e for e in record.get("availabilityHistory") or [] if isinstance(e,dict) and e.get("status")=="public" and e.get("source") in SOURCES and iso(e.get("from"))]
    if not events:return [],[]
    rows=[]
    for source,doc in (record.get("current") or {}).items():
        if source not in SOURCES or not isinstance(doc,dict) or doc.get("type")=="META" or (doc.get("character_id") and doc["character_id"]!=record.get("id")):continue
        if doc.get("visibility") not in (None,"public") or (source=="character-api" and doc.get("visibility")!="public"):continue
        at=iso(((record.get("sources") or {}).get(source) or {}).get("lastSeenAt"))
        if at:rows.append((at,source,doc))
    return sorted(rows,key=lambda r:(r[0],r[1]),reverse=True),events
def history_observations(record,rows):
    # fieldHistory.from can be cross-source lastKnown, including unverified imports.
    # Only the observed 'to' value is attributable to the event source.
    out=[]
    for e in record.get("fieldHistory") or []:
        if not isinstance(e,dict):continue
        field=e.get("path");source=e.get("source");at=iso(e.get("at"))
        if field not in ("name","title","tags") or source not in SOURCES or not at:continue
        if source=="character-api" and not any(t==at and s==source for t,s,_ in rows):continue
        v=value(field,e.get("to"))
        if v is not None:out.append({"field":field,"value":v,"observedAt":at,"nativeSource":source})
    return sorted(out,key=lambda x:x["observedAt"])
def compact_metadata(record):
    rows,events=snapshot_rows(record)
    if not events:return None
    fields={}
    for field in ("name","title","tags"):
        candidates=[(at,source,value(field,doc.get(field))) for at,source,doc in rows if value(field,doc.get(field)) is not None]
        if candidates:
            at,source,v=candidates[0]
            if any(t==at and x!=v for t,s,x in candidates):continue
            fields[field]={"value":v,"observedAt":at,"nativeSource":source}
    if not fields:return None
    history=history_observations(record,rows)
    # Bound the additional shard footprint. Descriptions remain on v1 detail route.
    return {"contract":"archive-compact-public-metadata-v1","fields":fields,
            "lastObservedPublicAt":max([iso(e["from"]) for e in events]+[t for t,_,_ in rows]),
            "historical":True,"currentVerified":"unknown",
            "history":history[-4:],"historyTruncated":len(history)>4}
def normalize(v):
    return " ".join(unicodedata.normalize("NFKC",v).lower().replace("’","'").split())
COMPILED=[(c["id"],{normalize(a) for a in c["labels"]},[(normalize(a),re.compile(r"(?<!\w)"+re.escape(normalize(a))+r"(?!\w)")) for a in c["labels"]]) for c in RULES["categories"]]
def classify(fields, *, text_fields=("name","title")):
    results={}
    for category,aliases,patterns in COMPILED:
        evidence=[]
        tags=fields.get("tags") or []
        for tag in tags if isinstance(tags,list) else []:
            if isinstance(tag,str) and normalize(tag) in aliases:evidence.append({"field":"tags","label":tag,"kind":"native-tag"})
        for field in text_fields:
            v=fields.get(field)
            if not isinstance(v,str):continue
            normalized=normalize(v)
            labels={label for label,pattern in patterns if pattern.search(normalized)}
            for label in sorted(labels):evidence.append({"field":field,"label":label,"kind":"explicit-text-label-candidate"})
        if evidence:results[category]=evidence
    conflicts=[g for g in RULES["exclusiveGroups"] if len(set(g)&results.keys())>1]
    return {"categories":results,"potentialConflicts":conflicts}
def historical_language_evidence(record):
    """Source-dated historical inference; never treat as verified current metadata."""
    rows,_=snapshot_rows(record)
    for at,source,doc in rows:
        detected=detect_language(doc)
        if detected['state']!='unknown':
            return {**detected,'observedAt':at,'nativeSource':source,'historical':True,'currentVerified':'unknown'}
    return None

def research(record,stats):
    lang=historical_language_evidence(record)
    stats.add('languageEvidence','records')
    stats.add('languageEvidence',lang['state'] if lang else 'unknown')
    if lang:
        for code in lang['codes']:stats.add('languageEvidence/codes',code)
        for code in lang['ambiguous']:stats.add('languageEvidence/ambiguous',code)

    meta=compact_metadata(record)
    if not meta:return
    p="classification"
    stats.add(p,"records")
    fields={k:v["value"] for k,v in meta["fields"].items()}
    result=classify(fields); cats=result["categories"]
    stats.add(p,"noExplicitPOV",int(not set(cats)&{"female-pov","male-pov","any-pov"}))
    stats.add(p,"potentialConflict",int(bool(result["potentialConflicts"])))
    for category,evidence in cats.items():
        tag=any(e["kind"]=="native-tag" for e in evidence)
        label=any(e["kind"]=="explicit-text-label-candidate" for e in evidence)
        stats.add(p+"/"+category,"both" if tag and label else "nativeTagOnly" if tag else "textLabelOnly")
    keys=sorted(cats)
    for i,a in enumerate(keys):
        for b in keys[i+1:]:stats.add(p+"/overlap",a+"--"+b)
    # Count observed classification transitions only within same field/source;
    # not cross-source lastKnown changes or inferred former tag assignment.
    rows,_=snapshot_rows(record)
    prior={}
    for e in history_observations(record,rows):
        k=e["nativeSource"],e["field"]
        found=set(classify({e["field"]:e["value"]})["categories"])
        if k in prior and prior[k]!=found:
            stats.add(p,"observedLabelTransitions")
            for cat in prior[k]^found:stats.add(p+"/"+cat,"observedLabelTransitions")
        prior[k]=found
