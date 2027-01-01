"""Versioned, bounded public candidate samples; piggyback on creator-index pass."""
from collections import Counter, defaultdict
from hashlib import sha256
from datetime import datetime
import heapq
import json
import re
from archive_takedowns import suppressed
from collection_recommendations import OFFICIAL, terms, norm
from public_metadata_enrichment import RULES, classify, snapshot_rows, iso, native_date

CONTRACT = "archive-recommendations-v1"
PREFIX = "indexes/recommendations/v1"
POOL_LIMIT = 150
SHARDS = 64
MAX_SHARD_BYTES = 2 * 1024 * 1024
UUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
THEMES = {r["id"] for r in RULES["categories"]}

def candidate_public(record,books=None):
    """Only one dated trusted public snapshot, never merged lastKnown or imports."""
    if (record.get("status") or {}).get("current") != "public":
        return None
    rows, _ = snapshot_rows(record)
    if not rows:
        return None
    at, source, doc = rows[0]
    # A different, independently observed public source can supply an omitted
    # description. An explicit blank/null in the newest source is not filled.
    # Only derived classification is emitted; provenance remains per field.
    description_evidence = None
    if "description" not in doc:
        for stamp,origin,other in rows[1:]:
            if "description" not in other:continue
            value=other["description"]
            if isinstance(value,str) and value.strip() and len(value)<=16000:
                doc={**doc,"description":value}
                description_evidence={"source":origin,"observedAt":stamp,"historical":True}
            break
    creator = doc.get("creator_username")
    if not isinstance(creator, str) or not creator.strip() or len(creator) > 120:
        creator = None
    fields = {k: doc[k] for k in ("name", "title", "description", "greeting")
              if isinstance(doc.get(k), str) and len(doc[k]) <= 16000}
    if doc.get("definition_visible") is True:
        for k in ("personality", "persona", "scenario"):
            if isinstance(doc.get(k), str) and len(doc[k]) <= 16000:
                fields[k] = doc[k]
    tags = doc.get("tags")
    fields["tags"] = tags if isinstance(tags, list) and len(tags) <= 80 and all(isinstance(t,str) and len(t)<=120 for t in tags) else []
    categories = classify(fields, text_fields=("name","title","description","greeting","personality","persona","scenario"))["categories"]
    words = terms(fields.get("title")) | terms(fields.get("name"))
    # Keep unigrams first, then reproducible phrases; no definition text is stored.
    words = sorted(words, key=lambda t: (len(t.split()),t))[:48]
    result = {"schemaVersion": 1, "observedAt": at, "source": source,
              "creator": creator, "tags": sorted({norm(t) for t in fields["tags"]}&OFFICIAL.keys()),
              "keywords": words, "themes": sorted(categories)}
    # Choose each native date from its freshest attributable observation,
    # matching the timestamp API rather than requiring every field in one row.
    for field,keys in (("createdAt",("createdAt","created_at")),("publishedAt",("publishedAt","published_at")),("nativeUpdatedAt",("updatedAt","updated_at"))):
        date=native_date(rows,keys,record)
        if date:result[field]=date
    if type(doc.get("num_messages")) is int and doc["num_messages"] >= 0:
        result["messages"] = doc["num_messages"]
    from expanded_candidates import enrich
    enrich(record,doc,at,result,books)
    if description_evidence:result["descriptionEvidence"]=description_evidence
    from nsfw_classification import evidence
    saved=evidence(record)
    for key in ("is_nsfw","avatar_is_nsfw"):
        e=saved.get(key,{})
        if e.get("publicVerified") is True and iso(e.get("observedAt")) and type(e.get("value")) is bool:
            result.setdefault("nsfwEvidence",{})[key]={k:e[k] for k in ("value","observedAt","source")}
            continue
        for stamp,origin,d in rows:
            if type(d.get(key)) is bool:
                result.setdefault("nsfwEvidence",{})[key]={"value":d[key],"observedAt":stamp,"source":origin};break
    for stamp,origin,d in rows:
        tags=d.get("tags")
        if isinstance(tags,list) and all(isinstance(t,str) for t in tags):
            result.setdefault("nsfwEvidence",{})["publicNsfwTag"]={"value":any(t.strip().casefold()=="nsfw" for t in tags),"observedAt":stamp,"source":origin};break
    if "is_nsfw" in result.get("nsfwEvidence",{}):result.setdefault("filterEvidence",{})["effectiveNsfw"]=result["nsfwEvidence"]["is_nsfw"]["value"]
    return result

