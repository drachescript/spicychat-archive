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
from public_metadata_enrichment import iso, SOURCES, native_iso
from language_evidence import NAMES, evidence
from entity_timestamps import detected_change

CONTRACT="archive-expanded-candidates-v1"
PREFIX="indexes/recommendations/expanded/v1"
SHARDS=64
MAX_BYTES=4*1024*1024
TOPIC_LIMIT=8192
TOPIC_HASH=re.compile(r"[0-9a-f]{16}(?:[0-9a-f]{48})?")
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
 "bleach":["bleach anime","soul society","ichigo kurosaki"],
 "chainsaw-man":["chainsaw man","チェンソーマン"],
 "blue-lock":["blue lock","ブルーロック"],
 "haikyuu":["haikyuu","haikyu","ハイキュー"],
 "hunter-x-hunter":["hunter x hunter","hunter × hunter","hxh"],
 "bungo-stray-dogs":["bungo stray dogs","bungou stray dogs"],
 "black-butler":["black butler","kuroshitsuji"],
 "death-note":["death note","デスノート"],
 "fairy-tail":["fairy tail","フェアリーテイル"],
 "fullmetal-alchemist":["fullmetal alchemist","full metal alchemist"],
 "avatar-last-airbender":["avatar the last airbender","avatar: the last airbender","legend of korra"],
 "arcane":["league of legends","arcane league of legends","piltover","zaun"],
 "dead-by-daylight":["dead by daylight","dbd"],
 "resident-evil":["resident evil","biohazard"],
 "final-fantasy":["final fantasy"],
 "the-elder-scrolls":["elder scrolls","skyrim"],
 "minecraft":["minecraft"],
 "undertale-yellow":["undertale yellow"],
 "honkai-impact":["honkai impact","崩坏3"],
 "zenless-zone-zero":["zenless zone zero","绝区零"],
 "twisted-wonderland":["twisted wonderland"],
 "the-amazing-digital-circus":["the amazing digital circus","tadc"],
 "murder-drones":["murder drones"],
 "transformers":["transformers","autobots","decepticons"],
 "stranger-things":["stranger things"],
 "percy-jackson":["percy jackson","camp half-blood"],
 "the-hunger-games":["the hunger games","panem"],
 "game-of-thrones":["game of thrones","house of the dragon","westeros"],
}
PATTERNS={k:[re.compile(r"(?<!\w)"+re.escape(norm(a))+r"(?!\w)") for a in aliases] for k,aliases in FANDOMS.items()}
PAIR_TAGS=set("fantasy supernatural romantic drama action adventure anime wholesome wlw villain comedy rpg mythical male female".split())&OFFICIAL.keys()
DATE_POOLS={"recent":"recentAt","recently-effective-updated":"effectiveUpdatedAt","recently-effective-changed":"effectiveContentChangeAt","recently-effective-updated-lower-bound":"effectiveUpdatedAtLowerBound","recently-effective-changed-lower-bound":"effectiveContentChangeAtLowerBound","recently-created":"createdAt","recently-published":"publishedAt","recently-updated":"nativeUpdatedAt","recently-changed":"contentChangedAt","older":"createdAt","refreshed":"observedAt"}
POOLS=["relevant","lesser-known",*DATE_POOLS]
def bucket(key):
    h=2166136261
    for b in key.encode(): h=((h^b)*16777619)&0xffffffff
    return f"{h&63:02x}"
def attachment_evidence(doc,at,books):
    items=doc.get("lorebooks")
    if not isinstance(items,list):return None
    if not items and doc.get("has_lorebooks") is False:return {"coverage":"explicit-none-observed"}
    if not items:return None
    dates=[None,None]
    for item in items[:32]:
        raw=item if isinstance(item,str) else (item.get("lorebook_id") or item.get("lorebookId") or (item.get("id") if item.get("type") in (None,"lorebook") else None)) if isinstance(item,dict) else None
        if not isinstance(raw,str) or suppressed(raw):continue
        pair=books.get(raw)
        if not pair:continue
        for idx,date in enumerate(pair):
            if date and datetime.fromisoformat(date)<=datetime.fromisoformat(at):dates[idx]=max(filter(None,(date,dates[idx])),key=datetime.fromisoformat)
    # Only dates from a public book observed no later than the association.
    # Never store IDs or hashes of attachment IDs in public creator shards.
    return {"coverage":"partial-historical","publicUpdateBound":dates[0],"publicChangeBound":dates[1]}

