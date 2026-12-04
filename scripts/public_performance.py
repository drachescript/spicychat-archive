"""Bounded public performance evidence, never private exports or merged metrics."""
from datetime import datetime, timezone
from collections import Counter
import math

SOURCES = ("typesense", "typesense:explore", "typesense:popular", "typesense:trending", "typesense:top-rated", "character-api")
AGE_BANDS = ("0-7d", "8-30d", "31-90d", "91-365d", "366d-plus")
SIZE_BANDS = ("small", "medium", "large", "very-large", "very_large", "unknown")

def time_value(value, native=False):
    try:
        if native and type(value) in (int, float) and math.isfinite(value):
            # Native Typesense creation timestamps use seconds or milliseconds.
            value = datetime.fromtimestamp(value / (1000 if value >= 100000000000 else 1), timezone.utc)
        elif isinstance(value, str):
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        else:
            return None
        if value.tzinfo is None or value.year < 2000:
            return None
        return value.astimezone(timezone.utc)
    except (ValueError, OverflowError, OSError):
        return None

def count(v):
    return type(v) is int and 0 <= v <= 9007199254740991

def age_band(days):
    return next((band for cutoff, band in zip((7,30,90,365), AGE_BANDS) if days <= cutoff), AGE_BANDS[-1])

def public_snapshots(record):
    if (record.get("status") or {}).get("current") not in ("public","deleted"):
        return []
    if not any(isinstance(x,dict) and x.get("status")=="public" and x.get("source") in SOURCES and time_value(x.get("from")) for x in record.get("availabilityHistory") or []):
        return []
    rows=[]
    for source in SOURCES:
        doc=(record.get("current") or {}).get(source)
        at=time_value(((record.get("sources") or {}).get(source) or {}).get("lastSeenAt"))
        if not isinstance(doc,dict) or not at or doc.get("type")=="META" or (doc.get("character_id") and doc["character_id"]!=record.get("id")):
            continue
        if doc.get("visibility") not in (None,"public") or (source=="character-api" and doc.get("visibility")!="public"):
            continue
        if count(doc.get("num_messages")):
            rows.append((at,source,doc))
    return rows

def performance_meta(record):
    rows=public_snapshots(record)
    if not rows:
        return None
    # Deterministic source on exact timestamp ties; cross-source deltas prohibited.
    at,source,doc=max(rows,key=lambda r:(r[0],-SOURCES.index(r[1])))
    dates=[time_value(doc[k],True) for k in ("createdAt","created_at") if doc.get(k) is not None]
    created=dates[0] if dates and dates[0] and all(x==dates[0] for x in dates) else None
    days=(at-created).days if created and created<=at else None
    size=doc.get("definition_size_category")
    size=size.lower() if isinstance(size,str) else "unknown"
    if size not in SIZE_BANDS:size="unknown"
    out={"at":at.isoformat(),"source":source,"messages":doc["num_messages"],
         "ageDays":days,"ageBand":age_band(days) if days is not None else None,
         "size":size,"definitionVisible":doc.get("definition_visible") if type(doc.get("definition_visible")) is bool else None,
         "hasLorebooks":doc.get("has_lorebooks") if type(doc.get("has_lorebooks")) is bool else None}
    if count(doc.get("num_messages_24h")):out["messages24h"]=doc["num_messages_24h"]
    if created and days is not None:out["createdAt"]=created.isoformat()
    # Latest comparable historical endpoints, actual spans, not calendar-day totals.
    old={}
    for row in record.get("metrics",{}).get("history",[]):
        if not isinstance(row,dict) or row.get("source")!=source or source=="character-api":continue
        t=time_value(row.get("at"));v=row.get("num_messages")
        if t and t<at and count(v):
            if t in old and old[t]!=v:old[t]=None
            else:old[t]=v
    candidates=[(t,v) for t,v in old.items() if v is not None and 6 <= (at-t).total_seconds()/86400 <= 8]
    if candidates:
        t,v=min(candidates,key=lambda r:abs((at-r[0]).total_seconds()/86400-7))
        out["change7d"]={"fromAt":t.isoformat(),"delta":doc["num_messages"]-v,"days":round((at-t).total_seconds()/86400,4)}
    return out

