#!/usr/bin/env python3
"""Private, read-only client for existing Archive public evidence. No native API."""
import argparse
from collections import Counter
from copy import deepcopy
from datetime import datetime, timezone
import gzip
import io
import json
from pathlib import Path
import re
import time
from urllib import request, error
from archive_takedowns import suppressed

DATA = "https://data.spicychatarchive.drache.uk/"
SITE = "https://spicychatarchive.drache.uk/"
CONTRACT = "archive-research-metadata-v1"
UUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
SHARD = re.compile(r"discovery/shards/\d{4}-\d\d-\d\d/\d{6}-[0-9a-f]{32}\.json")
SOURCES = {"character-api","typesense","typesense:latest","typesense:trending","typesense:popular","typesense:top-rated","typesense:explore"}
FIELDS = {
    "name": ("name",), "title": ("title",),
    "creator": ("creator_username",), "officialTags": ("tags",),
    "greeting": ("greeting","greetings"),
    "personality": ("persona","personality","definition","character_definition","characterDefinition"),
    "scenario": ("scenario",), "exampleDialogue": ("dialogue","example_dialogue","example_dialogues"),
}
MAX_IDS = 512
MAX_BYTES = 8*1024*1024
MAX_TOTAL = 128*1024*1024
COHORTS = ("failedCharacterIds","unresolvedNameIds")

