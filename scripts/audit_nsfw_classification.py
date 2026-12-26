"""Read-only local audit; never accesses R2 or native APIs."""
import argparse,json
from collections import Counter
from pathlib import Path
from nsfw_classification import projection

def audit(paths):
    c=Counter();errors=0
    def state(v):return "true" if v is True else "false" if v is False else "unknown"
    for path in paths:
        try:r=json.loads(path.read_text());p=projection(r)
        except (ValueError,TypeError,AttributeError,OSError):errors+=1;continue
        c["records"]+=1
        e,t,a=(state(p[k]) for k in ("isNsfw","publicNsfwTag","avatarIsNsfw"))
        c["effective:"+e]+=1;c["tag:"+t]+=1;c["avatar:"+a]+=1;c["combination:"+e+":"+t]+=1
        if p["classificationEvidence"].get("is_nsfw",{}).get("observedAt"):c["datedEffective"]+=1
        if any(x.get("path")=="is_nsfw" and type(x.get("from")) is bool and type(x.get("to")) is bool and x["from"]!=x["to"] for x in r.get("fieldHistory",[])):c["recordsWithHistoricalChange"]+=1
    return {"scope":"local raw bot records only","counts":dict(c),"readErrors":errors}
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("directory",type=Path);a=p.parse_args();print(json.dumps(audit(a.directory.rglob("*.json")),indent=2))
