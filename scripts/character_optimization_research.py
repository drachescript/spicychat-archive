"""Aggregate public creation research. No raw text leaves the analyzer."""
from collections import Counter
from public_performance import cohorts
from public_metadata_enrichment import research as classification_research
import hashlib
import json
import math
import re
import unicodedata

VERSION = 1
FIELDS = {
 "name": ("name",), "title": ("title","description"),
 "greeting": ("greeting","greetings"), "personality": ("persona","personality","definition","character_definition","characterDefinition"),
 "scenario": ("scenario",), "exampleDialogue": ("dialogue","example_dialogue","example_dialogues"),
 "alternateGreeting": ("alternate_greetings",)
}
RICH = {"personality","scenario","exampleDialogue"}
BOUNDS = (16,32,64,128,256,512,1000,2000,4000,8000,16000,32000,64000)
LANGS = set("en es fr de it pt ru uk pl tr ar ja ko zh hi id vi th nl sv cs fa he ro hu ms fil".split())
ATTR = re.compile(r"(?m)^\s*[\w -]{1,35}\s*[:=]\s*\S")
PLACE = re.compile(r"\{\{(?:char|user)\}\}",re.I)
def text(v):
    if isinstance(v,str): return v
    if isinstance(v,list): return "\n".join(x for x in v if isinstance(x,str))
    return ""
def pick(d,keys):
    return next((text(d.get(k)) for k in keys if text(d.get(k)).strip()),"")
def bucket(n): return str(next((x for x in BOUNDS if n<=x),"overflow"))
def status(r):
    s=(r.get("status") or {}).get("current")
    return "active" if s=="public" else "archived" if s in ("deleted","not-public") else "unknown"
def public_source(s): return s=="character-api" or s=="typesense" or s.startswith("typesense:")
def public_doc(d): return isinstance(d,dict) and str(d.get("visibility") or "").lower() not in {"private","unlisted","restricted"}
def language(d):
    v=str(d.get("language") or "").lower().replace("_","-").split("-")[0]
    return v if v in LANGS else "unknown"
def script(t):
    c=Counter()
    for ch in t:
        if ch.isalpha():
            n=unicodedata.name(ch,"")
            k=next((k for k,v in (("Latin","LATIN"),("Cyrillic","CYRILLIC"),("Han","CJK"),("Kana","HIRAGANA"),("Kana","KATAKANA"),("Hangul","HANGUL"),("Arabic","ARABIC"),("Devanagari","DEVANAGARI"),("Thai","THAI"),("Hebrew","HEBREW")) if v in n),"Other")
            c[k]+=1
    if not c:return "unknown"
    k,v=c.most_common(1)[0]
    return k if v>=.7*sum(c.values()) else "mixed"
def utf16(t): return len(t.encode("utf-16-le",errors="surrogatepass"))//2
def qol_estimate(t):
    if not t.strip():return 0
    pieces=0.;run=0
    for ch in t:
        if ch=="_" or unicodedata.category(ch)[0] in ("L","N"):run+=utf16(ch)
        else:
            if run:pieces+=max(1,run/4.2);run=0
            if not ch.isspace():pieces+=.55
    if run:pieces+=max(1,run/4.2)
    return max(1,math.floor((utf16(t)/4+pieces)/2+.5))
def formats(t):
    f=set()
    if re.search(r"\[\s*(?:character|char|personality|name|attributes|appearance)\s*[:(]",t,re.I) or (re.search(r"\[[^\]\n]{2,40}\s*:",t) and len(re.findall(r"\w+\s*\(",t))>=2):f.add("plist-candidate")
    if len(re.findall(r'"\s*\+\s*"',t))>=2 and re.search(r"\w+\s*\(",t):f.add("wpp-candidate")
    if len(ATTR.findall(t))>=3:f.add("attributes")
    if t.lstrip().startswith(("{","[")):
        try:
            if isinstance(json.loads(t),(dict,list)):f.add("json")
        except (ValueError,RecursionError):pass
    if "json" not in f and len(ATTR.findall(t))>=3 and re.search(r"(?m)^\s{2,}\S|^\s*-\s+\S",t):f.add("yaml-candidate")
    if re.search(r"(?m)^#{1,6}\s|^\s*[-*]\s|\*\*[^*\n]+\*\*",t) or chr(96)*3 in t:f.add("markdown")
    if re.search(r"(?im)^\s*(?:\{\{(?:char|user)\}\}|[A-Za-z][\w -]{0,25})\s*:\s+\S",t) and (PLACE.search(t) or "<START>" in t):f.add("dialogue-candidate")
    if not f:f.add("prose-or-unclassified")
    if len(f)>1:f.add("hybrid")
    return f