def obj(v): return v if isinstance(v,dict) else {}
def rows(v): return v if isinstance(v,list) else []
def stamp(v):
    if not isinstance(v,str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT.+(?:Z|[+-]\d\d:\d\d)",v): return None
    try: return datetime.fromisoformat(v.replace("Z","+00:00")).astimezone(timezone.utc).isoformat().replace("+00:00","Z")
    except (ValueError,OverflowError): return None

def valid_id(v): return isinstance(v,str) and UUID.fullmatch(v) is not None

def classify(field,v):
    if v is None: return "unknown"
    if isinstance(v,str):
        if field=="officialTags": return "unknown"
        if len(v.encode("utf-8"))>20000: return "unknown"
        return "present" if v.strip() else "explicitly-empty"
    if isinstance(v,list) and field in ("officialTags","greeting","exampleDialogue"):
        if len(v)>80 or not all(isinstance(x,str) and len(x.encode("utf-8"))<=20000 for x in v): return "unknown"
        if len(json.dumps(v,ensure_ascii=False).encode("utf-8"))>20000: return "unknown"
        return "present" if any(x.strip() for x in v) else "explicitly-empty"
    return "unknown"

def trusted_snapshot(id,source,row,at):
    return (source in SOURCES and isinstance(row,dict) and stamp(at) and
        row.get("type")!="META" and all(row.get(k) in (None,id) for k in ("character_id","id","characterId","uuid")) and
        (row.get("visibility")=="public" if source=="character-api" else row.get("visibility") in (None,"public")))

def observation(field,key,value,source,at,origin):
    state=classify(field,value)
    return {"state":state,"value":deepcopy(value) if state in ("present","explicitly-empty") else None,
            "nativeField":key,"nativeSource":source,"observedAt":stamp(at),"origin":origin}

def field_observation(field, row, source, at, origin):
    for key in FIELDS[field]:
        if key in row:
            candidate=observation(field,key,row[key],source,at,origin)
            # A nonempty alternate alias is still evidence; don't erase it.
            if candidate["state"]=="present": return candidate
    for key in FIELDS[field]:
        if key in row: return observation(field,key,row[key],source,at,origin)
    return {"state":"not-exposed","value":None,"nativeField":None,"nativeSource":source,"observedAt":stamp(at),"origin":origin}

def preserve_disappearing_fields(record,incoming,source):
    """Retain one dated, previously public nonempty value per field/source on loss.

    Only called during normal observations. No extra reads, writes or backfill.
    Never trust cross-source lastKnown or history.from as public attribution.
    """
    id=record.get("id")
    old=obj(obj(record.get("current")).get(source))
    at=obj(obj(record.get("sources")).get(source)).get("lastSeenAt")
    if not valid_id(id) or suppressed(id) or not trusted_snapshot(id,source,old,at): return False
    if obj(record.get("status")).get("current") not in ("public","deleted"): return False
    if not any(obj(e).get("status")=="public" and obj(e).get("source") in SOURCES and stamp(obj(e).get("from")) for e in rows(record.get("availabilityHistory"))): return False
    # Only retain from a real previous public snapshot. New failed/native-empty
    # fields are not observations of deletion. Do not enlarge unaffected records.
    changed=False
    for field in FIELDS:
        prior=field_observation(field,old,source,at,"retained-public-snapshot")
        if prior["state"]!="present" or field_observation(field,incoming,source,at,"snapshot")["state"]=="present": continue
        saved=record.setdefault("publicRecovery",{}).setdefault(source,{})
        if saved.get(field)!=prior:
            saved[field]=prior
            changed=True
    return changed

def project_record(id,record,origin="standalone"):
    """Project a public record, or refuse it. Values never claim live verification."""
    if suppressed(id) or not isinstance(record,dict) or record.get("id")!=id: return None
    if obj(record.get("status")).get("current") not in ("public","deleted"): return None
    events=[]
    for e in rows(record.get("availabilityHistory")):
        e=obj(e); source=e.get("source"); at=stamp(e.get("from")); status=e.get("status")
        if at and ((status=="public" and source in SOURCES) or (status=="deleted" and source=="character-api:repeated-404")):
            events.append({"status":status,"observedAt":at,"nativeSource":source})
    if not any(e["status"]=="public" for e in events): return None
    snapshots=[]
    for source,row in obj(record.get("current")).items():
        at=obj(obj(record.get("sources")).get(source)).get("lastSeenAt")
        if trusted_snapshot(id,source,row,at): snapshots.append((stamp(at),source,row))
    snapshots.sort(key=lambda x:(x[0],x[1]),reverse=True)
    out={}
    for field,keys in FIELDS.items():
        observed=[field_observation(field,row,source,at,origin) for at,source,row in snapshots]
        fallback=[]
        for source,values in obj(record.get("publicRecovery")).items():
            e=obj(obj(values).get(field))
            if source in SOURCES and e.get("nativeSource")==source and e.get("origin")=="retained-public-snapshot" and e.get("nativeField") in keys and stamp(e.get("observedAt")) and classify(field,e.get("value"))=="present":
                fallback.append(observation(field,e["nativeField"],e["value"],source,e["observedAt"],"retained-public-snapshot"))
        for e in rows(record.get("fieldHistory")):
            e=obj(e); source=e.get("source"); at=stamp(e.get("at")); key=e.get("path")
            if source not in SOURCES or not at or key not in keys or classify(field,e.get("to"))!="present": continue
            # 'from' is often cross-source lastKnown. Historical detail visibility
            # cannot be inferred from a newer public snapshot.
            if source=="character-api" and not any(t==at and s==source for t,s,_ in snapshots): continue
            fallback.append(observation(field,key,e["to"],source,at,"field-history-to"))
        candidates=[e for e in observed+fallback if e["state"]=="present"]
        candidates.sort(key=lambda e:e["observedAt"],reverse=True)
        latest=observed[0] if observed else None
        best=candidates[0] if candidates else None
        # Simultaneous contradictory observations must not be silently resolved.
        conflict=bool(best and any(e["observedAt"]==best["observedAt"] and e["value"]!=best["value"] for e in candidates))
        if conflict: best=None
        out[field]={"state":"unknown" if conflict else "historical-fallback" if best and (best!=latest or best["origin"] in ("field-history-to","retained-public-snapshot")) else latest["state"] if latest else "historical-fallback" if best else "unknown",
                    "currentVerified":False,"latestObservation":latest,"historicalValue":best,"conflicting":conflict}
    events.sort(key=lambda e:e["observedAt"])
    last=events[-1] if events else None
    # A later listing may be a restore candidate, not a current status assertion.
    return {"contract":CONTRACT,"id":id,"result":"found","fields":out,
            "availability":{"currentVerified":"unknown","observations":events[-100:],"truncated":len(events)>100,"lastObserved":last},
            "associations":{"currentVerified":"unknown","historicalObservations":[],"coverage":"not-collected"}}

def empty_result(id,state):
    return {"contract":CONTRACT,"id":id,"result":state,"fields":{
        k:{"state":"fetch-failed" if state=="fetch-failed" else "unknown","currentVerified":False,"latestObservation":None,"historicalValue":None,"conflicting":False} for k in FIELDS},
        "availability":{"currentVerified":"unknown","observations":[],"truncated":False,"lastObserved":None},
        "associations":{"currentVerified":"unknown","historicalObservations":[],"coverage":"not-collected"}}

def attach_relationships(result,payload):
    if suppressed(result["id"]): return
    if not isinstance(payload,dict) or payload.get("schemaVersion")!=1 or not isinstance(payload.get("observations"),list): return
    found=[]
    for r in payload["observations"]:
        r=obj(r); b=obj(r.get("book")); at=stamp(r.get("observedAt"))
        if obj(r.get("bot")).get("id")!=result["id"] or b.get("type") not in ("lorebook","rulebook") or not at: continue
        if b.get("id") is not None and not valid_id(b.get("id")): continue
        name=b.get("name")
        if not isinstance(name,str) or not name.strip() or len(name)>240: continue
        evidence=[x for x in rows(r.get("evidence")) if x in ("bot-profile","rulebook-public-bots","lorebook-public-bots")]
        if evidence: found.append({"bookType":b["type"],"bookId":b.get("id"),"bookName":name,"observedAt":at,"source":"archive-public-relationships","evidence":evidence})
    result["associations"]={"currentVerified":"unknown","historicalObservations":sorted(found,key=lambda e:e["observedAt"])[-100:],"coverage":"partial","truncated":len(found)>100}

class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None

class ReadOnly:
    """Bounded GETs only. Never send cohort membership, cookies or credentials."""
    def __init__(self,max_reads=1024,max_bytes=MAX_TOTAL,delay=.1):
        self.opener=request.build_opener(NoRedirect())
        self.max_reads=max_reads; self.max_bytes=max_bytes; self.delay=delay
        self.reads=0; self.bytes=0; self.stopped=False
    def get(self,url):
        if self.stopped or self.reads>=self.max_reads or self.bytes>=self.max_bytes: return "budget-deferred",None
        if not (url.startswith(DATA) or url in (SITE+"data/runtime.json",SITE+"data/public-relationships.json")): raise ValueError("unapproved URL")
        self.reads+=1
        limit=min(MAX_BYTES,self.max_bytes-self.bytes)
        try:
            with self.opener.open(request.Request(url,headers={"Accept":"application/json","User-Agent":"Archive-research-metadata/1","Accept-Encoding":"identity"},method="GET"),timeout=20) as response:
                raw=response.read(limit+1)
                if len(raw)>limit: self.bytes+=len(raw); return "fetch-failed",None
                if raw[:2]==b"\x1f\x8b":
                    with gzip.GzipFile(fileobj=io.BytesIO(raw)) as z: raw=z.read(limit+1)
                self.bytes+=len(raw)
                if len(raw)>limit: return "fetch-failed",None
                return "ok",json.loads(raw)
        except error.HTTPError as e:
            if e.code in (429,503): self.stopped=True
            return ("not-found" if e.code==404 else "fetch-failed"),None
        except (OSError,ValueError,EOFError): return "fetch-failed",None
        finally: time.sleep(self.delay)

def recover(ids,reader,*,locator_budget=64,shard_budget=64,relationships=True):
    ids=list(dict.fromkeys(ids))
    if len(ids)>MAX_IDS or not all(valid_id(id) for id in ids): raise ValueError("canonical UUIDs only; max 512 unique IDs")
    status,runtime=reader.get(SITE+"data/runtime.json")
    if status!="ok" or obj(runtime).get("r2ReadAllowed") is not True or obj(runtime).get("publicDataBaseUrl")!=DATA.rstrip("/") or obj(runtime).get("storageMode")!="r2":
        raise ValueError("Archive runtime read guard unavailable or paused")
    results={}; missing=[]
    for id in ids:
        if suppressed(id):
            results[id]=empty_result(id,"suppressed")
            continue
        status,doc=reader.get(DATA+"bots/"+id[:2]+"/"+id+".json")
        if status=="ok":
            results[id]=project_record(id,doc) or empty_result(id,"no-public-evidence")
        elif status=="not-found":
            results[id]=empty_result(id,"no-standalone-evidence")
            missing.append(id)
        else: results[id]=empty_result(id,status)
    # Local grouped locator and shard lookup; no batch of IDs sent to a server.
    locators={}; shards={}
    for id in missing:
        prefix=id[:2]
        if prefix not in locators:
            locators[prefix]=reader.get(DATA+"indexes/discovery/"+prefix+".json") if len(locators)<locator_budget else ("budget-deferred",None)
        status,doc=locators[prefix]
        if status!="ok":
            results[id]=empty_result(id,status if status!="not-found" else "no-public-evidence")
            continue
        if obj(doc).get("schemaVersion")!=1 or obj(doc).get("prefix")!=prefix or not isinstance(obj(doc).get("bots"),dict):
            results[id]=empty_result(id,"fetch-failed"); continue
        key=doc["bots"].get(id)
        if not isinstance(key,str) or not SHARD.fullmatch(key): continue
        if key not in shards:
            shards[key]=reader.get(DATA+key) if len(shards)<shard_budget else ("budget-deferred",None)
        status,doc=shards[key]
        if status=="ok" and obj(doc).get("schemaVersion")==1:
            results[id]=project_record(id,obj(doc.get("records")).get(id),"immutable-discovery-shard") or empty_result(id,"no-public-evidence")
        else: results[id]=empty_result(id,status if status!="ok" else "fetch-failed")
    if relationships:
        status,doc=reader.get(SITE+"data/public-relationships.json")
        if status=="ok":
            for r in results.values(): attach_relationships(r,doc)
    return results

def parse_input(doc):
    if not isinstance(doc,dict) or set(doc)!=set(COHORTS): raise ValueError("ID-only benchmark: exactly failedCharacterIds and unresolvedNameIds")
    cohorts={}
    for key in COHORTS:
        if not isinstance(doc[key],list) or len(doc[key])>MAX_IDS or not all(valid_id(id) for id in doc[key]): raise ValueError("invalid UUID list")
        cohorts[key]=list(dict.fromkeys(doc[key]))
    if len(set(cohorts[COHORTS[0]])|set(cohorts[COHORTS[1]]))>MAX_IDS: raise ValueError("too many unique IDs")
    return cohorts

def summarize(cohorts,results):
    summary={}
    for key,ids in cohorts.items():
        fields={}
        for field in FIELDS:
            counts=Counter(results[id]["fields"][field]["state"] for id in ids)
            recovered=sum(results[id]["fields"][field]["historicalValue"] is not None for id in ids)
            fields[field]={"recovered":recovered,"unresolved":len(ids)-recovered,"states":dict(counts)}
        summary[key]={"uniqueIds":len(ids),"results":dict(Counter(results[id]["result"] for id in ids)),
                      "fields":fields,"datedAvailability":sum(bool(results[id]["availability"]["observations"]) for id in ids),
                      "datedAssociations":sum(bool(results[id]["associations"]["historicalObservations"]) for id in ids)}
    return {"contract":CONTRACT,"cohorts":summary,"uniqueUnion":len(results),
            "overlap":len(set(cohorts[COHORTS[0]])&set(cohorts[COHORTS[1]]))}
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("input",type=Path); p.add_argument("output",type=Path)
    p.add_argument("--allow-public-reads",action="store_true",required=True)
    p.add_argument("--max-reads",type=int,default=1024,choices=range(1,1025),metavar="1..1024")
    p.add_argument("--locator-budget",type=int,default=64,choices=range(0,65),metavar="0..64")
    p.add_argument("--shard-budget",type=int,default=64,choices=range(0,65),metavar="0..64")
    args=p.parse_args()
    if args.input.resolve()==args.output.resolve(): p.error("output must differ from input")
    with args.input.open("rb") as f: raw=f.read(65537)
    if len(raw)>65536: p.error("input too large")
    cohorts=parse_input(json.loads(raw))
    reader=ReadOnly(max_reads=args.max_reads)
    results=recover([id for key in COHORTS for id in cohorts[key]],reader,locator_budget=args.locator_budget,shard_budget=args.shard_budget)
    # Output is PRIVATE: contains UUIDs and public recovered character content.
    report={"summary":summarize(cohorts,results),"reads":reader.reads,"decodedBytes":reader.bytes,"results":results}
    with args.output.open("x",encoding="utf-8") as f: json.dump(report,f,ensure_ascii=False,indent=2)
    print(json.dumps(report["summary"],indent=2)) # aggregate counts only
if __name__=="__main__": main()
