"""Public, bounded lexical field signals; never infer private definition content."""
from pathlib import Path
import json,re
from hashlib import sha256
from collection_recommendations import OFFICIAL,norm,tokens
from public_metadata_enrichment import RULES
RULE=json.loads((Path(__file__).resolve().parents[1]/"data/qol-content-rules.json").read_text())
FIELDS=("name","title","description","greeting","scenario","personality")
STOP=set(RULE["stopWords"])
NEG=set(RULE["negation"])
THEMES={c["id"]:c["labels"] for c in RULES["categories"]}|RULE["scenarioThemes"]
PATTERNS={k:[re.compile(r"(?<!\w)"+re.escape(norm(a).replace("’","'"))+r"(?!\w)") for a in labels] for k,labels in THEMES.items()}
def lexical(value):
    result=set()
    for group in tokens(value):
        for i,word in enumerate(group):
            if word in STOP or len(word)<2 or any(x in NEG for x in group[max(0,i-2):i]):continue
            for n in (1,2,3):
                part=group[i:i+n]
                if len(part)!=n or part[-1] in STOP or len(part[-1])<2 or any(x in NEG for x in part):continue
                if n==1 and len(word)<3:continue
                result.add(" ".join(part))
    return sorted(result,key=lambda t:(len(t.split()),t))
def public_fields(doc):
    for field in FIELDS:
        if field in ("scenario","personality") and doc.get("definition_visible") is not True:continue
        value=doc.get(field)
        if field=="personality" and not isinstance(value,str):value=doc.get("persona")
        if isinstance(value,str) and len(value)<=16000 and value.strip():yield field,value
def content_projection(doc):
    fields={};title=[];hashes=set()
    for field,value in public_fields(doc):
        normalized=norm(value).replace("’","'")
        fields[field]=sorted(k for k,patterns in PATTERNS.items() if any(p.search(normalized) for p in patterns))
        terms=lexical(value)[:48]
        if field=="title":title=[sha256(t.encode()).hexdigest()[:16] for t in terms]
        hashes.update(sha256(t.encode()).hexdigest()[:16] for t in terms[:24])
    tags=doc.get("tags")
    known=isinstance(tags,list) and len(tags)<=80 and all(isinstance(t,str) and len(t)<=120 for t in tags)
    size=norm(doc.get("definition_size_category"))
    states={f:("observed" if f in fields else "hidden" if f in ("scenario","personality") and doc.get("definition_visible") is False else "unavailable" if f not in ("scenario","personality") or doc.get("definition_visible") is True else "unknown") for f in FIELDS}
    token=doc.get("token_count")
    return {"fieldStates":states,"tokenCountObserved":type(token) is int and 0<=token<=2**53-1,"fieldThemes":fields,"titleTopicHashes":title,"fieldTopicHashes":sorted(hashes),
            "filterEvidence":{"tags":sorted({norm(t) for t in tags}&OFFICIAL.keys()) if known else None,
                              "definitionSize":size if size in RULE["definitionSizes"] else None}}
