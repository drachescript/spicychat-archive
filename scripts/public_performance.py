"""Bounded public performance evidence, never private exports or merged metrics."""
from datetime import datetime, timezone, timedelta
import hashlib
import json
import unicodedata
import re
import math

SOURCES = ("typesense", "typesense:latest", "typesense:explore", "typesense:popular", "typesense:trending", "typesense:top-rated", "character-api")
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
    def keys(values):
        return { " ".join(unicodedata.normalize("NFKC",v).split()).lower() for v in values if isinstance(v,str) and v.strip()} if isinstance(values,list) else None
    native_tags=keys(doc.get("tags"))
    out["tagsMatch"]=native_tags is not None and native_tags==keys((record.get("lastKnown") or {}).get("tags"))
    if count(doc.get("num_messages_24h")):out["messages24h"]=doc["num_messages_24h"]
    if created and days is not None:out["createdAt"]=created.isoformat()
    # Latest comparable historical endpoints, actual spans, not calendar-day totals.
    old={}
    for row in (record.get("metrics") or {}).get("history") or []:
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
    if (record.get("status") or {}).get("current")!="public" or not m or not m["ageBand"]:return
    stats.add("performance", "eligibleBots")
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
    def __init__(self,at,rankings=()):
        self.at=time_value(at);self.groups={};self.tags={};self.leaders={};self.eligible=0;self.dated=0;self.fresh=0
        self.rankings=rankings;self.ranked_ids={i for snap in rankings for i in snap["rows"]};self.ranked_tags={};self.aged=0;self.changeEligible=0
    def add(self,bot_id,meta,tags):
        if meta.get("status")!="public":return
        self.eligible+=1
        if bot_id in self.ranked_ids and isinstance(tags,(list,set,tuple)):
            self.ranked_tags[bot_id]=tuple(sorted(tags))
        m=meta.get("performance")
        if not isinstance(m,dict) or not count(m.get("messages")) or m.get("source") not in SOURCES:return
        at=time_value(m.get("at"))
        if not at or at>self.at:return
        self.dated+=1
        if (self.at-at).total_seconds()>30*86400:return
        self.fresh+=1
        age=m.get("ageBand")
        if age not in AGE_BANDS:return
        self.aged+=1
        group=m["source"]+"|"+age
        add_group(self.groups,group,m)
        if m.get("tagsMatch") is True:
            for tag in tags:add_group(self.tags,tag+"|"+group,m)
        size=m.get("size")
        if size in SIZE_BANDS and size!="unknown":add_group(self.groups,group+"|size:"+size,m)
        key=group
        rows=self.leaders.setdefault(key,[])
        # Names/titles already exist in the public creator index; do not read definitions.
        label={k:meta[k][:240] for k in ("name","title") if isinstance(meta.get(k),str)}
        rows.append({"id":bot_id,**label,"messages":m["messages"],"at":m["at"],"ageDays":m.get("ageDays")})
        rows.sort(key=lambda x:(-x["messages"],x["id"]));del rows[20:]
        delta=m.get("change7d")
        if isinstance(delta,dict) and type(delta.get("delta")) is int and type(delta.get("days")) in (int,float) and 6<=delta["days"]<=8:
            self.changeEligible+=1
            for direction in ("rising","declining"):
                if (delta["delta"]>0 if direction=="rising" else delta["delta"]<0):
                    rows=self.leaders.setdefault(group+"|"+direction,[])
                    rows.append({"id":bot_id,**label,"delta":delta["delta"],"days":delta["days"],"at":m["at"],"fromAt":delta.get("fromAt")})
                    rows.sort(key=lambda x:((-1 if direction=="rising" else 1)*x["delta"],x["id"]));del rows[20:]
    def ranking_report(self,top_tags):
        # Retrospective cohort: only current public indexed tags, not historical assignments.
        result=[]
        for snap in self.rankings:
            groups={}
            for ident,value in snap["rows"].items():
                for tag in self.ranked_tags.get(ident,()):
                    if tag in top_tags:
                        row=groups.setdefault(tag,{"count":0,"sum":0})
                        row["count"]+=1;row["sum"]+=value
            result.append({"capturedAt":snap["capturedAt"],"listingObservedAt":snap.get("listingObservedAt"),"listing":snap["listing"],"rows":len(snap["rows"]),
                "joinedRows":sum(ident in self.ranked_tags for ident in snap["rows"]),"tags":groups})
        return result

    def report(self):
        return {"schemaVersion":1,"generatedAt":self.at.isoformat(),"coverage":{"publicIndexed":self.eligible,"dated":self.dated,"freshWithin30d":self.fresh,"aged":self.aged,"changeEligible":self.changeEligible},"groups":self.groups,"leaders":self.leaders}

def ranking_samples(store,at,days=14):
    """At most one stored snapshot/day; 14 LIST/GET maximum. Do not call native.
    Legacy lists can be carried forward. Only emit changed payloads; capture time
    is an upper bound, not a verified fresh native observation time.
    """
    end=time_value(at);out=[];last={}
    for offset in reversed(range(min(14,max(0,days)))):
        day=(end-timedelta(days=offset)).strftime("%Y%m%d")
        prefix=store.key(store.rankings_prefix,day)+"/"
        page=store.s3.list_objects_v2(Bucket=store.bucket,Prefix=prefix,MaxKeys=1000)
        if page.get("IsTruncated"):continue
        objects=[x for x in page.get("Contents",[]) if x.get("Key","").endswith(".json") and 0<x.get("Size",0)<=16*1024*1024]
        if not objects:continue
        snap=store.get_json(max(objects,key=lambda x:x["Key"])["Key"],None)
        if not isinstance(snap,dict) or snap.get("schemaVersion")!=2:continue
        captured=time_value(snap.get("capturedAt"))
        if not captured or captured>end:continue
        for listing in ("popular","trending","top-rated"):
            ids=(snap.get("listings") or {}).get(listing)
            metrics=(snap.get("metrics") or {}).get(listing)
            if not isinstance(ids,list) or not isinstance(metrics,dict) or len(ids)>50000:continue
            rows={i:metrics[i]["num_messages"] for i in ids if isinstance(i,str) and re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}",i) and isinstance(metrics.get(i),dict) and count(metrics[i].get("num_messages"))}
            if not rows:continue
            fp=hashlib.sha256(json.dumps(rows,sort_keys=True,separators=(",",":")).encode()).digest()
            observed=time_value((snap.get("listingObservedAt") or {}).get(listing))
            if observed and observed>captured:observed=None
            signature=(fp,observed)
            if last.get(listing)==signature:continue
            last[listing]=signature
            out.append({"capturedAt":captured.isoformat(),"listingObservedAt":observed.isoformat() if observed else None,"listing":listing,"rows":rows})
    return out

