"""Bounded public Typesense collaboration research; never ingests or writes Archive data."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import re
import time
import uuid
from typesense_bulk import request as bulk_request, verify as bulk_verify
from urllib.parse import urlsplit

import requests
from archive import load_config, typesense_search
from archive_takedowns import suppressed

UUID = re.compile(r"^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$")
SAFE_USERNAME = re.compile(r"^[A-Za-z0-9_.-]{1,80}$")
FIELDS = "character_id,name,title,creator_username,creator_user_id,creator_id,creatorId,user_id,avatar_url,num_messages,num_messages_24h,rating_score,rating_count,createdAt,greeting,type,visibility,application_ids,tags"
SMALL = "character_id,createdAt,type,visibility"
MAX_POSTS = 14
MAX_SEARCHES = 40
MAX_RESPONSE = 8 * 1024 * 1024

def eligible(doc):
    if not isinstance(doc,dict): return False
    id=doc.get("character_id")
    return (isinstance(id,str) and UUID.fullmatch(id) is not None and not suppressed(id)
            and doc.get("visibility","public")=="public"
            and doc.get("type") in (None,"STANDARD","META"))

def ids(rows):
    return {d["character_id"] for d in rows if eligible(d)}

def finite(x):
    return type(x) in (int,float) and math.isfinite(x)

def describe(rows):
    result={"eligibleRows":len(rows),"fields":dict(Counter(k for d in rows for k in d)),
            "greeting":dict(Counter("absent" if "greeting" not in d else "null" if d["greeting"] is None else
                "nonempty" if isinstance(d["greeting"],str) and d["greeting"].strip() else
                "empty" if isinstance(d["greeting"],str) else "other-type" for d in rows)),
            "rating":dict(Counter("missing" if "rating_score" not in d or d["rating_score"] is None else
                "invalid" if not finite(d["rating_score"]) or d["rating_score"]<0 or d["rating_score"]>5 else
                "zero" if d["rating_score"]==0 else "one" if d["rating_score"]==1 else
                "between-zero-one" if d["rating_score"]<1 else "above-one-through-five" for d in rows)),
            "avatar":dict(Counter(avatar_kind(d.get("avatar_url")) for d in rows)),
            "creatorAliases":{}}
    for alias in ("creator_id","creatorId","user_id"):
        both=[d for d in rows if isinstance(d.get("creator_user_id"),str) and d["creator_user_id"] and isinstance(d.get(alias),str) and d[alias]]
        result["creatorAliases"][alias]={"both":len(both),"exactEqual":sum(d["creator_user_id"]==d[alias] for d in both)}
    return result

def avatar_kind(v):
    if not isinstance(v,str) or not v.strip():return "missing"
    v=v.strip()
    if v.startswith(("https://","http://","//")):return "absolute"
    if v.lstrip("/").startswith("avatars/"):return "avatars-path"
    if re.fullmatch(r"[A-Za-z0-9_.-]+\.(?:png|jpe?g|webp|gif|avif)",v,re.I):return "bare-filename"
    return "other"

def page_result(result):
    if not isinstance(result,dict) or result.get("error") or (type(result.get("code")) is int and result["code"]>=400):
        return {"status":"search-error","code":result.get("code") if isinstance(result,dict) and type(result.get("code")) is int else None},[]
    hits=result.get("hits")
    if not isinstance(hits,list):return {"status":"invalid-hits"},[]
    rows=[h.get("document") for h in hits if isinstance(h,dict) and eligible(h.get("document"))]
    found=result.get("found")
    summary={"status":"ok","found":found if type(found) is int and found>=0 else None,
             "returned":len(hits),"eligible":len(rows),"unique":len(ids(rows))}
    return summary,rows

class Probe:
    def __init__(self,config,session=None):
        self.config=config;self.session=session or requests.Session()
        self.posts=0;self.searches=0;self.stopped=False
        self.key=config["typesense"]["public_search_key"]
    def run(self,url,queries):
        if self.stopped or self.posts>=MAX_POSTS or self.searches+len(queries)>MAX_SEARCHES:
            return [({"status":"deferred"},[]) for _ in queries]
        allowed=[self.config["typesense"]["primary_url"],*self.config["typesense"].get("fallback_urls",[])]
        if url not in allowed or urlsplit(url).scheme!="https": raise ValueError("Unexpected endpoint")
        self.posts+=1;self.searches+=len(queries)
        def fail(status,code=None):
            return [({"status":status,"httpStatus":code},[]) for _ in queries]
        try:
            time.sleep(.35)
            with self.session.post(url,headers={"X-TYPESENSE-API-KEY":self.key,"Accept":"application/json","User-Agent":"spicychat-archive-public-research/1"},json={"searches":queries},timeout=(5,20),allow_redirects=False,stream=True) as r:
                if r.status_code in (429,503):
                    self.stopped=True
                if r.status_code!=200:return fail("http-error",r.status_code)
                raw=bytearray()
                for chunk in r.iter_content(65536):
                    raw.extend(chunk)
                    if len(raw)>MAX_RESPONSE:
                        self.stopped=True;return fail("response-size-limit")
                data=json.loads(raw)
            results=data.get("results")
            if not isinstance(results,list) or len(results)!=len(queries):return fail("invalid-envelope")
            if any(isinstance(x,dict) and x.get("code") in (429,503) for x in results):self.stopped=True
            return [page_result(x) for x in results]
        except (requests.RequestException,ValueError,AttributeError,TypeError):
            return fail("transport-or-decode-error")

def run(config,probe):
    ts=config["typesense"];primary=ts["primary_url"]
    standard="application_ids:=spicychat && visibility:=public && type:=STANDARD"
    meta="application_ids:=spicychat && visibility:=public && type:=META"
    combined="application_ids:=spicychat && visibility:=public && type:[STANDARD,META]"
    def query(f,*,n=20,page=1,fields=FIELDS,sort="createdAt:desc",**extra):
        q=typesense_search(config,page=page,per_page=n,sort_by=sort,filter_by=f,include_fields=fields)
        q.update(highlight_fields="none",enable_highlight_v1=False);q.update(extra);return q
    def collect(url,queries):
        return probe.run(url,queries)
    report={"schemaVersion":1,"contract":"archive-typesense-comparison-v1","capturedAt":datetime.now(timezone.utc).isoformat(),"hosts":{},"bulk":[]}
    sample=[]
    for i,url in enumerate([primary,*ts.get("fallback_urls",[])][:2]):
        results=collect(url,[query(standard),query(meta),query(standard,n=250,fields=SMALL),query(standard,n=1,fields="character_id",q="the",query_by="greeting"),query(meta,n=1,fields="character_id",q="the",query_by="greeting")])
        host={"standard":{**results[0][0],**describe(results[0][1])},"meta":{**results[1][0],**describe(results[1][1])},"idSample":results[2][0],
              "greetingSearchStandard":results[3][0],"greetingSearchMeta":results[4][0]}
        report["hosts"]["primary" if i==0 else "fallback"]=host
        if i==0: sample=results[2][1]; first=results[0][1]
    pool=sorted(ids(sample))
    for n in (10,25,50,100,250):
        if len(pool)<n:
            report["bulk"].append({"requested":n,"status":"insufficient-sample"});continue
        wanted=pool[:n]
        (s,rows),=collect(primary,[bulk_request(config,wanted)])
        actual=ids(rows)
        checked=bulk_verify(wanted,{"found":s.get("found"),"hits":[{"document":r} for r in rows]}) if s.get("status")=="ok" and s.get("returned")==len(rows) else {"status":"invalid-response","matched":{}}
        report["bulk"].append({"requested":n,**s,"matched":len(actual&set(wanted)),"unexpected":len(actual-set(wanted)),"missing":len(set(wanted)-actual),"consumerValidation":checked["status"]})
    # Synthetic random UUIDs are not claims of real deletion. Never retain them.
    if len(pool)>=248:
        wanted=pool[:248]+[str(uuid.uuid4()),str(uuid.uuid4())]
        (s,rows),=collect(primary,[bulk_request(config,wanted)])
        actual=ids(rows)
        checked=bulk_verify(wanted,{"found":s.get("found"),"hits":[{"document":r} for r in rows]}) if s.get("status")=="ok" and s.get("returned")==len(rows) else {"status":"invalid-response","matched":{}}
        report["mixedBulk"]={**s,"requested":250,"knownSampleMatched":len(actual&set(pool[:248])),"syntheticMatched":len(actual&set(wanted[248:])),"consumerValidation":checked["status"],"unresolved":250-len(checked["matched"])}
    username=next((d["creator_username"] for d in first if isinstance(d.get("creator_username"),str) and SAFE_USERNAME.fullmatch(d["creator_username"])),None)
    if username:
        f=combined+" && creator_username:="+username
        results=collect(primary,[query(f,n=250,fields="character_id,createdAt,creator_username",sort="num_messages_24h:desc"),query(f,n=250,page=2,fields="character_id,createdAt,creator_username",sort="num_messages_24h:desc")])
        (a,x),(b,y)=results
        report["creator"]={"page1":a,"page2":b,"overlap":len(ids(x)&ids(y)),"mismatchedUsername":sum(d.get("creator_username")!=username for d in x+y)}
    # Compare scope and tag-only ranking exclusion; official account identities
    # require separately verified native request evidence, not guessed labels.
    results=collect(primary,[query(ts["application_filter"],n=50,fields=SMALL,sort=config["listings"]["trending"]),query(combined,n=50,fields=SMALL,sort="num_messages_24h:desc"),query(combined+" && tags:![Step-Family]",n=50,fields=SMALL,sort="num_messages_24h:desc")])
    report["trending"]={"archive":results[0][0],"combined":results[1][0],"tagExcluded":results[2][0],"archiveCombinedOverlap":len(ids(results[0][1])&ids(results[1][1])),"combinedTagExcludedOverlap":len(ids(results[1][1])&ids(results[2][1])),"officialAccountExclusions":"unverified; not applied"}
    results=collect(primary,[query(standard,n=250,page=10,fields=SMALL),query(standard,n=250,page=11,fields=SMALL)])
    report["pagination"]={"page10":results[0][0],"page11":results[1][0],"overlap":len(ids(results[0][1])&ids(results[1][1]))}
    boundary=next((d.get("createdAt") for d in reversed(sample) if type(d.get("createdAt")) is int and d["createdAt"]>0),None)
    if boundary is not None:
        (s,rows),=collect(primary,[query(standard+" && createdAt:="+str(boundary),n=250,fields=SMALL)])
        report["timestampBoundary"]={**s,"sampleAtBoundary":sum(d.get("createdAt")==boundary for d in sample),"outsideSample":len(ids(rows)-ids(sample))}
    # Read-only aggregate research; do not expand the Archive crawler's scope.
    rating_fields="character_id,type,visibility,rating_score,rating_count"
    cohorts=collect(primary,[
        query(standard+" && rating_score:>0",n=100,fields=rating_fields,sort="num_messages:desc"),
        query(standard+" && rating_score:>1",n=100,fields=rating_fields,sort="rating_score:desc"),
        query(meta+" && rating_score:>0",n=100,fields=rating_fields,sort="num_messages:desc"),
        query(meta+" && rating_score:>1",n=100,fields=rating_fields,sort="rating_score:desc"),
        query(meta,n=100,fields="character_id,type,visibility,greeting,creator_user_id,tags",sort="num_messages:desc"),
        query(meta,n=100,fields="character_id,type,visibility,greeting,creator_user_id,tags",sort="createdAt:desc")])
    report["ratingResearch"]={label:{**s,"rating":describe(rows)["rating"]} for label,(s,rows) in zip(("standardPositive","standardAboveOne","metaPositive","metaAboveOne"),cohorts[:4])}
    report["metaResearch"]={label:{**s,"greeting":describe(rows)["greeting"],"creatorIdPresent":sum(bool(r.get("creator_user_id")) for r in rows)} for label,(s,rows) in zip(("popular","latest"),cohorts[4:])}
    report["budget"]={"posts":probe.posts,"searches":probe.searches,"stopped":probe.stopped,"r2Operations":0}
    report["limitations"]=["Only bounded public-index samples; missing is not deletion.","No raw names, IDs, creator identities, greeting text or credentials retained.","Rating scale cannot be confirmed without native UI evidence.","Official account identity/exclusions require independent native capture."]
    return report

def main():
    ap=argparse.ArgumentParser();ap.add_argument("--output",type=Path,required=True);args=ap.parse_args()
    config=load_config();report=run(config,Probe(config))
    output=json.dumps(report,indent=2,ensure_ascii=False)
    args.output.write_text(output+"\n",encoding="utf-8")
    print(output)
if __name__=="__main__":main()
