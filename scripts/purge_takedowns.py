#!/usr/bin/env python3
"""Remove suppressed public records without displaying, saving or logging their contents."""
import argparse
import gzip
import json
from collections import Counter
from urllib.request import Request,urlopen
import os
from archive_takedowns import HASHES,contains_id,redact,suppressed
from archive import load_config
from storage_r2 import R2ArchiveStore

def purge(store, *, extended=False):
    counts=Counter(); touched=[]
    def remove(key):
        store.s3.delete_object(Bucket=store.bucket,Key=key)
        if store.exists(key): raise RuntimeError("takedown object remains")
        counts["deleted"]+=1;touched.append(key)
    def scrub(key):
        # Use authenticated existing storage. Never render, download locally,
        # archive or print record bodies. Only write the surviving unrelated rows.
        raw=store.get_bytes(key)
        if raw is None:return
        if raw[:2]==b"\x1f\x8b":raw=gzip.decompress(raw)
        if key.endswith(".txt"):
            text=raw.decode("utf-8"); cleaned="".join(x for x in text.splitlines(keepends=True) if not contains_id(x))
            if cleaned!=text:
                store.put_bytes(key,cleaned.encode(),content_type="text/plain; charset=utf-8",gzip_content=True,cache_control="no-store")
                counts["redacted"]+=1;touched.append(key)
            return
        if not key.endswith((".json",".json.gz")):return
        doc=json.loads(raw); clean,changed=redact(doc)
        if changed:
            if clean is None: remove(key)
            else:
                # Preserve queue encoding for the existing import reader.
                if key.endswith(".json.gz"):
                    store.s3.put_object(Bucket=store.bucket,Key=key,Body=gzip.compress(json.dumps(clean,ensure_ascii=False,separators=(",",":")).encode()),ContentType="application/gzip",CacheControl="no-store")
                else:store.put_json(key,clean,public=not key.startswith("_"))
                counts["redacted"]+=1;touched.append(key)
        counts["scanned"]+=1
    # Aggregate names have no bot IDs to redact; invalidate the full catalog
    # on an authorized takedown, then let the normal guarded publisher rebuild.
    if HASHES:
        for aggregate_key in ('indexes/name-catalog.json', 'indexes/collection-recommendations.json'):
            if store.exists(aggregate_key): remove(aggregate_key)
    # Highest priority: delete canonical objects without reading their bodies.
    for prefix in sorted(set(HASHES.values())):
        for key in store._list_keys("bots/"+prefix+"/"):
            if contains_id(key):remove(key)
    # Locate immutable original discovery snapshots before erasing their locators.
    for prefix in sorted(set(HASHES.values())):
        key="indexes/discovery/"+prefix+".json"
        doc=store.get_json(key,{}) or {}
        for id,shard in (doc.get("bots") or {}).items():
            if suppressed(id) and isinstance(shard,str) and shard.startswith("discovery/shards/") and shard.endswith(".json") and ".." not in shard:
                scrub(shard)
        scrub(key)
    # Public indexes, historic rankings and private transient queue data can
    # retain copies. First pass removes all current derived index rows.
    for prefix in ("indexes/","_meta/","_imports/","_submissions/"):
        for key in store._list_keys(prefix):
            if contains_id(key):remove(key)
            elif key!=store.usage_key and key.endswith((".json",".json.gz",".txt")):scrub(key)
    if extended:
        for prefix in ("discovery/shards/","rankings/","lorebooks/","rulebooks/"):
            for key in store._list_keys(prefix):
                if contains_id(key):remove(key)
                elif key.endswith((".json",".json.gz")):scrub(key)
    # Cache purge is best effort with the existing zone API credentials; no
    # content is fetched from the public endpoint to verify a deletion.
    print(json.dumps({"phase":"extended" if extended else "primary","counts":dict(counts)},sort_keys=True),flush=True)
    return touched,counts
def purge_cache(keys):
    token=os.getenv("CLOUDFLARE_API_TOKEN")
    if not token: return False
    base="https://api.cloudflare.com/client/v4/"
    def call(path,payload=None):
        req=Request(base+path,headers={"Authorization":"Bearer "+token,"Content-Type":"application/json"},data=json.dumps(payload).encode() if payload is not None else None)
        with urlopen(req,timeout=30) as r:return json.load(r)
    try:
        zones=call("zones?name=drache.uk")
        if not zones.get("success") or len(zones.get("result",[]))!=1:return False
        zone=zones["result"][0]["id"]
        # Purge everything on the owner zone only when explicitly authorized?
        # Use exact affected storage URLs instead; avoid impacting other sites.
        urls=["https://data.spicychatarchive.drache.uk/"+key for key in dict.fromkeys(keys)]
        for i in range(0,len(urls),30):
            if not call("zones/"+zone+"/purge_cache",{"files":urls[i:i+30]}).get("success"):return False
        return True
    except Exception:return False
def main():
    p=argparse.ArgumentParser();p.add_argument("--extended",action="store_true");args=p.parse_args()
    store=R2ArchiveStore(load_config())
    if store.bucket!="spicychat-archiv":raise RuntimeError("unexpected bucket")
    keys,counts=purge(store,extended=args.extended)
    # Direct canonical deletion deliberately bypasses the old ledger. Refresh
    # actual object inventory, not a guessed storage decrement.
    store.recalculate_usage()
    print("Cache invalidation: "+("confirmed" if purge_cache(keys) else "not confirmed"),flush=True)
if __name__=="__main__":main()
