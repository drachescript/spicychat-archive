"""Bounded, read-only public Typesense ID lookup; never an availability verdict."""
import math
import re
from archive_takedowns import suppressed
from archive import typesense_search

UUID=re.compile(r"^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$")
SCOPE="application_ids:=spicychat && visibility:=public && type:=STANDARD"
FIELDS="character_id,visibility,type,num_messages,num_messages_24h,rating_score,rating_count"
MAX_IDS=250
MAX_BATCHES=4

def request(config, ids):
    if not isinstance(ids,(list,tuple)) or not 1<=len(ids)<=MAX_IDS:
        raise ValueError("bounded ID list required")
    if any(not isinstance(x,str) or not UUID.fullmatch(x) or suppressed(x) for x in ids):
        raise ValueError("invalid or suppressed ID")
    if len(set(ids))!=len(ids):raise ValueError("duplicate requested ID")
    query=typesense_search(config,page=1,per_page=len(ids),filter_by=SCOPE+" && character_id:["+",".join(ids)+"]",include_fields=FIELDS)
    query.update(query_by="character_id",highlight_fields="none",enable_highlight_v1=False)
    return query

def verify(wanted, result):
    """Return metrics only from a structurally complete response; unknown != gone."""
    wanted=set(wanted)
    failure=lambda reason: {"status":reason,"matched":{},"unresolved":sorted(wanted)}
    if not isinstance(result,dict) or result.get("error") or (type(result.get("code")) is int and result["code"]>=400):
        return failure("search-error")
    hits=result.get("hits");found=result.get("found")
    if not isinstance(hits,list) or type(found) is not int or not 0<=found<=len(wanted) or len(hits)!=found:
        return failure("incomplete-response")
    matched={}
    for hit in hits:
        doc=hit.get("document") if isinstance(hit,dict) else None
        if not isinstance(doc,dict):return failure("invalid-row")
        id=doc.get("character_id")
        if not isinstance(id,str) or id not in wanted or id in matched or suppressed(id) or doc.get("visibility")!="public" or doc.get("type")!="STANDARD":
            return failure("unexpected-row")
        metrics={}
        for k in ("num_messages","num_messages_24h","rating_count"):
            v=doc.get(k)
            if type(v) is int and 0<=v<=2**53-1:metrics[k]=v
        v=doc.get("rating_score")
        if type(v) in (int,float) and math.isfinite(v):metrics["rating_score"]=v
        matched[id]=metrics
    return {"status":"ok","matched":matched,"unresolved":sorted(wanted-set(matched))}

def lookup(config, ids, send):
    """Explicit caller-owned public IDs only; send(query) returns one search result.
    No storage, retries, native Character calls or private Favorites usage.
    """
    if not isinstance(ids,(list,tuple)) or not 1<=len(ids)<=MAX_IDS*MAX_BATCHES:
        raise ValueError("bounded lookup")
    if any(not isinstance(x,str) or not UUID.fullmatch(x) or suppressed(x) for x in ids):
        raise ValueError("invalid or suppressed ID")
    if len(set(ids))!=len(ids):raise ValueError("duplicate requested ID")
    batches=[]
    for start in range(0,len(ids),MAX_IDS):
        chunk=list(ids[start:start+MAX_IDS])
        query=request(config,chunk)
        batches.append(verify(chunk,send(query)))
        if batches[-1]["status"]!="ok":break
    matched={id:v for b in batches for id,v in b["matched"].items()}
    return {"matched":matched,"unresolved":sorted(set(ids)-set(matched)),
            "batches":len(batches),"complete":len(batches)==math.ceil(len(ids)/MAX_IDS) and all(b["status"]=="ok" for b in batches)}
