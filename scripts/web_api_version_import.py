#!/usr/bin/env python3
"""Strict aggregate-only API version evidence; independent of frontend captures."""
import argparse
from datetime import date
import json
from pathlib import Path
import re
from web_version_archive import VERSION, parse_time, atomic_json

CONTRACT="spicychat-api-version-observations-v1"
KEYS={"contract","schemaVersion","producer","producerVersion","classification",
      "reportDate","observedFrom","observedTo","scope","method","routeTemplate",
      "headerName","eligibleResponses","headerBearingResponses","versionCounts"}
MAX_RESPONSES=10_000_000
UTC=re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?Z$")
# Only a short conventional version-header name, never header contents or a map.
HEADER=re.compile(r"^(?:x-)?(?:api|app|server|service|backend|build|spicychat)(?:-[a-z]{1,16}){0,3}-version$|^version$")
def valid_version(v):
    return isinstance(v,str) and VERSION.fullmatch(v) is not None
def valid_date(v):
    if not isinstance(v,str) or not re.fullmatch(r"\d{4}-\d\d-\d\d",v):return False
    try:return date.fromisoformat(v).isoformat()==v
    except ValueError:return False
def stamp(v):
    return parse_time(v) if isinstance(v,str) and UTC.fullmatch(v) else None
def validate(doc):
    if not isinstance(doc,dict) or set(doc)!=KEYS:raise ValueError("unexpected aggregate fields")
    if doc["contract"]!=CONTRACT or type(doc["schemaVersion"]) is not int or doc["schemaVersion"]!=1:raise ValueError("unsupported contract")
    if doc["producer"]!="inspector" or (doc["producerVersion"] is not None and not valid_version(doc["producerVersion"])):raise ValueError("invalid producer")
    if doc["classification"] not in ("observed-passive-aggregate","owner-reported-aggregate"):raise ValueError("invalid evidence classification")
    if not valid_date(doc["reportDate"]):raise ValueError("invalid report date")
    a,b=doc["observedFrom"],doc["observedTo"]
    if a is None and b is None:
        if doc["classification"]=="observed-passive-aggregate":raise ValueError("direct evidence requires observation interval")
    elif not stamp(a) or not stamp(b) or stamp(a)>stamp(b):
        raise ValueError("invalid UTC observation interval")
    if doc["scope"]!="native-generation-responses":raise ValueError("unsupported response scope")
    if (doc["method"],doc["routeTemplate"]) not in ((None,None),("POST","/chat")):raise ValueError("unsupported route/method")
    h=doc["headerName"]
    if h is not None and (not isinstance(h,str) or not HEADER.fullmatch(h)):raise ValueError("unsupported header name; review extension")
    if doc["classification"]=="observed-passive-aggregate" and (h is None or doc["method"] is None):raise ValueError("direct evidence requires attributed header and route")
    n=doc["headerBearingResponses"];total=doc["eligibleResponses"]
    if type(n) is not int or not 0<n<=MAX_RESPONSES:raise ValueError("invalid header-bearing count")
    if total is not None and (type(total) is not int or not n<=total<=MAX_RESPONSES):raise ValueError("invalid eligible count")
    counts=doc["versionCounts"]
    if not isinstance(counts,dict) or not 0<len(counts)<=128 or any(not valid_version(v) or type(c) is not int or not 0<c<=MAX_RESPONSES for v,c in counts.items()) or sum(counts.values())!=n:
        raise ValueError("invalid version distribution")
    return doc

def add_reviewed_observations(catalog,doc):
    """Never infer a frontend version or update HTTP observation timestamps."""
    validate(doc)
    if not isinstance(catalog,dict) or catalog.get("schemaVersion")!=1 or not isinstance(catalog.get("versions"),dict):raise ValueError("invalid public catalog")
    rows=catalog.setdefault("apiVersionObservations",[])
    if not isinstance(rows,list):raise ValueError("invalid aggregate history")
    if doc in rows:return catalog
    if len(rows)>=1000:raise ValueError("aggregate history limit; review before expanding")
    # Reports are independent samples, not additive traffic totals.
    rows.append(json.loads(json.dumps(doc)))
    return catalog

def main():
    p=argparse.ArgumentParser(description="Validate or locally import reviewed API version aggregates; no upload")
    sub=p.add_subparsers(dest="cmd",required=True)
    v=sub.add_parser("validate");v.add_argument("manifest",type=Path)
    m=sub.add_parser("reviewed-import");m.add_argument("manifest",type=Path);m.add_argument("catalog",type=Path);m.add_argument("--approve-public-metadata",action="store_true",required=True)
    a=p.parse_args()
    if a.manifest.stat().st_size>64*1024:raise SystemExit("manifest size limit")
    doc=validate(json.loads(a.manifest.read_text()))
    if a.cmd=="reviewed-import":
        catalog=json.loads(a.catalog.read_text())
        atomic_json(a.catalog,add_reviewed_observations(catalog,doc))
    print("Valid aggregate evidence. No raw response, header map, identifier or upload.")
if __name__=="__main__":main()
