"""Conservative language evidence for existing public snapshots, no network."""
import json
import re
import unicodedata as ud
from pathlib import Path
PALETTE=json.loads((Path(__file__).resolve().parents[1]/"data/language-palette.json").read_text(encoding="utf-8"))
NAMES=PALETTE["names"]; GROUPS=PALETTE["groups"]; WORDS={c:set(w) for c,w in PALETTE["words"].items()}
def norm(v):
    if not isinstance(v,str):return ""
    return " ".join(re.sub(r"\{\{[^}]{1,80}\}\}|https?://\S+"," ",ud.normalize("NFKC",v).lower()).split())[:12000]
def code_of(v):
    c=norm(v).replace("_","-")
    if c in NAMES:return c
    if re.fullmatch(r"[a-z]{2,3}-[a-z]{2,8}",c) and c.split("-")[0] in NAMES:return c.split("-")[0]
    return next((k for k,n in NAMES.items() if norm(n)==c),"")
def detect(text,title=False):
    v=norm(text);letters=sum(ud.category(c).startswith("L") for c in v)
    tokens=set(re.findall(r"[^\W\d_]{2,}",v,re.UNICODE))
    if letters<4:return None
    scripts={"ja":0,"ko":0,"el":0,"he":0,"th":0,"cyrl":0,"hani":0,"arab":0,"deva":0}
    for c in v:
        name=ud.name(c,"")
        for key,prefixes in {"ja":("HIRAGANA","KATAKANA"),"ko":("HANGUL",),"el":("GREEK",),"he":("HEBREW",),"th":("THAI",),"cyrl":("CYRILLIC",),"hani":("CJK UNIFIED IDEOGRAPH","CJK COMPATIBILITY IDEOGRAPH"),"arab":("ARABIC",),"deva":("DEVANAGARI",)}.items():
            if name.startswith(prefixes):scripts[key]+=1;break
    if scripts["ja"]>=2:scripts["ja"]+=scripts["hani"];scripts["hani"]=0
    sc,n=max(scripts.items(),key=lambda kv:kv[1]);dominant=n>=4 and n>letters/2
    if title and not dominant and (len(tokens)<4 or letters<18 or (not re.search(r"[¿¡!?…,:;.]",v) and len(v)<30)):return None
    if dominant and sc in NAMES:return sc,"script"
    subset={"cyrl":{"ru","uk","bg","sr","be"},"arab":{"ar","fa","ur"},"deva":{"hi","mr","ne"}}.get(sc,set())
    scores=sorted(((c,len(tokens&w)) for c,w in WORDS.items() if not dominant or c in subset),key=lambda kv:kv[1],reverse=True)
    best,score=scores[0] if scores else ("",0);second=scores[1][1] if len(scores)>1 else 0
    if (score>=3 and score>second) or (score>=2 and letters>=28 and score>=second+2):return best,"words"
    return (sc,"script-group") if dominant else None
def evidence(row,kind="bot"):
    out=[]
    def add(code,field,method):
        if code in NAMES or code in GROUPS:out.append({"code":code,"field":field,"method":method})
    add(code_of(row.get("language") or row.get("languageCode")),"language","reported")
    for tag in row.get("tags",[]) if isinstance(row.get("tags"),list) else []:add(code_of(re.sub(r"^language:\s*","",norm(tag))),"tags","explicit-tag")
    fields=[("name",True),("title",True),("description",False),("greeting",False)] if kind=="bot" else [("name",True),("description",False)]
    for field,title in fields:
        v=row.get(field)
        if not isinstance(v,str):continue
        p=re.match(r"^\[([a-z]{2,3})\](?=\s|$|[:–—-])",norm(v))
        if p and p[1] in NAMES:add(p[1],field,"explicit-prefix")
        d=detect(v,title)
        if d:add(d[0],field,d[1])
    codes=sorted({x["code"] for x in out if x["code"] in NAMES});groups=sorted({x["code"] for x in out if x["code"] in GROUPS})
    return {"contract":PALETTE["contract"],"revision":PALETTE["revision"],"codes":codes,"ambiguous":groups,"evidence":out,"state":"mixed" if len(codes)>1 else "identified" if codes else "ambiguous" if groups else "unknown"}