def units(t):return {x.strip() for x in re.split(r"\n+|(?<=[.!?])\s+",t) if len(x.strip())>=40}
def duplicate_lines(t):
    lines=[x.strip() for x in t.splitlines() if len(x.strip())>=44]
    return len(lines)-len(set(lines))
def near_pairs(values):
    vals=[set(re.findall(r"\w+",x.casefold())) for x in values[:80] if len(x)>=60]
    return sum(1 for i,a in enumerate(vals) for b in vals[i+1:] if len(a)>=8 and len(b)>=8 and len(a&b)*10>=8*len(a|b))
def trim(t):return re.sub(r"[ \t]+(?=\r?\n|$)","",t)
class Stats:
    def __init__(self,counts=None,tokenizers=None):
        self.c=Counter(counts or {})
        self.tokenizers=tokenizers or {}
    def add(self,p,k,n=1):
        if n:self.c[p+"/"+k]+=int(n)
    def measure(self,p,k,n):
        self.add(p,k+"/count");self.add(p,k+"/sum",n);self.add(p,k+"/hist/"+bucket(n))
    def field(self,p,t,lang="unknown"):
        if not t.strip():return
        self.measure(p,"characters",len(t));self.measure(p,"utf16",utf16(t))
        fs=formats(t);sc=script(t)
        for f in fs:self.add(p,"formats/"+f)
        self.add(p,"scripts/"+sc);self.add(p,"languages/"+lang)
        e=qol_estimate(t);c4=max(1,math.floor(utf16(t)/4+.5))
        self.measure(p,"estimate/qol",e);self.measure(p,"estimate/char4",c4)
        clean=trim(t)
        if clean!=t:self.add(p,"opportunity/trailingWhitespace")
        dup=duplicate_lines(t)
        if dup:self.add(p,"opportunity/duplicateLines");self.add(p,"duplicateLineCount",dup)
        for k in ("char","user"):self.add(p,"placeholder/"+k,len(re.findall(r"\{\{"+k+r"\}\}",t,re.I)))
        if re.search(r"\b(?:never|always|must|do not|don't|avoid|should not|only)\b",t,re.I):self.add(p,"opportunity/behaviorInstruction")
        if len(ATTR.findall(t))>=8:self.add(p,"opportunity/denseAttributes")
        for method,tokenizer in self.tokenizers.items():
            actual=len(tokenizer.encode_ordinary(t));self.measure(p,"tokenizer/"+method,actual)
            for est_name,est in (("qol",e),("char4",c4)):
                for scope in ("all","script-"+sc,"language-"+lang,*("format-"+f for f in fs)):
                    path=p+"/benchmark/"+method+"/"+est_name+"/"+scope
                    self.add(path,"n");self.add(path,"referenceTokens",actual);self.add(path,"characters",len(t))
                    self.add(path,"absoluteError",abs(est-actual));self.add(path,"signedError",est-actual)
            if clean!=t:
                self.add(p,"savings/"+method+"/trailingWhitespaceSamples")
                self.add(p,"savings/"+method+"/trailingWhitespace",max(0,actual-len(tokenizer.encode_ordinary(clean))))
    def overlaps(self,p,fields):
        parts=[units(t) for t in fields if t.strip()]
        shared=sum(len(a&b) for i,a in enumerate(parts) for b in parts[i+1:])
        if shared:self.add(p,"overlapRecords");self.add(p,"exactOverlapUnits",shared)
    def bot(self,r):
        p="chatbot/"+status(r);self.add(p,"records")
        cohorts(r,self)
        classification_research(r,self)
        current=r.get("current") or {}
        docs=[d for s,d in current.items() if public_source(s) and public_doc(d)]
        docs.sort(key=lambda d:0 if d is current.get("character-api") else 1)
        imported=current.get("qol-bot-status-import")
        if public_doc(imported) and imported.get("visibility")=="public" and imported.get("definition_visible") is True:docs.append(imported)
        if not docs:self.add(p,"noEligibleSource");return {}
        lk=r.get("lastKnown") or {}
        if not isinstance(lk,dict):lk={}
        lang=language(next((d for d in docs if language(d)!="unknown"),{}))
        result={}
        for name,aliases in FIELDS.items():
            hidden=any(d is current.get("character-api") and d.get("definition_visible") is False for d in docs)
            eligible=[d for d in docs if name not in RICH or (not hidden and d.get("definition_visible") is not False)]
            value=next((pick(d,aliases) for d in eligible if pick(d,aliases).strip()),"")
            # Use only stored source fields with public provenance; avoid
            # ambiguous lastKnown content imported from unverified sources.
            if value.strip():result[name]=value;self.field(p+"/"+name,value,lang)
        if result:self.add(p,"recordsWithText")
        if all(k in result for k in ("greeting","personality","scenario","exampleDialogue")):self.add(p,"allCoreFields")
        combined="\n".join(result.values())
        if combined:self.field(p+"/combinedAvailableFields",combined,lang)
        self.overlaps(p,result.values())
        name=result.get("name","").strip()
        if len(name)>=3:
            hits=sum(len(re.findall(r"(?<!\w)"+re.escape(name)+r"(?!\w)",v,re.I)) for k,v in result.items() if k!="name")
            if hits>=5:self.add(p,"repeatedNameCandidate")
        if any(d.get("has_lorebooks") or d.get("lorebooks") for d in docs):self.add(p,"lorebookAssociationSignal")
        if any(d.get("rulebooks") or d.get("rulebook_id") or d.get("has_rulebooks") for d in docs):self.add(p,"rulebookAssociationSignal")
        if any(d.get("group_size_category") or d.get("type") in ("group","multi-character") for d in docs):self.add(p,"groupMetadataSignal")
        native=((r.get("metrics") or {}).get("latest") or {}).get("token_count")
        if type(native) is int and 0<=native<=1000000:self.measure(p,"nativeReportedScopeUnknown",native)
        seen=set()
        for event in r.get("fieldHistory") or []:
            if not isinstance(event,dict) or not public_source(str(event.get("source") or "")):continue
            key=str(event.get("path") or "")
            for field,aliases in FIELDS.items():
                if key not in aliases or (field in RICH and not any(d.get("definition_visible") is True for d in docs)):continue
                # The previous cross-source value may have ambiguous provenance.
                for v in (event.get("to"),):
                    v=text(v)
                    if not v.strip() or v==result.get(field):continue
                    fp=(field,hashlib.sha256(v.encode("utf-8",errors="replace")).digest())
                    if fp in seen:continue
                    seen.add(fp);self.field("chatbot/history/"+field,v,lang)
        if seen:self.add(p,"recordsWithHistoricalText");self.add(p,"historicalFieldValues",len(seen))
        return result
    def lore_entries(self,p,entries,lang="unknown"):
        if not isinstance(entries,list):return []
        self.measure(p,"entryCount",len(entries))
        contents=[];all_keys=set();seen=set()
        for row in entries:
            if not public_doc(row):continue
            t=text(row.get("content"));name=text(row.get("name"))
            self.field(p+"/entryName",name,lang);self.field(p+"/entryContent",t,lang)
            keys=row.get("keywords")
            if isinstance(keys,str):keys=keys.split(",")
            if not isinstance(keys,list):keys=[]
            keys=[k.strip() for k in keys if isinstance(k,str) and k.strip()]
            self.measure(p,"keywordCount",len(keys));normalized=[k.casefold() for k in keys]
            self.add(p,"repeatedKeywordsWithinEntry",len(normalized)-len(set(normalized)))
            self.add(p,"overlappingKeywordsAcrossEntries",len(set(normalized)&all_keys));all_keys.update(normalized)
            for k in keys:self.field(p+"/keyword",k,lang)
            for cat,pat in (("character",r"\b(character|appearance|personality)\b"),("location",r"\b(location|city|place|room)\b"),("relationship",r"\b(relationship|family|friend)\b"),("history",r"\b(history|past|backstory)\b"),("world",r"\b(world|lore|magic|culture)\b")):
                if re.search(pat,name,re.I):self.add(p,"entryTopicCandidate/"+cat)
            if t.strip():
                if t.strip() in seen:self.add(p,"exactDuplicateEntries")
                seen.add(t.strip());contents.append(t)
                if len(t)>2000:self.add(p,"largeEntryCandidate")
                if len(t)<120:self.add(p,"smallEntryCandidate")
        self.add(p,"nearDuplicatePairsFirst80",near_pairs(contents));self.overlaps(p,contents[:80])
        return contents
    def lorebook(self,r):
        p="lorebook/"+status(r);self.add(p,"records")
        d=r.get("detail") or {};listing=r.get("listing") or {}
        if not public_doc(d) or not public_doc(listing):return []
        for k in ("name","description"):self.field(p+"/"+k,text(d.get(k) or listing.get(k)),language(listing))
        entries=d.get("entries")
        if isinstance(entries,list):self.add(p,"recordsWithEntries")
        contents=self.lore_entries(p,entries,language(listing));seen=set()
        for v in r.get("versions") or []:
            if not isinstance(v,dict) or not str(v.get("source") or "").startswith("typesense:lorebooks_public"):continue
            snap=v.get("snapshot") or {};old=snap.get("entries")
            if not public_doc(snap) or not isinstance(old,list) or old==entries:continue
            fp=hashlib.sha256(json.dumps(old,sort_keys=True,ensure_ascii=False).encode("utf-8",errors="replace")).digest()
            if fp in seen:continue
            seen.add(fp);self.lore_entries("lorebook/history",old,language(listing))
        self.add(p,"historicalEntrySnapshots",len(seen));return contents
    def rulebook(self,r):
        p="rulebook/"+status(r);self.add(p,"records")
        listing=r.get("listing") or {}
        for k in ("name","description"):self.field(p+"/"+k,text(listing.get(k)),language(listing))
        d=r.get("publicDefinition")
        if not isinstance(d,dict) or d.get("visibility")!="shared":return []
        if listing.get("definition_visibility")=="private" or listing.get("show_rules") is False or listing.get("rules_visible") is False:
            self.add(p,"sharedHistoricalDefinitionExcluded");return []
        meters=d.get("meters")
        if not isinstance(meters,list):return []
        self.add(p,"recordsWithSharedDefinition");self.measure(p,"meterCount",len(meters));rules=[]
        def add(v):
            if isinstance(v,str) and v.strip():rules.append(v);self.field(p+"/ruleInstruction",v)
        for m in meters:
            if not isinstance(m,dict):continue
            kind=str(m.get("type") or m.get("kind") or "")
            self.add(p,"meterType/"+(kind if kind in {"clock","bar","number","select","boolean","text","counter","status","time"} else "other"))
            for key in ("raises","lowers"):
                for v in m.get(key) or []:add(v)
            for group in ("rules","levels","conditions"):
                for v in m.get(group) or []:
                    if isinstance(v,dict):
                        for k in ("instruction","content","prompt","effect","description","condition","text"):add(v.get(k))
            ai=m.get("ai") or {}
            if isinstance(ai,dict):
                for rule in ai.get("rules") or []:
                    if isinstance(rule,dict):
                        for k in ("when","instruction","effect","text"):add(rule.get(k))
            if m.get("tellModel") is True:self.add(p,"meterTellModel")
            if m.get("visible") is True:self.add(p,"visibleMeter")
        for k in ("statusLine","status_line","instructions"):add(d.get(k))
        self.measure(p,"instructionCount",len(rules));clean=[x.strip() for x in rules]
        self.add(p,"exactRepeatedInstructions",len(clean)-len(set(clean)))
        self.add(p,"nearDuplicatePairsFirst80",near_pairs(clean));self.overlaps(p,clean[:80])
        self.add(p,"historicalMetadataVersions",max(0,len(r.get("versions") or [])-1))
        return rules
    def record(self,kind,r):
        if not isinstance(r,dict):raise ValueError("Malformed archive record")
        return {"chatbot":self.bot,"lorebook":self.lorebook,"rulebook":self.rulebook}[kind](r)