def cohorts(record, stats):
    m=performance_meta(record)
    if not m or not m["ageBand"]:return
    p="performance/"+m["source"].replace(":","-")+"/"+m["ageBand"]
    # All dimensions use the same source snapshot, not lastKnown or unknown defaults.
    for dim,key in (("size",m["size"]),("visible",str(m["definitionVisible"]).lower()),("lorebook",str(m["hasLorebooks"]).lower())):
        if key in ("unknown","none"):continue
        stats.measure(p+"/"+dim+"/"+key,"messages",m["messages"])
    # Actual greeting length in the same snapshot, when returned.
    for at,source,doc in public_snapshots(record):
        if source!=m["source"] or at.isoformat()!=m["at"]:continue
        greeting=doc.get("greeting")
        if isinstance(greeting,str) and greeting.strip():
            n=len(greeting); band="0-500" if n<=500 else "501-1000" if n<=1000 else "1001-2000" if n<=2000 else "2001-plus"
            stats.measure(p+"/greeting/"+band,"messages",m["messages"])

def metric_bucket(v):
    return next((str(b) for b in (0,10,100,1000,10000,100000,1000000,10000000) if v<=b),"overflow")

def add_group(groups,key,m):
    row=groups.setdefault(key,{"count":0,"sum":0,"hist":{}})
    row["count"]+=1;row["sum"]+=m["messages"]
    bucket=metric_bucket(m["messages"])
    row["hist"][bucket]=row["hist"].get(bucket,0)+1

class PortfolioResearch:
    def __init__(self,at):
        self.at=time_value(at);self.groups={};self.tags={};self.leaders={};self.eligible=0;self.dated=0;self.fresh=0
    def add(self,bot_id,meta,tags):
        if meta.get("status")!="public":return
        self.eligible+=1
        m=meta.get("performance")
        if not isinstance(m,dict) or not count(m.get("messages")) or m.get("source") not in SOURCES:return
        at=time_value(m.get("at"))
        if not at or at>self.at:return
        self.dated+=1
        if (self.at-at).total_seconds()>30*86400:return
        self.fresh+=1
        age=m.get("ageBand")
        if age not in AGE_BANDS:return
        group=m["source"]+"|"+age
        add_group(self.groups,group,m)
        for tag in tags:add_group(self.tags,tag+"|"+group,m)
        size=m.get("size")
        if size in SIZE_BANDS and size!="unknown":add_group(self.groups,group+"|size:"+size,m)
        key=group
        rows=self.leaders.setdefault(key,[])
        rows.append({"id":bot_id,"messages":m["messages"],"at":m["at"],"ageDays":m.get("ageDays")})
        rows.sort(key=lambda x:(-x["messages"],x["id"]));del rows[20:]
        delta=m.get("change7d")
        if isinstance(delta,dict) and type(delta.get("delta")) is int and type(delta.get("days")) in (int,float) and 6<=delta["days"]<=8:
            for direction in ("rising","declining"):
                if (delta["delta"]>0 if direction=="rising" else delta["delta"]<0):
                    rows=self.leaders.setdefault(group+"|"+direction,[])
                    rows.append({"id":bot_id,"delta":delta["delta"],"days":delta["days"],"at":m["at"],"fromAt":delta.get("fromAt")})
                    rows.sort(key=lambda x:((-1 if direction=="rising" else 1)*x["delta"],x["id"]));del rows[20:]
    def report(self):
        return {"schemaVersion":1,"generatedAt":self.at.isoformat(),"coverage":{"publicIndexed":self.eligible,"dated":self.dated,"freshWithin30d":self.fresh},"groups":self.groups,"leaders":self.leaders}
