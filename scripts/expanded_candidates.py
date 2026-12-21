"""Bounded discovery index, populated during the existing tag statistics pass."""
from collections import Counter, defaultdict
from hashlib import sha256
from datetime import datetime
from itertools import combinations
import heapq
import json
import re
from archive_takedowns import suppressed
from collection_recommendations import OFFICIAL, terms, norm
from public_metadata_enrichment import iso, SOURCES
from language_evidence import NAMES, evidence
from entity_timestamps import detected_change

CONTRACT="archive-expanded-candidates-v1"
PREFIX="indexes/recommendations/expanded/v1"
SHARDS=64
MAX_BYTES=4*1024*1024
UUID=re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
FANDOMS={
 "harry-potter":["harry potter","hogwarts","wizarding world"],
 "naruto":["naruto","boruto","konoha"],
 "one-piece":["one piece","straw hat pirates","luffy"],
 "jujutsu-kaisen":["jujutsu kaisen","jjk","呪術廻戦"],
 "demon-slayer":["demon slayer","kimetsu no yaiba","鬼滅の刃"],
 "my-hero-academia":["my hero academia","boku no hero academia","bnha","僕のヒーローアカデミア"],
 "attack-on-titan":["attack on titan","shingeki no kyojin","進撃の巨人"],
 "dragon-ball":["dragon ball","dragonball","ドラゴンボール"],
 "genshin-impact":["genshin impact","genshin","原神"],
 "honkai-star-rail":["honkai star rail","honkai: star rail","崩坏：星穹铁道"],
 "star-wars":["star wars","jedi","sith"],
 "marvel":["marvel","avengers","x-men"],
 "dc-comics":["dc comics","gotham city","justice league"],
 "lord-of-the-rings":["lord of the rings","middle-earth","the hobbit"],
 "pokemon":["pokémon","pokemon","ポケモン"],
 "sonic":["sonic the hedgehog","sonic hedgehog"],
 "undertale":["undertale","deltarune"],
 "five-nights-at-freddys":["five nights at freddy's","fnaf"],
 "hazbin-hotel":["hazbin hotel"],
 "helluva-boss":["helluva boss"],
 "baldurs-gate":["baldur's gate","baldurs gate"],
 "the-witcher":["the witcher","geralt of rivia"],
 "warrior-cats":["warrior cats","warriors cats","thunderclan"],
 "fire-force":["fire force","enen no shouboutai","炎炎ノ消防隊"],
 "one-punch-man":["one punch man","one-punch man","ワンパンマン"],
 "love-and-deepspace":["love and deepspace"],
}
PATTERNS={k:[re.compile(r"(?<!\w)"+re.escape(norm(a))+r"(?!\w)") for a in aliases] for k,aliases in FANDOMS.items()}
PAIR_TAGS=set("fantasy supernatural romantic drama action adventure anime wholesome wlw villain comedy rpg mythical male female".split())&OFFICIAL.keys()
DATE_POOLS={"recently-created":"createdAt","recently-published":"publishedAt","recently-updated":"nativeUpdatedAt","recently-changed":"contentChangedAt","older":"createdAt","refreshed":"observedAt"}
POOLS=["relevant","lesser-known",*DATE_POOLS]
def bucket(key):
    h=2166136261
    for b in key.encode(): h=((h^b)*16777619)&0xffffffff
    return f"{h&63:02x}"
def enrich(record,doc,at,projection):
    # Free text never travels in the expanded index: only exact matched
    # curated fandom IDs and allowlisted vocabulary terms.
    text=[norm(doc[k])[:16000] for k in ("name","title","description") if isinstance(doc.get(k),str)]
    projection["fandoms"]=sorted(k for k,patterns in PATTERNS.items() if any(p.search(t) for t in text for p in patterns))
    desc=terms(doc.get("description"))
    projection["discoveryKeywords"]=sorted(desc,key=lambda t:(len(t.split()),t))[:96]
    projection["languages"]=evidence({k:doc[k] for k in ("name","title","description","tags","language","languageCode") if k in doc})["codes"]
    values=[iso(doc[k]) for k in ("updatedAt","updated_at") if doc.get(k) is not None]
    if values and values[0] and all(v==values[0] for v in values):projection["nativeUpdatedAt"]=values[0]
    change=detected_change(record)
    if change:projection["contentChangedAt"]=change

