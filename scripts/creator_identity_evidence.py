"""Source-qualified creator identity evidence, not a cross-namespace identity merge."""
import re
from archive_takedowns import suppressed
from public_performance import SOURCES,time_value

PUBLIC_ID=re.compile(r"kp:[0-9a-fA-F]{32}")
def creator_evidence(record):
    if suppressed(record.get("id")) or (record.get("status") or {}).get("current") not in ("public","deleted"):return None
    if not any(isinstance(x,dict) and x.get("status")=="public" and x.get("source") in SOURCES and time_value(x.get("from")) for x in record.get("availabilityHistory") or []):return None
    rows=[]
    for source in SOURCES:
        if not source.startswith("typesense"):continue
        doc=(record.get("current") or {}).get(source)
        at=time_value(((record.get("sources") or {}).get(source) or {}).get("lastSeenAt"))
        if not isinstance(doc,dict) or not at or doc.get("character_id")!=record.get("id") or doc.get("visibility")!="public" or doc.get("type")!="STANDARD":continue
        value=doc.get("creator_user_id")
        if not isinstance(value,str) or not PUBLIC_ID.fullmatch(value):continue
        rows.append((at,source,value))
    if not rows or len({x[2] for x in rows})!=1:return None
    at,source,value=max(rows,key=lambda r:(r[0],r[1]))
    return {"namespace":"spicychat-typesense:creator_user_id","value":value,"source":source,"observedAt":at.isoformat(),"currentVerified":"unknown"}
