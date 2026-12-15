"""Bounded, resumable public creation research; never calls SpicyChat."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import time

from character_optimization_research import Stats, VERSION, publishable_counts
from lorebook_context_research import evidence as lorebook_context_evidence
ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/"data"
SHARDS=[(k,f"{i:02x}") for i in range(256) for k in ("chatbot","lorebook","rulebook")]
PREFIX={"chatbot":"bots","lorebook":"lorebooks","rulebook":"rulebooks"}
KEY_RE=re.compile(r"^[a-z]+/[0-9a-f]{2}/[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\.json$")
def now():return datetime.now(timezone.utc).isoformat().replace("+00:00","Z")
def load(p):return json.loads(p.read_text(encoding="utf-8"))
def atomic(p,x):
    tmp=p.with_suffix(".tmp");tmp.write_text(json.dumps(x,indent=2,ensure_ascii=False,allow_nan=False)+"\n",encoding="utf-8");tmp.replace(p)
def quota_budget(status,config,requested,*,ceiling=30000):
    u=status.get("usage") or {};g=(config.get("storage") or {}).get("quota_guard") or {}
    if status.get("selectedMode")!="r2" or status.get("r2ReadAllowed") is not True:return 0
    if not all(type(u.get(k)) is int and u[k]>=0 for k in ("classA","classB","storageBytes")):return 0
    if u["classA"]+50000>=int(g.get("class_a_pause") or 950000) or u["storageBytes"]+100000000>=int(g.get("storage_pause_bytes") or 9400000000):return 0
    return max(0,min(ceiling,requested,(int(g.get("class_b_pause") or 6000000)-u["classB"]-500000)//4))
def inventory(store,kind,shard):
    prefix=store.key(PREFIX[kind],shard)+"/";token=None;out=[]
    for _ in range(100):
        kw={"Bucket":store.bucket,"Prefix":prefix,"MaxKeys":1000}
        if token:kw["ContinuationToken"]=token
        page=store.s3.list_objects_v2(**kw)
        for x in page.get("Contents") or []:
            k=x["Key"]
            if KEY_RE.fullmatch(k) and k.startswith(prefix):out.append((k,str(x.get("ETag") or "")))
        if not page.get("IsTruncated"):return sorted(out)
        token=page.get("NextContinuationToken")
        if not token:raise RuntimeError("Incomplete shard inventory")
    raise RuntimeError("Shard inventory limit exceeded")
def digest(items):
    return hashlib.sha256(json.dumps(items,separators=(",",":")).encode()).hexdigest()
def merge(c,other):c.update(other)
def read_shard(store,key):
    obj=store.get_json(key,None)
    if obj is None:return None
    if obj.get("analysisVersion")!=VERSION:return None
    if not isinstance(obj.get("counts"),dict) or type(obj.get("records")) is not int:raise ValueError("Invalid research checkpoint")
    return obj
def analyze_shard(store,kind,shard,items,old,tokenizers,deadline,budget):
    # ETag comparison avoids repeated full record reads on unchanged shards.
    fp=digest(items)
    if old and old.get("fingerprint")==fp:return old,0,False
    # Changed shard recomputed atomically; never subtract stale aggregate values.
    # Per-shard checkpoints contain aggregate counts only.
    if len(items)>budget or time.monotonic()>=deadline:return None,0,False
    def one(item):
        k,_=item; r=store.get_json(k,None)
        if not isinstance(r,dict):raise RuntimeError("Missing record during inventory snapshot")
        stats=Stats(tokenizers=tokenizers)
        try:stats.record(kind,r)
        except (TypeError, ValueError, AttributeError, RecursionError, UnicodeError):
            stats=Stats();stats.add(kind+"/unknown","malformedRecords")
        return stats.c
    c=Counter()
    with ThreadPoolExecutor(max_workers=6) as pool:
        for result in pool.map(one,items):merge(c,result)
    return {"analysisVersion":VERSION,"fingerprint":fp,"records":len(items),"counts":publishable_counts(c)},len(items),True
def relationship_counts(store,tokenizers):
    # Only explicitly observed relationships; IDs and content stay in process.
    c=Counter(); rows=load(DATA/"public-relationships.json").get("observations",[])
    seen=set()
    for row in rows[:200]:
        b=row.get("bot") or {};book=row.get("book") or {};bid=b.get("id");lid=book.get("id");kind=book.get("type")
        if kind not in ("lorebook","rulebook"):continue
        pair=(bid,kind,lid)
        if pair in seen:continue
        seen.add(pair);c["relationships/"+kind+"/observed"]+=1
        if not all(isinstance(x,str) and re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}",x) for x in (bid,lid)):continue
        bot=store.get_json(store.key("bots",bid[:2],bid+".json"),None)
        bk=store.get_json(store.key(PREFIX[kind],lid[:2],lid+".json"),None)
        if not isinstance(bot,dict) or not isinstance(bk,dict):continue
        bs=Stats();a=bs.bot(bot);d=bs.record(kind,bk)
        if not a or not d:continue
        c["relationships/"+kind+"/pairsWithText"]+=1
        st=Stats();st.overlaps("relationships/"+kind,[*a.values(),*d[:80]])
        # Only cross-creation overlap, not within one creation.
        from character_optimization_research import units
        shared=set().union(*(units(v) for v in a.values())) & set().union(*(units(v) for v in d[:80]))
        if shared:c["relationships/"+kind+"/crossCreationOverlapPairs"]+=1;c["relationships/"+kind+"/crossCreationExactUnits"]+=len(shared)
    return c
def select_public_lorebook_sample(rows, limit=384):
    """Stable hash-ranked sample; no attachment requirement or popularity bias."""
    ids={str(row.get("id") or "").lower() for row in rows
         if isinstance(row,dict) and row.get("status")=="public"
         and type(row.get("numEntries")) is int and row["numEntries"]>0}
    ids={x for x in ids if re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}",x)}
    return len(ids), sorted(ids,key=lambda x:hashlib.sha256(("activation-v2:"+x).encode()).digest())[:max(0,min(384,limit))]

def public_lorebook_activation(store,tokenizers):
    from character_optimization_research import lorebook_activation_sample
    payload=store.get_json(store.key("indexes","lorebooks.json"),None)
    if not isinstance(payload,dict) or not isinstance(payload.get("lorebooks"),list):
        raise RuntimeError("Public Lorebook index unavailable; keep last research publication")
    population, ids=select_public_lorebook_sample(payload["lorebooks"])
    c=Counter();p="activationSample/activeLorebook/"
    c[p+"eligibleIndexedBooks"]=population
    c[p+"selectedBooks"]=len(ids)
    def one(lid):
        r=store.get_json(store.key("lorebooks",lid[:2],lid+".json"),None)
        if not isinstance(r,dict) or r.get("id")!=lid:
            return Counter({p+"unreadableBooks":1})
        try:
            return lorebook_activation_sample(r,tokenizers)
        except (TypeError,ValueError,AttributeError,RecursionError,UnicodeError):
            return Counter({p+"unreadableBooks":1})
    with ThreadPoolExecutor(max_workers=6) as pool:
        for counts in pool.map(one,ids):c.update(counts)
    return c

def catalog_metadata(store,tokenizers):
    stats=Stats(tokenizers=tokenizers)
    payload=store.get_json(store.key("indexes","rulebooks.json"),{}) or {}
    for row in payload.get("rulebooks") or []:
        if not isinstance(row,dict) or row.get("contentSaved") is not False:continue
        group="active" if row.get("status")=="public" else "archived" if row.get("status")=="not-public" else "unknown"
        p="rulebookCatalogOnly/"+group
        stats.add(p,"records")
        for f in ("name","description"):
            from character_optimization_research import text
            stats.field(p+"/"+f,text(row.get(f)))
        for f in ("numRules","numBots","numVisibleMeters"):
            if type(row.get(f)) is int and row[f]>=0:stats.measure(p,f,row[f])
    return stats.c

def aggregate_report(state,counts,version):
    coverage={"analyzedRecords":sum(x["records"] for x in state["shards"].values()),"complete":len(state["shards"])==len(SHARDS),"shardsAnalyzed":len(state["shards"]),"shardsTotal":len(SHARDS),"source":"stored public Archive objects","byCreationType":{k:sum(v["records"] for p,v in state["shards"].items() if p.startswith(k+"/")) for k in PREFIX},"rulebookCatalogOnlyListings":sum(v for k,v in counts.items() if k.startswith("rulebookCatalogOnly/") and k.endswith("/records")),"malformedRecords":sum(v for k,v in counts.items() if k.endswith("/malformedRecords"))}
    if (DATA/"archive-coverage.json").exists():
        audit=load(DATA/"archive-coverage.json")
        coverage["inventoryReference"]={k:audit.get(k) for k in ("generatedAt","observedDiscoveryIds","storedBotFileIds")}
    return {"schemaVersion":1,"generatedAt":now(),"researchStatus":"complete-pass" if coverage["complete"] else "partial","coverage":coverage,"counts":publishable_counts(counts),"analysisVersion":VERSION,"tokenizerLibraryVersion":version,"lorebookContextEvidence":lorebook_context_evidence()}
def context_evidence():
    return {
        "id":"native-context-behavior",
        "evidenceType":"support-statement-reported-by-project-owner",
        "confirmedBehavior":{
            "chatModelTokenizers":"vary-by-model; some shared",
            "creatorFields":"support reports all fields except title",
            "creatorPlaceholders":"counted before substitution",
            "chatPlaceholders":"counted after substitution",
            "chatbotAndPersona":"added at chat initialization",
            "lorebookAndRulebook":"dynamically added and removed as needed; maximum allocation limited"
        },
        "personaLorebooks":lorebook_context_evidence(),
        "unknown":["exact tokenizer identities and creator tokenizer selection",
                   "explicit name and tag inclusion; alternate greeting handling",
                   "archived token_count provenance and matching measurement scope",
                   "exact dynamic budgets, provisional shared Persona/Chatbot Lorebook allocation, numeric caps, model/tier/context dependence",
                   "activation and eviction granularity, ordering and retention",
                   "system, memory and other reserved overhead; remaining conversation capacity"],
        "measurements":{
            "creationTokens":"native reported count or explicitly labeled local estimate",
            "initialContext":"chatbot and persona at initialization; not a persistence guarantee",
            "potentialLorebookTokens":"stored entry text total; not active usage",
            "potentialRulebookTokens":"stored rule text total; not active usage",
            "activeLorebookTokens":None,"activeRulebookTokens":None,
            "availableConversationContext":None
        },
        "note":"Support clarification reported by project owner, not a corpus measurement or independently verified runtime trace. Do not infer permanent inclusion, allocation size or exact native counts."
    }

def apply_context_evidence(g):
    g["researchFindings"]=[x for x in g.get("researchFindings",[]) if x.get("id")!="native-context-behavior"]+[context_evidence()]
    obsolete="Native tokenizer, field scope and substitution behavior are not confirmed."
    limitation="Support reports model-dependent tokenizers, creator fields except title, pre-substitution creator counting, post-substitution chat counting, and limited dynamic Lorebook/Rulebook allocation. Exact encodings, creator tokenizer, specific field inclusion, archived metric scope and context caps remain unknown."
    g["limitations"]=list(dict.fromkeys([x for x in g.get("limitations",[]) if x!=obsolete]+[limitation]))
    for r in g["recommendations"]:
        if r["id"]=="budget":
            r["description"]="Distinguish native creation count, initial chatbot/persona content, potential Lorebook/Rulebook content, and actual dynamic inclusion. Never sum potential content as permanently occupied context or estimate remaining context without measured allocations. For Persona and Chatbot Lorebooks, offer a provisional combined budget scenario; deduplicate only matching native book and entry identities, track both origins, and keep precedence and separator cost unknown unless supplied."
        if r["id"]=="rulebook":
            r["description"]="Flag similar rules; never automatically merge conditions, priorities, thresholds or state effects. Keep critical character behavior in the core definition where appropriate; support reports dynamic Rulebook inclusion, with exact activation and eviction unknown."
    return g

def compact(guide,report):
    c=report["counts"];g=dict(guide)
    g.update(guideVersion=int(guide["guideVersion"])+1,generatedAt=report["generatedAt"],researchStatus=report["researchStatus"],datasetCoverage=report["coverage"])
    fields={};langs=set()
    for k,v in c.items():
        parts=k.split("/")
        if len(parts)==4 and parts[-2:]==["characters","count"]:continue
        if len(parts)>=5 and parts[-2:]==["characters","count"]:
            p="/".join(parts[:-2]);n=v
            fields[p]={"samples":n,"meanCharacters":round(c.get(p+"/characters/sum",0)/n,2)}
            for method in ("estimate/qol","estimate/char4","tokenizer/cl100k_base","tokenizer/o200k_base"):
                m=c.get(p+"/"+method+"/count",0)
                if m:fields[p][method]={"samples":m,"mean":round(c.get(p+"/"+method+"/sum",0)/m,2)}
        if "/languages/" in k and not k.endswith("/unknown") and v:langs.add(k.split("/")[-1])
    g["fieldStatistics"]=fields;g["supportedLanguages"]=sorted(langs)
    methods=[]
    for method in guide["tokenEstimationMethods"]:
        m=dict(method)
        if m["id"] in ("qol-blend","char4"):
            name="qol" if m["id"]=="qol-blend" else "char4"
            comparisons={}
            for ref in ("cl100k_base","o200k_base"):
                suffix=f"/benchmark/{ref}/{name}/all/n"
                roots=[k[:-2] for k in c if k.startswith("chatbot/") and "/combinedAvailableFields/" in k and k.endswith(suffix)]
                n=sum(c.get(p+"/n",0) for p in roots)
                if n:comparisons[ref]={"samples":n,"meanAbsoluteError":round(sum(c.get(p+"/absoluteError",0) for p in roots)/n,3),"meanSignedError":round(sum(c.get(p+"/signedError",0) for p in roots)/n,3),"reference":"known tokenizer, not native","scope":"combined available chatbot fields"}
            m["accuracy"]=comparisons or None
        methods.append(m)
    g["tokenEstimationMethods"]=methods
    for rec in g["recommendations"]:
        rec["estimatedSavings"]=None
        if rec["id"]=="whitespace":
            measured={}
            for ref in ("cl100k_base","o200k_base"):
                suffix="/savings/"+ref+"/trailingWhitespaceSamples"
                roots=[k[:-len(suffix)] for k in c if k.endswith(suffix) and "/combinedAvailableFields" not in k and "/history/" not in k]
                n=sum(c.get(p+suffix,0) for p in roots)
                if n:measured[ref]={"samples":n,"meanNonnegativeTokenReduction":round(sum(c.get(p+"/savings/"+ref+"/trailingWhitespace",0) for p in roots)/n,3),"scope":"candidate trailing-space cleanup, before semantic review"}
            rec["estimatedSavings"]=measured or None
    g["researchFindings"]=[{"id":"coverage","analyzedRecords":report["coverage"]["analyzedRecords"],"note":"Stored records, including metadata-only records; not all known IDs."},{"id":"quality","note":"No quality or model-behavior outcomes measured."}]
    p="activationSample/activeLorebook/"
    n=c.get(p+"entriesPerExactKeyword/count",0)
    if n:
        g["researchFindings"].append({"id":"lorebook-lexical-activation-sample",
            "eligibleIndexedBooks":c.get(p+"eligibleIndexedBooks",0),
            "selectedBooks":c.get(p+"selectedBooks",0),
            "unreadableBooks":c.get(p+"unreadableBooks",0),
            "booksWithEntries":c.get(p+"booksWithEntries",0),"keywordGroups":n,
            "sharedKeywordGroups":c.get(p+"sharedKeywordGroups",0),
            "meanEntriesPerExactKeyword":round(c.get(p+"entriesPerExactKeyword/sum",0)/n,2),
            "meanEstimatedEntryTokensPerKeyword":round(c.get(p+"entryTokenSum/qol/sum",0)/n,2),
            "note":"Stable hash-ranked sample of up to 384 indexed public Lorebooks, first 200 entries and 20 keywords per entry; exact normalized keyword match only, sum of entry token estimates, not native activation or runtime context cost."})
    prefix="lorebookContextMetadataSample/"
    meta={k[len(prefix):]:v for k,v in c.items() if k.startswith(prefix)}
    if meta:
        g["researchFindings"].append({"id":"lorebook-context-metadata-sample","counts":meta,"note":"Same bounded public Lorebook sample; first 200 current entries and last ten archived snapshots. Native timestamp presence and observed order are not runtime precedence evidence."})
    g["limitations"]=[x for x in guide["limitations"] if x!="No corpus results until a validated research run publishes them."]
    return apply_context_evidence(g)
def validate(g,r):
    import jsonschema
    jsonschema.validate(g,load(DATA/"character-optimization-guide.schema.json"))
    if len(json.dumps(g,ensure_ascii=False).encode())>160000:raise ValueError("Compact guide too large")
    if g["datasetCoverage"]!=r["coverage"]:raise ValueError("Coverage mismatch")
    if g["datasetCoverage"]["analyzedRecords"]<=0:raise ValueError("No measured records")
    if not all(x["example"]["synthetic"] and x["applyMode"]=="review-only" for x in g["recommendations"]):raise ValueError("Unsafe recommendation")
    publishable_counts(r["counts"])
def main():
    parser=argparse.ArgumentParser();parser.add_argument("--quota",type=Path,required=True);parser.add_argument("--max-records",type=int,default=20000);parser.add_argument("--seconds",type=int,default=1500);args=parser.parse_args()
    config=load(ROOT/"config.json");status=load(args.quota)
    from quota_maintenance import research_caps
    requested,seconds=research_caps(config,status,datetime.now(timezone.utc),args.max_records,args.seconds)
    budget=quota_budget(status,config,requested,ceiling=45000 if requested>30000 else 30000)
    if budget<1000:print("Research skipped: insufficient safe allowance");return
    from storage_r2 import R2ArchiveStore
    import tiktoken
    store=R2ArchiveStore(config)
    tokenizers={x:tiktoken.get_encoding(x) for x in ("cl100k_base","o200k_base")}
    state_key=store.key(store.meta_prefix,"character-optimization-v1","state.json")
    state=store.get_json(state_key,None) or {"analysisVersion":VERSION,"cursor":0,"shards":{},"counts":{}}
    if state.get("analysisVersion")!=VERSION:raise ValueError("Research checkpoint version mismatch")
    totals=Counter(state["counts"])
    # Keep the existing corpus checkpoint intact. Reserve time and reads for
    # the independent bounded Lorebook sample and existing catalog aggregates.
    deadline=time.monotonic()+min(2400 if seconds>args.seconds else 1800,max(60,seconds));changed=False;used=0;visited=0
    saved_cursor=state["cursor"]
    while visited<64 and time.monotonic()<deadline:
        pos=int(state["cursor"])%len(SHARDS);kind,shard=SHARDS[pos];key=kind+"/"+shard
        items=inventory(store,kind,shard)
        old=state["shards"].get(key)
        obj,n,did=analyze_shard(store,kind,shard,items,old,tokenizers,deadline,budget-used)
        if obj is None:break
        if did:
            # Immutable aggregate checkpoints protect against interrupted commits.
            if old:
                prior=read_shard(store,old["checkpoint"])
                if prior is None:raise ValueError("Missing prior shard checkpoint")
                totals.subtract(prior["counts"])
            totals.update(obj["counts"])
            totals=Counter({k:v for k,v in totals.items() if v})
            checkpoint=store.key(store.meta_prefix,"character-optimization-v1","shards",kind,shard+"-"+obj["fingerprint"]+".json")
            store.put_json(checkpoint,obj,public=False)
            state["shards"][key]={"fingerprint":obj["fingerprint"],"records":obj["records"],"checkpoint":checkpoint}
            state["counts"]=publishable_counts(totals);changed=True
        state["cursor"]=(pos+1)%len(SHARDS);used+=n;visited+=1
        if did or visited%8==0:
            store.put_json(state_key,state,public=False);saved_cursor=state["cursor"]
        if used>=budget:break
    if state["cursor"]!=saved_cursor:
        store.put_json(state_key,state,public=False)
    store.flush_usage(force=True)
    print(f"Research visited {visited} shards, read {used} records; {len(state['shards'])}/{len(SHARDS)} shards covered")
    counts=Counter(state["counts"])
    merge(counts,relationship_counts(store,tokenizers));merge(counts,catalog_metadata(store,tokenizers))
    merge(counts,public_lorebook_activation(store,tokenizers))
    report=aggregate_report(state,counts,tiktoken.__version__)
    previous=load(DATA/"character-optimization-research.json")
    if report["coverage"]["analyzedRecords"]<=0:
        print("No stored records analyzed yet; keeping previous guide.");return
    current_guide=load(DATA/"character-optimization-guide.json")
    has_current_context_evidence=any(x==context_evidence() for x in current_guide.get("researchFindings",[]))
    if has_current_context_evidence and previous.get("lorebookContextEvidence")==report["lorebookContextEvidence"] and previous.get("counts")==report["counts"] and previous.get("coverage")==report["coverage"] and previous.get("tokenizerLibraryVersion")==report["tokenizerLibraryVersion"]:
        print("No meaningful research change; guide unchanged.");return
    g=compact(load(DATA/"character-optimization-guide.json"),report)
    validate(g,report)
    atomic(DATA/"character-optimization-research.json",report);atomic(DATA/"character-optimization-guide.json",g)
if __name__=="__main__":main()