class ExpandedCatalog:
    def __init__(self,keywords,at):
        self.keywords=set(keywords)
        if len(self.keywords)>800:raise ValueError("too many keywords")
        self.at=at;self.seed=at[:10]
        self.indexed=self.eligible=0;self.counts=Counter();self.heaps=defaultdict(lambda:defaultdict(list))
        self.facet_keys={"all:all"}|{"tag:"+k for k in OFFICIAL}|{"theme:"+k for k in __import__("recommendation_candidates").THEMES}|{"keyword:"+k for k in self.keywords}|{"fandom:"+k for k in FANDOMS}|{"language:"+k for k in NAMES}|{"tag-pair:"+a+"+"+b for a,b in combinations(sorted(PAIR_TAGS),2)}
    def add(self,id,meta):
        self.indexed+=1
        p=meta.get("recommendationPublic")
        if (meta.get("status")!="public" or not isinstance(p,dict) or p.get("schemaVersion")!=1 or
            p.get("source") not in SOURCES or not UUID.fullmatch(id) or suppressed(id) or not iso(p.get("observedAt"))):return
        self.eligible+=1
        keys={"all:all"}
        for field,kind in (("tags","tag"),("themes","theme"),("keywords","keyword"),("discoveryKeywords","keyword"),("fandoms","fandom"),("languages","language")):
            vals=p.get(field)
            if isinstance(vals,list):keys.update(kind+":"+v for v in vals if isinstance(v,str) and kind+":"+v in self.facet_keys)
        tags=sorted(set(v for v in p.get("tags",[]) if isinstance(v,str))&PAIR_TAGS) if isinstance(p.get("tags"),list) else []
        keys.update("tag-pair:"+a+"+"+b for a,b in combinations(tags,2))
        rank=int.from_bytes(sha256((self.seed+id).encode()).digest()[:8],"big")
        dates={pool:iso(p.get(field)) for pool,field in DATE_POOLS.items()}
        messages=p.get("messages")
        for key in keys:
            self.counts[key]+=1
            self.push(key,"relevant",rank,id,None)
            if type(messages) is int and messages>=0:self.push(key,"lesser-known",-messages,id,None)
            for pool,date in dates.items():
                if date:
                    score=datetime.fromisoformat(date).timestamp()
                    self.push(key,pool,-score if pool=="older" else score,id,date)
    def push(self,key,pool,rank,id,date):
        cap=600 if key.startswith(("all:","fandom:","tag:","theme:")) and pool=="relevant" else 300 if pool=="relevant" else 150
        heap=self.heaps[key][pool];item=(rank,id,date)
        if len(heap)<cap:heapq.heappush(heap,item)
        elif item>heap[0]:heapq.heapreplace(heap,item)
    def build(self):
        shards={f"{i:02x}":{} for i in range(SHARDS)}
        for key in sorted(self.facet_keys):
            if not self.counts[key]:continue
            shards[bucket(key)][key]={"matchedIndexed":self.counts[key],"pools":{pool:[[i,d] for _,i,d in sorted(self.heaps[key][pool],reverse=True)] for pool in POOLS}}
        payloads={b:{"contract":CONTRACT,"schemaVersion":1,"snapshot":self.at,"facets":entries} for b,entries in shards.items()}
        sizes=[len(json.dumps(p,separators=(",",":")).encode()) for p in payloads.values()]
        if max(sizes)>MAX_BYTES or sum(sizes)>64*1024*1024:raise ValueError("expanded shard exceeds size limit")
        return {"contract":CONTRACT,"schemaVersion":1,"snapshot":self.at,"generatedAt":self.at,"shards":SHARDS,"poolLimit":600,"coverage":{"indexedRows":self.indexed,"eligiblePublicRows":self.eligible,"incremental":True},"kinds":["all","tag","tag-pair","keyword","theme","fandom","language"],"pools":POOLS,"datePools":DATE_POOLS,"fandoms":FANDOMS,"pairTags":sorted(PAIR_TAGS)},payloads

def publish(store,catalog):
    if not catalog.eligible:return False
    m,shards=catalog.build()
    for b,payload in shards.items():store.put_json(store.key(PREFIX,b+".json"),payload,public=False)
    store.put_json(store.key(PREFIX,"manifest.json"),m,public=False)
    store.flush_usage(force=True)
    return True