def bucket(key):
    h = 2166136261
    for byte in key.encode("utf-8"):
        h = ((h ^ byte) * 16777619) & 0xffffffff
    return f"{h & (SHARDS-1):02x}"

class CandidateCatalog:
    def __init__(self, keywords):
        self.keywords = set(keywords)
        if len(self.keywords) > 800:
            raise ValueError("Too many recommendation keywords")
        self.keys = {"all:all"} | {"tag:"+x for x in OFFICIAL} | {"keyword:"+x for x in self.keywords} | {"theme:"+x for x in THEMES}
        self.counts = Counter()
        self.pools = defaultdict(lambda: defaultdict(list))
        self.indexed = self.eligible = 0
    def add(self, id, meta):
        self.indexed += 1
        p = meta.get("recommendationPublic")
        if meta.get("status")!="public" or not isinstance(p,dict) or p.get("schemaVersion")!=1 or not UUID.fullmatch(id) or suppressed(id) or not iso(p.get("observedAt")):
            return
        self.eligible += 1
        keys = {"all:all"}
        for field, prefix in (("tags","tag:"),("keywords","keyword:"),("themes","theme:")):
            values = p.get(field)
            if isinstance(values,list):
                keys.update(prefix+v for v in values if isinstance(v,str) and prefix+v in self.keys)
        random_rank = int.from_bytes(sha256(id.encode()).digest()[:8],"big")
        date=iso(p.get("publishedAt")) or iso(p.get("createdAt"))
        recent_rank=datetime.fromisoformat(date.replace("Z","+00:00")).timestamp() if date else None
        for key in keys:
            self.counts[key] += 1
            self._push(key,"relevant",random_rank,id)
            if recent_rank is not None:
                self._push(key,"recent",recent_rank,id)
            messages=p.get("messages")
            if type(messages) is int and messages>=0:
                self._push(key,"lesser-known",-messages,id)
    def _push(self,key,pool,rank,id):
        rows=self.pools[key][pool]; row=(rank,id)
        if len(rows)<POOL_LIMIT: heapq.heappush(rows,row)
        elif row>rows[0]: heapq.heapreplace(rows,row)
    def build(self, at):
        shards={f"{i:02x}":{} for i in range(SHARDS)}
        for key in sorted(self.keys):
            shards[bucket(key)][key]={"matchedIndexed":self.counts[key],
                "pools":{pool:[id for _,id in sorted(self.pools[key][pool],reverse=True)]
                         for pool in ("relevant","recent","lesser-known")}}
        payloads={b:{"schemaVersion":1,"contract":CONTRACT,"snapshot":at,"facets":rows} for b,rows in shards.items()}
        if any(len(json.dumps(p,ensure_ascii=False,separators=(",",":")).encode())>MAX_SHARD_BYTES for p in payloads.values()):
            raise ValueError("Candidate shard exceeds bounded size")
        manifest={"schemaVersion":1,"contract":CONTRACT,"snapshot":at,"generatedAt":at,
                  "coverage":{"indexedRows":self.indexed,"eligiblePublicRows":self.eligible,"incremental":True},
                  "poolLimit":POOL_LIMIT,"shards":SHARDS,"kinds":["all","tag","keyword","theme","creator"],
                  "pools":["relevant","recent","lesser-known"]}
        return manifest,payloads

def publish(store,catalog,at):
    if not catalog.eligible:
        return False
    manifest,shards=catalog.build(at)
    # Fixed bounded keys. Worker rejects mixed snapshot pages. Publish manifest last.
    for b,payload in shards.items():
        store.put_json(store.key(PREFIX,b+".json"),payload,public=False)
    store.put_json(store.key(PREFIX,"manifest.json"),manifest,public=False)
    store.flush_usage(force=True)
    return True