def public_book_dates(index):
    if not isinstance(index,dict) or index.get("schemaVersion")!=1 or not iso(index.get("generatedAt")):return {}
    rows=index.get("lorebooks")
    if not isinstance(rows,list) or len(rows)>50000:return {}
    def updated(row):
        evidence=row.get("nativeDateEvidence")
        if isinstance(evidence,dict) and isinstance(evidence.get("updatedAt"),dict):return native_iso(evidence["updatedAt"].get("value"))
        return native_iso(row.get("updatedAt"))
    return {r["id"]:(updated(r),iso(r.get("publicContentChangedAt")))
        for r in rows if isinstance(r,dict) and r.get("status")=="public" and isinstance(r.get("id"),str)
        and UUID.fullmatch(r["id"]) and not suppressed(r["id"])}

def projection_dates(p):
    dates={pool:iso(p.get(field)) for pool,field in DATE_POOLS.items()}
    dates["recent"]=dates["recently-published"] or dates["recently-created"]
    evidence=p.get("attachmentEvidence") or {}
    for direct,effective,lower,idx in (("recently-updated","recently-effective-updated","recently-effective-updated-lower-bound",0),
        ("recently-changed","recently-effective-changed","recently-effective-changed-lower-bound",1)):
        dates[effective]=None
        dates[lower]=dates[direct]
        if evidence.get("coverage")=="explicit-none-observed":
            dates[effective]=dates[direct]
        elif evidence.get("coverage")=="partial-historical":
            at=iso(p.get("observedAt"))
            date=iso(evidence.get("publicUpdateBound" if idx==0 else "publicChangeBound"))
            if at and date and datetime.fromisoformat(date)<=datetime.fromisoformat(at):
                dates[lower]=max(filter(None,(date,dates[lower])),key=datetime.fromisoformat)
    return dates

def enrich(record,doc,at,projection,books=None):
    # Free text never travels in the expanded index: only exact matched
    # curated fandom IDs and allowlisted vocabulary terms.
    fields=("name","title","description","greeting")+(("personality","persona","scenario") if doc.get("definition_visible") is True else ())
    text=[norm(doc[k])[:16000] for k in fields if isinstance(doc.get(k),str)]
    projection["fandoms"]=sorted(k for k,patterns in PATTERNS.items() if any(p.search(t) for t in text for p in patterns))
    desc=terms(doc.get("description"))
    extra=set().union(*(terms(doc.get(k)) for k in fields if k not in ("name","title","description")))
    projection["discoveryKeywords"]=sorted(desc,key=lambda t:(len(t.split()),t))[:96]
    projection["projectionVersion"]=3
    projection["contentKeywordHashes"]=[sha256(t.encode()).hexdigest()[:16] for t in sorted(extra-desc,key=lambda t:(len(t.split()),t))[:32]]
    attachment=attachment_evidence(doc,at,books or {})
    if attachment:projection["attachmentEvidence"]=attachment
    projection["languages"]=evidence({k:doc[k] for k in ("name","title","description","tags","language","languageCode") if k in doc})["codes"]
    change=detected_change(record)
    if change:projection["contentChangedAt"]=change

