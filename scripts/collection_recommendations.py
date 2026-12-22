"""Bounded public-index collection evidence. No account data, network or per-bot output."""
from collections import Counter, defaultdict
from datetime import datetime, timezone
from functools import lru_cache
from itertools import combinations
from pathlib import Path
import json
import re
import unicodedata as ud
import zlib

from archive_takedowns import suppressed, contains_id
from language_evidence import code_of, NAMES

CONTRACT = "archive-collection-recommendations-v1"
KEY = "indexes/collection-recommendations.json"
MAX_BYTES = 512 * 1024
MAX_CANDIDATES = 800
MAX_VOCAB = 100000
SAMPLE_DIVISOR = 16
MIN_SAMPLE_TITLE = 5
MIN_SUPPORT = 100
MAX_TEXT_ROWS = 240
ROOT = Path(__file__).resolve().parents[1]
PALETTE = json.loads((ROOT / "data/tags.json").read_text(encoding="utf-8"))
RULES = json.loads((ROOT / "data/public-classification-rules.json").read_text(encoding="utf-8"))
def norm(v):
    return " ".join(ud.normalize("NFKC", v).lower().split()) if isinstance(v, str) else ""
OFFICIAL = {norm(x): x for x in PALETTE["tags"]}
RETIRED = {norm(x["tag"]) for x in PALETTE.get("archivedOnlyTags", [])}
# Function words, generic roleplay labels and common name noise, not theme seeds.
STOP = set("""him into after out always day about around long before during over under through between across while until since much many here there really still even back again away next last every each both either neither herself himself itself themselves ourselves yourself yourselves something anything everything someone anyone everyone somewhere anywhere everywhere nothing nobody somehow perhaps maybe quite rather almost already never yet ever a an the and or but of in on at to for from with by as is are was were be been being it its this that these those you your yours me my mine i we our ours he she his her hers they them their who what when where how why all any some one two new old very just only now then not no without another more most best good bad can could would should have has had do does did will want like bot chatbot character characters roleplay rp oc original ai user y/n yn pov unknown english story scenario chat version part edit test please male female girl boy man woman person people name names luna alex john jane emma olivia sophia james michael sara sarah anna mia max leo elena liam noah lily rose lucas jake ethan jack kai ryan yuki sakura akira maria la le les un une des du de et en dans sur pour avec sans mon ma mes ton ta tes il elle est sont que qui pas je tu nous vous los las el una uno del al con sin por para como su sus yo ella ellos eres es soy ein eine einer der die das den dem des und oder mit von zu für im auf ist sind du ich mein meine dein deine nicht kein keine um aus bei sie er wir ihr o os uma do da dos das e com sem em seu sua meu minha você nao não que um il lo gli della delle dei che di per con non una sono lui lei и в на с к не из по для что это ты твой твоя мой моя он она они как а но или у за от до""".split())
NEGATION = {"not","no","without","never","non","kein","keine","nicht","sans","pas","sin","sem","não","не"}
# Only alphabetic runs. Do not join across punctuation or stripped URLs.
WORD = re.compile(r"[^\W\d_]+", re.UNICODE)
STRIP = re.compile(r"https?://\S+|www\.\S+|\{\{[^}]{0,120}\}\}|[\w.+-]+@[\w.-]+\.[a-z]{2,}", re.I)
JOIN = re.compile(r"[\s\u002d\u2010-\u2015]+")
def tokens(value):
    if not isinstance(value,str): return []
    v = STRIP.sub(" / ", ud.normalize("NFKC",value[:400]).lower())
    groups=[]; group=[]; end=0
    for m in WORD.finditer(v):
        word=m.group()
        if group and not JOIN.fullmatch(v[end:m.start()]): groups.append(group); group=[]
        # No unsupported segmentation of unspaced East Asian/Thai scripts.
        if len(word)>32 or any('\u3040'<=c<='\u30ff' or '\u3400'<=c<='\u9fff' or '\u0e00'<=c<='\u0e7f' or '\uac00'<=c<='\ud7af' for c in word):
            if group: groups.append(group); group=[]
        else: group.append(word)
        end=m.end()
        if sum(map(len,groups))+len(group)>=48: break
    if group: groups.append(group)
    return groups