def publishable_counts(c):
    if not all(isinstance(k,str) and re.fullmatch(r"[A-Za-z0-9_/-]+",k) and type(v) is int for k,v in c.items()):
        raise ValueError("Unexpected aggregate shape")
    return dict(sorted(c.items()))

def lorebook_activation_sample(record, tokenizers=None):
    """Bounded lexical what-if, not native activation, from public stored books.
    No keyword strings, entry content or IDs are returned.
    """
    stats = Stats(tokenizers=tokenizers)
    p = "activationSample/activeLorebook"
    if status(record) != "active":
        return stats.c
    detail, listing = record.get("detail") or {}, record.get("listing") or {}
    if not public_doc(detail) or not public_doc(listing):
        return stats.c
    entries = detail.get("entries")
    if not isinstance(entries, list):
        return stats.c
    from lorebook_context_research import metadata_sample
    for key, value in metadata_sample(record).items():
        stats.add("lorebookContextMetadataSample", key, value)
    groups = {}
    stats.add(p, "booksWithEntries")
    if len(entries) > 200:
        stats.add(p, "truncatedBooks")
    for row in entries[:200]:
        if not public_doc(row):
            continue
        content = text(row.get("content"))
        raw = row.get("keywords")
        if isinstance(raw, str):
            raw = raw.split(",")
        if not isinstance(raw, list) or not content.strip():
            continue
        if len(raw) > 20:
            stats.add(p, "truncatedKeywordEntries")
        keys = {unicodedata.normalize("NFKC", k).strip().casefold()
                for k in raw[:20] if isinstance(k, str) and 0 < len(k.strip()) <= 300}
        if not keys:
            continue
        sizes = {"qol": qol_estimate(content)}
        for name, tokenizer in (tokenizers or {}).items():
            sizes[name] = len(tokenizer.encode_ordinary(content))
        for key in keys:
            counts = groups.setdefault(key, Counter())
            counts["entries"] += 1
            counts.update(sizes)
    for counts in groups.values():
        stats.measure(p, "entriesPerExactKeyword", counts["entries"])
        if counts["entries"] > 1:
            stats.add(p, "sharedKeywordGroups")
        for name in ("qol", *(tokenizers or {})):
            stats.measure(p, "entryTokenSum/" + name, counts[name])
    return stats.c
