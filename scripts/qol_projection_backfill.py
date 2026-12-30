"""Guarded, checkpointed upgrade of recommendation projections from stored public records.

Piggyback on the existing creator statistics read. No native API calls,
list operations or additional full-catalog scan. Only encountered legacy
mixed-provenance records may be restricted in place.
"""
from concurrent.futures import ThreadPoolExecutor
import json
from archive_takedowns import suppressed
from expanded_candidates import UUID, public_book_dates
from recommendation_candidates import candidate_public
from nsfw_classification import projection
from submission_privacy import scrub_imported_record

BASE_RECORDS=10000
MAX_RECORDS=30000
MAX_SHARD_BYTES=28*1024*1024
STORAGE_RESERVE=384*1024*1024
STATE="qol-projection-backfill-v1.json"
PROJECTION_VERSION=5

def allowed(status):
    try:
        u,l=status["usage"],status["limits"]
        return (int(l["classAPause"])-int(u["classA"])>=10000
            and int(l["classBPause"])-int(u["classB"])>=100000
            and int(l["storagePauseBytes"])-int(u["storageBytes"])>=STORAGE_RESERVE)
    except (KeyError,TypeError,ValueError):return False

def batch_limit(status):
    """Use the larger stored-record batch only with substantial quota room."""
    if not allowed(status):return 0
    u,l=status["usage"],status["limits"]
    if (int(l["classAPause"])-int(u["classA"])>=50000
        and int(l["classBPause"])-int(u["classB"])>=500000
        and int(l["storagePauseBytes"])-int(u["storageBytes"])>=1024**3):
        return MAX_RECORDS
    return BASE_RECORDS

class ProjectionBackfill:
    def __init__(self,store,at,limit=BASE_RECORDS):
        self.store=store;self.at=at;self.limit=min(MAX_RECORDS,max(0,limit))
        self.key=store.key(store.meta_prefix,STATE)
        state=store.get_json(self.key,{}) or {}
        # Revisit prior projections once to capture field signals and filters.
        if state.get("projectionVersion")!=PROJECTION_VERSION:state={}
        cursor=state.get("cursor")
        if cursor is not None and (not isinstance(cursor,list) or len(cursor)!=3 or type(cursor[0]) is not int or not all(isinstance(x,str) for x in cursor[1:])):
            raise ValueError("invalid projection cursor")
        self.cursor=tuple(cursor) if cursor is not None else None
        self.done=state.get("done") is True
        self.attempted=self.upgraded=0;self.failed=False
        self.books=public_book_dates(store.get_json(store.key("indexes","lorebooks.json"),{})) if not self.done else {}
    def project(self,entry):
        _,_,id,meta=entry
        record=self.store.get_json(self.store.bot_key(id),None)
        if not isinstance(record,dict) or record.get("id")!=id:return None
        if (record.get("status") or {}).get("current") not in ("public","deleted"):
            return ({},None,None) if "recommendationPublic" in meta else None
        record,restricted=scrub_imported_record(record)
        return projection(record),candidate_public(record,self.books),record if restricted else None
    def transform(self,bucket,shard):
        if self.done or self.failed or self.attempted>=self.limit:return
        entries=[]
        for creator,row in sorted(shard["creators"].items()):
            if not isinstance(row,dict) or not isinstance(row.get("bots"),dict):continue
            for id,meta in sorted(row["bots"].items()):
                if self.cursor and (bucket,creator,id)<=self.cursor:continue
                if not UUID.fullmatch(id) or suppressed(id) or not isinstance(meta,dict) or meta.get("status") not in ("public","deleted"):continue
                p=meta.get("recommendationPublic")
                if meta.get("classificationVersion")==1 and "classificationTransitions" in meta and (meta.get("status")=="deleted" or isinstance(p,dict) and p.get("projectionVersion")==PROJECTION_VERSION):continue
                entries.append((bucket,creator,id,meta))
                if len(entries)>=self.limit-self.attempted:break
            if len(entries)>=self.limit-self.attempted:break
        if not entries:return
        try:
            with ThreadPoolExecutor(max_workers=12) as pool:
                projected=list(pool.map(self.project,entries))
        except Exception:
            # Preserve the cursor so a failed archive read is not skipped forever.
            self.failed=True
            print("QoL projection backfill paused: source read failed.",flush=True)
            return
        modified=[]
        for (*_,ident,meta),result in zip(entries,projected):
            if result is None:continue
            classification,p,restricted=result
            if restricted is not None:
                try:
                    self.store.put_json(self.store.bot_key(ident),restricted,public=True)
                except Exception:
                    self.failed=True
                    print("QoL historical restriction paused: record write failed.",flush=True)
                    return
            update={**classification}
            if p is not None:update["recommendationPublic"]=p
            elif "recommendationPublic" in meta:
                # Do not preserve a stale candidate after public provenance is absent,
                # even when an earlier job already restricted the raw record.
                update["recommendationPublic"]=None
            if any(meta.get(k)!=v or k not in meta for k,v in update.items()):
                old={k:meta[k] for k in update if k in meta}
                modified.append((meta,old,tuple(update)))
                meta.update(update)
        if modified:
            previous_at=shard.get("generatedAt")
            shard["generatedAt"]=self.at
            try:
                if len(json.dumps(shard,separators=(",",":"),ensure_ascii=False).encode())>MAX_SHARD_BYTES:
                    raise ValueError("creator shard size limit")
                self.store.put_json(self.store.key("indexes","creators",f"{bucket:02x}.json"),shard,public=True)
            except Exception:
                shard["generatedAt"]=previous_at
                for meta,old,keys in modified:
                    for k in keys:meta.pop(k,None)
                    meta.update(old)
                self.failed=True
                print("QoL projection backfill paused: shard write/size limit.",flush=True)
                return
        self.cursor=entries[-1][:3]
        self.attempted+=len(entries);self.upgraded+=len(modified)
    def finish(self):
        if self.done:return
        # Called only after the entire existing creator shard iterator succeeded.
        self.done=not self.failed and self.attempted<self.limit
        self.store.put_json(self.key,{"schemaVersion":1,"projectionVersion":PROJECTION_VERSION,"cursor":list(self.cursor) if self.cursor else None,
            "done":self.done,"lastRunAt":self.at,"lastAttempted":self.attempted,"lastUpgraded":self.upgraded},public=False)
        self.store.flush_usage(force=True)
        print("QoL archival projection backfill:",self.attempted,"attempted,",self.upgraded,"upgraded; complete pass:",self.done,flush=True)