def terms(value):
    result=set()
    for group in tokens(value):
        for i, word in enumerate(group):
            if word in STOP or len(word)<2 or any(x in NEGATION for x in group[max(0,i-2):i]): continue
            for n in (1,2,3):
                part=group[i:i+n]
                if len(part)!=n or part[-1] in STOP or len(part[-1])<2 or any(x in NEGATION for x in part): continue
                if n==1 and len(word)<3: continue
                result.add(" ".join(part))
    return result

def eligible(id,meta):
    return not suppressed(id) and meta.get("status") in ("public","deleted")

class Discovery:
    """Deterministic UUID sample; candidate selection only, not published counts."""
    def __init__(self, divisor=SAMPLE_DIVISOR, min_title=MIN_SAMPLE_TITLE):
        self.divisor=divisor; self.min_title=min_title
        self.title=Counter(); self.name=Counter(); self.sampled=0; self.pruned=0
    def add(self,id,meta):
        if not eligible(id,meta) or zlib.crc32(id.lower().encode()) % self.divisor: return
        self.sampled+=1
        self.title.update(terms(meta.get("title")))
        self.name.update(terms(meta.get("name")))
        for field in ("title","name"):
            counter=getattr(self,field)
            if len(counter)>MAX_VOCAB:
                setattr(self,field,Counter(dict(sorted(counter.items(),key=lambda x:(-x[1],x[0]))[:MAX_VOCAB//2])))
                self.pruned+=1
    def result(self,at):
        # Reserve some capacity for name-heavy candidates as well as titles.
        chosen=set()
        for counter,cap in ((self.title,300),(self.name,100)):
            rows=[(k,n) for k,n in counter.items() if n>=self.min_title]
            for phrase in (False,True):
                ranked=sorted((x for x in rows if (" " in x[0])==phrase),key=lambda x:(-x[1],x[0]))
                chosen.update(k for k,n in ranked[:cap])
        return {"schemaVersion":1,"generatedAt":at,"sampledBots":self.sampled,"sampleDivisor":self.divisor,
                "vocabularyPrunes":self.pruned,"minSampleTitle":self.min_title,
                "terms":sorted(chosen)}

@lru_cache(maxsize=256)
def lang(v): return code_of(v)
def language(meta, tags):
    codes={lang(norm(meta.get("language")))}
    for tag in tags:
        if tag!="non-english": codes.add(lang(tag))
    for field in ("name","title"):
        m=re.match(r"^\[([a-z]{2,3})\](?=\s|$|[:–—-])",norm(meta.get(field)))
        if m: codes.add(lang(m.group(1)))
    codes.discard("")
    return next(iter(codes)) if len(codes)==1 else "unknown"

def association(joint, support, base, total):
    if not min(joint,support,base,total): return None
    return {"jointCount":joint,"termTaggedCount":support,"tagBaselineCount":base,
            "baselineBots":total,"conditionalShare":round(joint/support,4),
            "lift":round(joint*total/(support*base),3)}

def fold(term):
    return "".join(c for c in ud.normalize("NFKD",term) if not ud.combining(c))

class Verification:
    def __init__(self,candidates,min_support=MIN_SUPPORT,min_creators=5):
        raw=candidates.get("terms")
        if candidates.get("schemaVersion")!=1 or not isinstance(raw,list) or len(raw)>MAX_CANDIDATES or len(set(raw))!=len(raw) or any(not isinstance(x,str) or x not in terms(x) for x in raw):
            raise ValueError("Invalid candidate list")
        self.candidates=set(raw); self.discovery={k:v for k,v in candidates.items() if k!="terms"}
        self.min_support=min_support; self.min_creators=min_creators
        self.indexed=self.text_bots=self.tagged_text=self.tagged=0
        self.tags=Counter(); self.pairs=Counter(); self.baseline=Counter()
        self.name=Counter(); self.title=Counter(); self.union=Counter(); self.exact_name=Counter()
        self.term_tagged=Counter(); self.joints=defaultdict(Counter); self.languages=defaultdict(Counter)
        self.creators=defaultdict(set); self.lang_coverage=Counter(); self.term_pairs=Counter()
    def add(self,id,creator,meta,raw_tags):
        if not eligible(id,meta): return
        self.indexed+=1
        tags=set(raw_tags)&OFFICIAL.keys()
        self.tags.update(tags)
        if tags: self.tagged+=1
        self.pairs.update(combinations(sorted(tags),2))
        nt=terms(meta.get("name")); tt=terms(meta.get("title"))
        if not (nt or tt): return
        self.text_bots+=1
        if tags:
            self.tagged_text+=1; self.baseline.update(tags)
        language_code=language(meta,raw_tags)
        self.lang_coverage[language_code]+=1
        n=nt&self.candidates; t=tt&self.candidates
        self.name.update(n); self.title.update(t); self.union.update(n|t)
        self.exact_name.update([norm(meta.get("name"))] if norm(meta.get("name")) in self.candidates else [])
        matched=n|t
        self.term_pairs.update(combinations(sorted(matched),2))
        for term in matched:
            if len(self.creators[term])<self.min_creators and creator: self.creators[term].add(creator)
            self.languages[term][language_code]+=1
            if tags:
                self.term_tagged[term]+=1; self.joints[term].update(tags)
    def result(self,at):
        rows=[]
        for k,count in self.union.items():
            if (count<self.min_support or max(self.title[k],self.name[k])<self.min_support//2
                or len(self.creators[k])<self.min_creators
                or (" " not in k and self.exact_name[k]>max(self.title[k]*2,count*.6))): continue
            related=[]
            for tag,joint in self.joints[k].items():
                stats=association(joint,self.term_tagged[k],self.baseline[tag],self.tagged_text)
                if stats and joint>=max(10,self.min_support//5) and stats["lift"]>=1.5 and stats["conditionalShare"]>=.05:
                    related.append({"tag":OFFICIAL[tag],**stats})
            related.sort(key=lambda r:(-r["jointCount"],-r["lift"],r["tag"]))
            # Unigrams need some positive tag evidence; phrases may stand alone.
            if (" " not in k or self.title[k]<self.min_support//2) and not related: continue
            rows.append({"id":"text:"+k,"label":k.title(),"kind":"text","term":k,
                "globalCount":count,"nameCount":self.name[k],"titleCount":self.title[k],
                "exactNameCount":self.exact_name[k],"taggedCount":self.term_tagged[k],
                "relatedTags":related[:4],"languageEvidence":dict(sorted(self.languages[k].items(),key=lambda x:(-x[1],x[0]))[:6]),
                "confidence":"supported-association" if related else "recurring-phrase"})
        rows.sort(key=lambda r:(-r["globalCount"],r["term"]))
        # Only observed spelling variants, not inferred translations or synonyms.
        groups={}; out=[]
        for row in rows:
            key=fold(row["term"])
            if key in groups:
                primary=groups[key]
                if len(primary["aliases"])<4:
                    primary["aliases"].append({"term":row["term"],"globalCount":row["globalCount"],"nameCount":row["nameCount"],"titleCount":row["titleCount"]})
                continue
            row["aliases"]=[]; groups[key]=row; out.append(row)
        # Containment overlap: if the longer phrase covers almost every occurrence
        # of a shorter term, keep the more specific phrase.
        drop=set()
        by={r["term"]:r for r in out}
        for r in out:
            words=r["term"].split()
            for i in range(len(words)):
                for j in range(i+1,len(words)+1):
                    k=" ".join(words[i:j])
                    if k!=r["term"] and k in by and r["globalCount"]>=.9*by[k]["globalCount"]:
                        drop.add(k)
        # Reviewed label relationships are separate evidence, not automatic match aliases.
        # Include only observed variants of the shared classification vocabulary.
        kept=[r for r in out if r["term"] not in drop]
        observed={r["term"] for r in rows}
        relations={}
        for cat in RULES["categories"]:
            values=sorted({norm(x) for x in cat["labels"]}&observed)
            for term in values: relations.setdefault(term,set()).update(v for v in values if v!=term)
        # Data-driven overlap and lift are advisory, never synonyms.
        related_words=defaultdict(list)
        kept_terms={r["term"] for r in kept}
        for (a,b),joint in self.term_pairs.items():
            if a not in kept_terms or b not in kept_terms or joint<max(10,self.min_support//5): continue
            if a in b.split() or b in a.split() or a in b or b in a: continue
            lift=joint*self.text_bots/(self.union[a]*self.union[b])
            jaccard=joint/(self.union[a]+self.union[b]-joint)
            if lift<2 or jaccard<.08: continue
            for source,target in ((a,b),(b,a)):
                related_words[source].append({"term":target,"jointCount":joint,
                    "lift":round(lift,3),"jaccard":round(jaccard,4)})
        for r in kept:
            r["relatedTerms"]=sorted(relations.get(r["term"],set()))[:6]
            r["relatedKeywords"]=sorted(related_words[r["term"]],key=lambda x:(-x["jaccard"],-x["jointCount"],x["term"]))[:4]
        native=[{"id":"tag:"+k,"label":label,"kind":"official-tag","officialTags":[label],
                 "globalCount":self.tags[k],"historicalOnly":k in RETIRED}
                for k,label in OFFICIAL.items()]
        pairs=[]
        for (a,b),n in self.pairs.items():
            stats=association(n,self.tags[a],self.tags[b],self.tagged)
            if n>=self.min_support and stats and stats["lift"]>=1.25:
                pairs.append({"tags":[OFFICIAL[a],OFFICIAL[b]],"globalCount":n,"lift":stats["lift"],
                              "taggedBaselineBots":self.tagged})
        pairs.sort(key=lambda r:(-r["globalCount"],r["tags"]))
        result={"schemaVersion":1,"contract":CONTRACT,"analysisVersion":1,"generatedAt":at,
                "coverage":{"indexedBots":self.indexed,"textEvidenceBots":self.text_bots,"taggedBots":self.tagged,
                 "taggedTextBots":self.tagged_text,"languageEvidenceBots":dict(self.lang_coverage),"source":"last-known public/deleted creator-index rows; suppressed IDs excluded"},
                "discovery":self.discovery,"thresholds":{"minSupport":self.min_support,"minCreators":self.min_creators,"minAssociationLift":1.5},
                "officialTags":native,"tagPairs":pairs[:60],"recommendations":kept[:MAX_TEXT_ROWS],
                "matching":{"normalization":"NFKC lowercase; Unicode letter tokens; hyphen/space joins; no punctuation bridging; 1–3 token exact sequences",
                 "officialTags":"exact normalized tag equality","relatedTags":"association only; not automatic OR match","relatedKeywords":"exact term co-occurrence; not synonyms or automatic OR matches",
                 "aliases":"observed diacritic variants; primary and alias counts overlap and are not additive",
                 "language":"reported language, explicit language tag or bracket prefix; unknown/conflicts retained; not translation"},
                "limitations":["Candidate discovery is a bounded deterministic name/title sample, verified counts are exact for retained terms on eligible indexed rows.",
                "Not live SpicyChat totals or semantic labels; names may fall back to titles in the source index.",
                "Language evidence is sparse and not language identification of the keyword itself; unsegmented East Asian/Thai text excluded.",
                "Generic names, negation and polysemy are imperfectly filtered. Local preview and user confirmation required."]}
        while len(json.dumps(result,ensure_ascii=False,separators=(",",":")).encode())>MAX_BYTES and result["recommendations"]:
            result["recommendations"].pop()
        if len(json.dumps(result,ensure_ascii=False,separators=(",",":")).encode())>MAX_BYTES: raise ValueError("Catalog size limit")
        return result