class ExpandedCatalog:
    def __init__(self,keywords,at):
        self.keywords=set(keywords)
        self.keyword_hashes={digest:k for k in self.keywords for digest in (sha256(k.encode()).hexdigest(),sha256(k.encode()).hexdigest()[:16])}
        if len(self.keywords)>800:raise ValueError("too many keywords")
        self.at=at;self.seed=at[:10];self.evidence_counts=Counter();self.seen=set()
        self.topic_heap=[];self.topic_keys=set();self.topic_overflow=False
        self.indexed=self.eligible=0;self.counts=Counter();self.heaps=defaultdict(lambda:defaultdict(list))
        self.facet_keys={"all:all"}|{"tag:"+k for k in OFFICIAL}|{"theme:"+k for k in __import__("recommendation_candidates").THEMES}|{"keyword:"+k for k in self.keywords}|{"fandom:"+k for k in FANDOMS}|{"language:"+k for k in NAMES}|{"tag-pair:"+a+"+"+b for a,b in combinations(sorted(PAIR_TAGS),2)}
    def topic(self,digest):
        # Select a deterministic bounded set of exact lexical hashes, independent
        # of creator order and popularity. Threshold only decreases; a final
        # retained term has been sampled from its first occurrence.
        key="topic:"+digest
        if key in self.topic_keys:return key
        score=int(digest,16)
        if len(self.topic_heap)>=TOPIC_LIMIT:
            self.topic_overflow=True
            if score>=-self.topic_heap[0][0]:return None
            _,old=heapq.heappop(self.topic_heap)
            self.topic_keys.remove(old);self.heaps.pop(old,None);self.counts.pop(old,None)
        heapq.heappush(self.topic_heap,(-score,key));self.topic_keys.add(key)
        return key

    def add(self,id,meta):
        self.indexed+=1
        p=meta.get("recommendationPublic")
        if (meta.get("status")!="public" or not isinstance(p,dict) or p.get("schemaVersion")!=1 or
            p.get("source") not in SOURCES or not UUID.fullmatch(id) or suppressed(id) or not iso(p.get("observedAt"))):return
        if id in self.seen:return
        self.seen.add(id)
        self.eligible+=1
        keys={"all:all"}
        for field,kind in (("tags","tag"),("themes","theme"),("keywords","keyword"),("discoveryKeywords","keyword"),("fandoms","fandom"),("languages","language")):
            vals=p.get(field)
            if isinstance(vals,list):keys.update(kind+":"+v for v in vals if isinstance(v,str) and kind+":"+v in self.facet_keys)
        keys.update("keyword:"+self.keyword_hashes[h] for h in (p.get("contentKeywordHashes") or []) if isinstance(h,str) and h in self.keyword_hashes)
        digests=set()
        for field in ("keywords","discoveryKeywords"):
            vals=p.get(field)
            if isinstance(vals,list):
                digests.update(sha256(norm(v).encode()).hexdigest()[:16] for v in vals if isinstance(v,str) and v)
        digests.update(h[:16] for h in (p.get("contentKeywordHashes") or []) if isinstance(h,str) and TOPIC_HASH.fullmatch(h))
        for digest in sorted(digests):
            key=self.topic(digest)
            if key:keys.add(key)
        # A later term in this row may evict an earlier one.
        keys={k for k in keys if not k.startswith("topic:") or k in self.topic_keys}
        tags=sorted(set(v for v in p.get("tags",[]) if isinstance(v,str))&PAIR_TAGS) if isinstance(p.get("tags"),list) else []
        keys.update("tag-pair:"+a+"+"+b for a,b in combinations(tags,2))
        rank=int.from_bytes(sha256((self.seed+id).encode()).digest()[:8],"big")
        dates=projection_dates(p)
        self.evidence_counts.update(pool for pool,date in dates.items() if date)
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
        cap=600 if key.startswith(("all:","fandom:","tag:","theme:")) and pool=="relevant" else 300 if pool=="relevant" or key.startswith(("all:","fandom:")) else 150
        if key.startswith("topic:"):cap=100 if pool=="relevant" else 20
        heap=self.heaps[key][pool];item=(rank,id,date)
        if len(heap)<cap:heapq.heappush(heap,item)
        elif item>heap[0]:heapq.heapreplace(heap,item)
    def build(self):
        shards={f"{i:02x}":{} for i in range(SHARDS)}
        for key in sorted(self.facet_keys|self.topic_keys):
            if not self.counts[key]:continue
            shards[bucket(key)][key]={"matchedIndexed":self.counts[key],"pools":{pool:[[i,d] for _,i,d in sorted(self.heaps[key][pool],reverse=True)] for pool in POOLS}}
        payloads={b:{"contract":CONTRACT,"schemaVersion":1,"snapshot":self.at,"facets":entries} for b,entries in shards.items()}
        sizes=[len(json.dumps(p,separators=(",",":")).encode()) for p in payloads.values()]
        while max(sizes)>MAX_BYTES or sum(sizes)>64*1024*1024:
            trimmed=False
            for payload in payloads.values():
                for key,entry in payload["facets"].items():
                    floor=5 if key.startswith("topic:") else 50
                    for pool,rows in entry["pools"].items():
                        if len(rows)>floor:entry["pools"][pool]=rows[:max(floor,len(rows)//2)];trimmed=True
            if not trimmed:raise ValueError("expanded shard exceeds size limit")
            sizes=[len(json.dumps(p,separators=(",",":")).encode()) for p in payloads.values()]
        return {"contract":CONTRACT,"schemaVersion":1,"snapshot":self.at,"generatedAt":self.at,"shards":SHARDS,"poolLimit":600,"coverage":{"indexedRows":self.indexed,"eligiblePublicRows":self.eligible,"incremental":True,"dateEvidenceRows":dict(self.evidence_counts),"completeCatalog":self.indexed==self.eligible,"attachmentSemantics":"complete only for explicit none; lower bounds historical and partial"},"kinds":["all","tag","tag-pair","keyword","theme","fandom","language","creator","topic"],"topic":{"normalization":"NFKC lowercase whitespace","match":"bounded-exact-lexical-hash","selectedTerms":len(self.topic_keys),"termLimit":TOPIC_LIMIT,"selectionTruncated":self.topic_overflow,"relevantLimit":100,"otherPoolLimit":20},"pools":POOLS,"datePools":DATE_POOLS,"fandoms":FANDOMS,"pairTags":sorted(PAIR_TAGS)},payloads

def publish(store,catalog):
    if not catalog.eligible:return False
    m,shards=catalog.build()
    for b,payload in shards.items():store.put_json(store.key(PREFIX,b+".json"),payload,public=False)
    store.put_json(store.key(PREFIX,"manifest.json"),m,public=False)
    store.flush_usage(force=True)
    return True
