#!/usr/bin/env python3
"""Local-only authenticated capture projection and strict manifest validation."""
import argparse
from pathlib import Path
import json
import re
from web_version_archive import VERSION, TAGS, ROLES, INPUT_TYPES, MAX_NODES, inspect_html, parse_time, sha, atomic_json

CONTRACT="spicychat-web-capture-v1"
ROUTES={"home","recommendations","chat","my-chats","favorites","my-chatbots","chatbot-create","chatbot-edit","chatbot-profile","personas","persona-edit","lorebooks","lorebook-create","lorebook-edit","rulebooks","rulebook-create","rulebook-edit","creator-analytics","settings","other"}
STATES={"default","modal","menu","expanded","collapsed","loading","empty","error","editor","settings","other"}
PRODUCERS={"inspector","local-script"}
API_ROUTES={"/characters/:botId","/characters/:botId/conversations","/chat","/personas","/personas/:personaId","/personas/:personaId/lorebook/attach","/lorebooks","/lorebooks/:lorebookId","/rulebooks","/rulebooks/:rulebookId"}
COUNT_KEYS=TAGS|{"role:"+x for x in ROLES}|{"input:"+x for x in INPUT_TYPES}
HEX=re.compile(r"^[0-9a-f]{64}$")
def validate(doc):
    keys={"contract","schemaVersion","version","observedAt","producer","captureType","route","state","structureSha256","counts","structureTruncated","apiEvidence"}
    if not isinstance(doc,dict) or set(doc)!=keys:raise ValueError("unexpected manifest fields")
    if doc["contract"]!=CONTRACT or type(doc["schemaVersion"]) is not int or doc["schemaVersion"]!=1:raise ValueError("unsupported contract")
    if not isinstance(doc["version"],str) or not VERSION.fullmatch(doc["version"]):raise ValueError("invalid version")
    if not isinstance(doc["observedAt"],str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?Z",doc["observedAt"]) or not parse_time(doc["observedAt"]):raise ValueError("invalid UTC observation time")
    if doc["producer"] not in PRODUCERS or doc["captureType"]!="authenticated-structure-only" or doc["route"] not in ROUTES or doc["state"] not in STATES:raise ValueError("invalid classification")
    if not isinstance(doc["structureSha256"],str) or not HEX.fullmatch(doc["structureSha256"]) or type(doc["structureTruncated"]) is not bool:raise ValueError("invalid structural evidence")
    counts=doc["counts"]
    if not isinstance(counts,dict) or not set(counts)<=COUNT_KEYS or any(type(v) is not int or not 0<v<=MAX_NODES for v in counts.values()) or sum(v for k,v in counts.items() if k in TAGS)>MAX_NODES:raise ValueError("invalid structure counts")
    evidence=doc["apiEvidence"]
    if not isinstance(evidence,list) or len(evidence)>100:raise ValueError("invalid API evidence")
    for item in evidence:
        if not isinstance(item,dict) or set(item)!={"method","routeTemplate","status","classification"} or item["method"] not in {"GET","POST","PATCH","PUT","DELETE","OPTIONS","HEAD"} or item["routeTemplate"] not in API_ROUTES or type(item["status"]) is not int or not 100<=item["status"]<=599 or item["classification"]!="observed-passive":raise ValueError("invalid API evidence")
    return doc

def project(raw,version,at,producer,route,state):
    if len(raw)>4*1024*1024:raise ValueError("local HTML size limit")
    p=inspect_html(raw)
    if p["version"]!=version:raise ValueError("native app-version missing or does not match")
    return validate({"contract":CONTRACT,"schemaVersion":1,"version":version,"observedAt":at,"producer":producer,
                     "captureType":"authenticated-structure-only","route":route,"state":state,
                     "structureSha256":sha(p["html"]),"counts":p["counts"],"structureTruncated":p["structureTruncated"],"apiEvidence":[]})

def add_reviewed_coverage(catalog,doc):
    """Explicit owner-reviewed metadata only; never raw HTML or the manifest itself.
    Idempotent coverage by route/state/producer, no user/account identifiers.
    """
    validate(doc)
    if catalog.get("schemaVersion")!=1 or not isinstance(catalog.get("versions"),dict):raise ValueError("invalid public catalog")
    version=doc["version"]
    row=catalog["versions"].setdefault(version,{"version":version,"firstObservedAt":None,"lastObservedAt":None,"pages":{},"assets":{},"completeness":"reference-only","releaseNotes":[],"apiEvidence":[]})
    at=doc["observedAt"]
    coverage=row.setdefault("authenticatedCoverage",[])
    key=(doc["route"],doc["state"],doc["producer"])
    entry=next((x for x in coverage if (x["route"],x["state"],x["producer"])==key),None)
    if entry is None:
        entry={"route":key[0],"state":key[1],"producer":key[2],"firstObservedAt":at,"lastObservedAt":at,"classification":"owner-reviewed-authenticated-structure"}
        coverage.append(entry)
    else:
        entry["firstObservedAt"]=min(entry["firstObservedAt"],at)
        entry["lastObservedAt"]=max(entry["lastObservedAt"],at)
    for evidence in doc["apiEvidence"]:
        projected={**evidence,"producer":doc["producer"],"observedAt":at}
        if projected not in row["apiEvidence"]:row["apiEvidence"].append(projected)
    # The public version row intentionally omits authenticated structure hashes and counts.
    return catalog

if __name__=="__main__":
    ap=argparse.ArgumentParser(description="Local-only metadata projection; no network or upload")
    sub=ap.add_subparsers(dest="cmd",required=True)
    p=sub.add_parser("project");p.add_argument("html",type=Path);p.add_argument("output",type=Path);p.add_argument("--version",required=True);p.add_argument("--observed-at",required=True);p.add_argument("--producer",choices=sorted(PRODUCERS),default="local-script");p.add_argument("--route",choices=sorted(ROUTES),required=True);p.add_argument("--state",choices=sorted(STATES),default="default")
    v=sub.add_parser("validate");v.add_argument("manifest",type=Path)
    m=sub.add_parser("reviewed-coverage");m.add_argument("manifest",type=Path);m.add_argument("catalog",type=Path);m.add_argument("--approve-public-metadata",action="store_true",required=True)
    args=ap.parse_args()
    if args.cmd=="project":
        if args.html.stat().st_size>4*1024*1024:raise SystemExit("local HTML size limit")
        doc=project(args.html.read_bytes(),args.version,args.observed_at,args.producer,args.route,args.state)
        with args.output.open("x",encoding="utf-8") as out:json.dump(doc,out,indent=2,sort_keys=True);out.write("\n")
        print("Local structure-only manifest written. Review before sharing.")
    else:
        if args.manifest.stat().st_size>256*1024:raise SystemExit("manifest size limit")
        doc=validate(json.loads(args.manifest.read_text()))
        if args.cmd=="reviewed-coverage":
            catalog=json.loads(args.catalog.read_text())
            atomic_json(args.catalog,add_reviewed_coverage(catalog,doc))
            print("Reviewed route/state coverage and passive API evidence added to local catalog. No upload performed.")
        else:print("Valid structure-only manifest; no upload performed.")
