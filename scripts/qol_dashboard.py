"""Small public, aggregate-only snapshot from a successfully published candidate index."""
from collections import Counter
from pathlib import Path
import json

CONTRACT="archive-qol-foryou-stats-v1"
def top_counts(counter, prefix, limit=12):
    return [{"label":k[len(prefix):],"count":v} for k,v in
            sorted(((k,v) for k,v in counter.items() if k.startswith(prefix) and v>=5),
                   key=lambda x:(-x[1],x[0]))[:limit]]

def write_snapshot(path, catalog, manifest, shards):
    from expanded_candidates import bucket
    from qol_content import FIELDS
    path=Path(path)
    prior={}
    if path.exists():
        prior=json.loads(path.read_text())
        if prior.get("contract")!=CONTRACT:raise ValueError("Unexpected QoL dashboard schema")
        if prior.get("generatedAt") and prior["generatedAt"]>=manifest["snapshot"]:return
    at=manifest["snapshot"]
    coverage=manifest["coverage"]
    fields={}
    for field in FIELDS:
        observed=catalog.dashboard_counts["observed:"+field]
        hidden=catalog.dashboard_counts["hidden:"+field]
        unavailable=catalog.dashboard_counts["unavailable:"+field]
        fields[field]={"observed":observed,"classified":catalog.dashboard_counts["classified:"+field],
                       "hidden":hidden,"unavailable":unavailable,
                       "unknown":max(0,catalog.eligible-observed-hidden-unavailable)}
    all_pools=shards[bucket("all:all")]["facets"]["all:all"]["pools"]
    pools=[]
    for pool in manifest["pools"]:
        eligible=catalog.eligible if pool=="relevant" else catalog.dashboard_counts["messages"] if pool=="lesser-known" else catalog.evidence_counts[pool]
        pools.append({"id":pool,"eligible":eligible,"boundedPoolSize":len(all_pools[pool])})
    history=[r for r in prior.get("history",[]) if isinstance(r,dict) and isinstance(r.get("at"),str) and r["at"][:10]!=at[:10]]
    history.append({"at":at,"indexed":catalog.indexed,"eligible":catalog.eligible,"filterEvidenceRows":catalog.filter_rows})
    out={"schemaVersion":1,"contract":CONTRACT,"status":"published","generatedAt":at,
         "coverage":coverage,"history":sorted(history,key=lambda r:r["at"])[-90:],
         "fields":fields,"pools":pools,"filterEvidenceRows":catalog.filter_rows,
         "definitionSizes":dict(sorted((k[5:],v) for k,v in catalog.dashboard_counts.items() if k.startswith("size:"))),
         "tokenCountEvidenceRows":catalog.dashboard_counts["tokenCount"],
         "tokenCountUnknownRows":catalog.eligible-catalog.dashboard_counts["tokenCount"],
         "titleKeywordEvidenceRows":catalog.dashboard_counts["titleKeywords"],
         "insights":{"fandoms":top_counts(catalog.counts,"fandom:"),
                     "languages":top_counts(catalog.counts,"language:"),
                     "tagPairs":top_counts(catalog.counts,"tag-pair:"),
                     "scenarioThemes":top_counts(catalog.counts,"scenario-theme:"),
                     "personalityThemes":top_counts(catalog.counts,"personality-theme:"),
                     "greetingThemes":top_counts(catalog.counts,"greeting-theme:"),
                     "titleKeywords":top_counts(Counter({k:v for k,v in catalog.dashboard_counts.items() if k.startswith("title-keyword:") and v>=100}),"title-keyword:"),
                     "keywords":top_counts(Counter({k:v for k,v in catalog.counts.items() if k.startswith("keyword:") and v>=100}),"keyword:")},
         "index":{"contentMatchingVersion":manifest.get("contentMatching",{}).get("version"),
                  "kinds":manifest["kinds"],"topic":manifest["topic"],"poolSampling":manifest.get("poolSampling"),"commonTermsSuppressed":manifest.get("contentMatching",{}).get("commonTermsSuppressed",0)},
         "limitations":["Historical public source observations, not a live catalog census.",
                        "Field unknown includes old projections and unavailable evidence; hidden is counted only when explicitly observed.",
                        "Eligible pool counts are not the number returned by a bounded candidate query. Themes, languages and tags overlap.",
                        "Combined and title-only keywords use previously selected public vocabulary with at least 100 matching rows, not a full title dictionary.",
                        "Mirror publishing health is independent of this index. No private preference, bot ID or conversation data."]}
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix(".tmp")
    tmp.write_text(json.dumps(out,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    tmp.replace(path)
