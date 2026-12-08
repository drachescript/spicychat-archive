#!/usr/bin/env python3
"""Local proposal validation only. Deliberately no import or publication action."""
import argparse
from collections import Counter
from decimal import Decimal
import json
import math
from pathlib import Path
import re
from web_api_version_import import valid_date, valid_version, stamp

CONTRACT = "spicychat-api-version-research-companion-draft-v1"
MAX_BYTES = 256 * 1024
MAX_GROUPS = 1_000_000
MAX_ROWS = 128 * MAX_GROUPS
CONSTANTS = {
    "contract": CONTRACT, "schemaVersion": 1, "contractStatus": "proposal-only",
    "producer": "inspector", "classification": "observed-passive-aggregate",
    "scope": "native-generation-responses", "method": "POST", "routeTemplate": "/chat",
    "durationPolicy": {"unit":"ms","percentiles":"nearest-rank","median":"middle-or-mean-of-two",
        "fetch":"request start to response headers",
        "xhr":"request start to loadend observation (may include response processing)"},
    "coveragePolicy": "Retained observations only; bounds are not deployment times or continuous coverage. Missing means missing from a retained available map; unavailable is not missing. No frontend DOM version inference. Overlapping reports are not additive.",
}
COVERAGE = """scannedNetworkRows routeResponseRows excludedNoHttpStatus excludedUnidentified
excludedNoObservationTime duplicateRepresentations ambiguousIdentityGroups excludedAmbiguousRows
eligibleResponses ambiguousRequestStartResponses knownProducerResponses unknownProducerResponses""".split()
QUALITY = "valid missing malformed conflicting unavailable".split()
PAIR = "pairedResponses unpairedResponses equalVersionResponses differentVersionResponses".split()
COHORT = "responseCount firstObservedAt lastObservedAt httpStatusCounts responseDurationMs durationByTransport".split()
TIMING_COUNTS = "sampleCount unavailableCount conflictingCount".split()
STATS = "minimum median p90 p95 p99 maximum".split()
PRODUCER = re.compile(r"[0-9]{1,5}\.[0-9]{1,5}\.[0-9]{1,5}")

def need(condition, field):
    if not condition:
        raise ValueError("Invalid companion: " + field)

def keys(obj, expected, field):
    need(isinstance(obj, dict) and set(obj) == set(expected), field + " fields")

def count(x, field, *, positive=False, maximum=MAX_ROWS):
    need(type(x) is int and int(positive) <= x <= maximum, field)
    return x

def producer(x):
    return isinstance(x, str) and PRODUCER.fullmatch(x) is not None

def distribution(obj, key_check, total, field):
    need(isinstance(obj, dict), field)
    for k, v in obj.items():
        need(key_check(k), field + " key")
        count(v, field, positive=True)
    need(sum(obj.values()) == total, field + " total")

def bounds(a, b, total, field):
    if not total:
        need(a is None and b is None, field)
        return None, None
    aa, bb = stamp(a), stamp(b)
    need(aa is not None and bb is not None and aa <= bb, field)
    return aa, bb

def timing(obj, total, field, extra=()):
    keys(obj, [*TIMING_COUNTS, *STATS, *extra], field)
    ns = [count(obj[k], field + "." + k) for k in TIMING_COUNTS]
    need(sum(ns) == total, field + " partition")
    vals = [obj[k] for k in STATS]
    if not ns[0]:
        need(all(x is None for x in vals), field + " empty statistics")
    else:
        need(all(type(x) in (int,float) and 0 <= x <= 86_400_000 and math.isfinite(x) for x in vals), field + " numeric bounds")
        need(vals == sorted(vals), field + " monotonic statistics")
        need(all(Decimal(str(x))*1000 == (Decimal(str(x))*1000).to_integral_value() for x in vals), field + " millisecond precision")
        if ns[0] == 1:
            need(vals[0] == vals[-1], field + " one sample")
    return ns

def cohort(obj, field, version=False):
    keys(obj, [*COHORT, *(["apiVersion"] if version else [])], field)
    n = count(obj["responseCount"], field, positive=version, maximum=MAX_GROUPS)
    interval = bounds(obj["firstObservedAt"], obj["lastObservedAt"], n, field + " interval")
    distribution(obj["httpStatusCounts"], lambda k: re.fullmatch(r"[1-5][0-9]{2}", k) is not None, n, field + " statuses")
    ts = timing(obj["responseDurationMs"], n, field + " timing")
    transport = obj["durationByTransport"]
    need(isinstance(transport,dict) and set(transport) <= {"fetch","xhr"}, field + " transport")
    tn, counts, lows, highs = 0, [0,0,0], [], []
    for row in transport.values():
        need(isinstance(row,dict), field + " transport row")
        k = count(row.get("responseCount"), field + " transport count", positive=True)
        tn += k
        part = timing(row, k, field + " transport timing", ("responseCount",))
        counts = [a+b for a,b in zip(counts,part)]
        if part[0]:
            lows.append(row["minimum"]); highs.append(row["maximum"])
    need(tn == n and counts == ts, field + " transport partition")
    if ts[0]:
        need(min(lows) == obj["responseDurationMs"]["minimum"] and max(highs) == obj["responseDurationMs"]["maximum"], field + " transport extrema")
    return n, interval

def validate(doc):
    keys(doc, [*CONSTANTS, "reportDate", "producerVersion", "exporterVersion", "observedFrom", "observedTo",
               "coverage", "headerQuality", "pairCoverage", "versionPairs", "overall", "apiVersions"], "root")
    need(all(doc[k] == v for k,v in CONSTANTS.items()) and type(doc["schemaVersion"]) is int, "constants")
    need(valid_date(doc["reportDate"]), "reportDate")
    need(doc["exporterVersion"] is None or producer(doc["exporterVersion"]), "exporterVersion")
    c = doc["coverage"]
    keys(c, [*COVERAGE,"producerVersionCounts"], "coverage")
    for k in COVERAGE:
        count(c[k], "coverage." + k)
    n = c["eligibleResponses"]; ambiguous = c["ambiguousIdentityGroups"]; duplicates = c["duplicateRepresentations"]
    need(c["routeResponseRows"] <= c["scannedNetworkRows"], "route coverage")
    excluded = sum(c[k] for k in ("excludedNoHttpStatus","excludedUnidentified","excludedNoObservationTime"))
    need(n == c["routeResponseRows"] - excluded - duplicates - ambiguous, "response identity accounting")
    need(n + ambiguous <= MAX_GROUPS and duplicates <= 127*(n+ambiguous), "identity group limits")
    need(2*ambiguous <= c["excludedAmbiguousRows"] <= ambiguous+duplicates and c["excludedAmbiguousRows"] <= 128*ambiguous, "ambiguous rows")
    need(c["knownProducerResponses"] + c["unknownProducerResponses"] == n, "producer coverage")
    pd = c["producerVersionCounts"]
    distribution(pd, producer, c["knownProducerResponses"], "producer versions")
    expected = next(iter(pd)) if n and not c["unknownProducerResponses"] and len(pd)==1 else None
    need(doc["producerVersion"] == expected, "producerVersion")
    interval = bounds(doc["observedFrom"],doc["observedTo"],n,"observation interval")
    q = doc["headerQuality"]
    keys(q, ["responseApiVersion","requestAppVersion"], "headerQuality")
    for row in q.values():
        keys(row, QUALITY, "header quality")
        need(sum(count(row[k], k) for k in QUALITY)==n, "header quality partition")
    av, rv = q["responseApiVersion"]["valid"], q["requestAppVersion"]["valid"]
    need(c["ambiguousRequestStartResponses"] <= q["requestAppVersion"]["conflicting"], "request-start conflicts")
    pc = doc["pairCoverage"]; keys(pc, PAIR, "pairCoverage")
    for k in PAIR: count(pc[k], k)
    paired=pc["pairedResponses"]
    need(max(0,av+rv-n) <= paired <= min(av,rv), "paired coverage")
    need(paired+pc["unpairedResponses"]==n and pc["equalVersionResponses"]+pc["differentVersionResponses"]==paired,"pair partition")
    overall=doc["overall"]
    on, oi = cohort(overall,"overall")
    need(on==n and oi==interval and overall["firstObservedAt"]==doc["observedFrom"] and overall["lastObservedAt"]==doc["observedTo"], "overall interval/count")
    versions=doc["apiVersions"]; need(isinstance(versions,list) and len(versions)<=128,"apiVersions limit")
    counts={}; statuses=Counter(); transport_counts=Counter(); timing_counts=Counter(); transport_timing=Counter()
    for row in versions:
        k, bi=cohort(row,"version cohort",True)
        v=row["apiVersion"]; need(valid_version(v) and v not in counts,"unique API version")
        counts[v]=k
        need(interval[0] is not None and interval[0]<=bi[0]<=bi[1]<=interval[1],"version interval")
        statuses.update(row["httpStatusCounts"])
        timing_counts.update({key:row["responseDurationMs"][key] for key in TIMING_COUNTS})
        for tr, part in row["durationByTransport"].items():
            transport_counts[tr]+=part["responseCount"]
            for key in TIMING_COUNTS: transport_timing[(tr,key)]+=part[key]
            if part["sampleCount"]:
                whole=overall["durationByTransport"].get(tr,{})
                need(whole.get("sampleCount",0)>0 and whole["minimum"]<=part["minimum"]<=part["maximum"]<=whole["maximum"],"version transport extrema")
        if row["responseDurationMs"]["sampleCount"]:
            whole=overall["responseDurationMs"]; part=row["responseDurationMs"]
            need(whole["sampleCount"]>0 and whole["minimum"]<=part["minimum"]<=part["maximum"]<=whole["maximum"],"version extrema")
    need(sum(counts.values())==av,"API version coverage")
    need(all(v<=overall["httpStatusCounts"].get(k,0) for k,v in statuses.items()),"version status marginals")
    need(all(v<=overall["durationByTransport"].get(k,{}).get("responseCount",0) for k,v in transport_counts.items()),"version transport marginals")
    need(all(v<=overall["responseDurationMs"][k] for k,v in timing_counts.items()),"version timing marginals")
    need(all(v<=overall["durationByTransport"].get(tr,{}).get(k,0) for (tr,k),v in transport_timing.items()),"version transport timing marginals")
    pairs=doc["versionPairs"]; need(isinstance(pairs,list) and len(pairs)<=1024,"versionPairs limit")
    seen=set(); marginals=Counter(); equal=0; total=0
    for row in pairs:
        keys(row, ["requestAppVersion","responseApiVersion","responseCount"],"version pair")
        a,b=row["requestAppVersion"],row["responseApiVersion"]
        need(valid_version(a) and valid_version(b) and b in counts and (a,b) not in seen,"pair versions")
        seen.add((a,b)); k=count(row["responseCount"],"pair count",positive=True)
        marginals[b]+=k; total+=k; equal+=k if a==b else 0
    need(total==paired and equal==pc["equalVersionResponses"],"pair totals")
    need(all(k<=counts[v] for v,k in marginals.items()),"pair API marginals")
    return doc

def no_duplicate_keys(pairs):
    obj={}
    for k,v in pairs:
        need(k not in obj,"duplicate JSON key")
        obj[k]=v
    return obj

def load(path):
    with Path(path).open("rb") as f:
        raw=f.read(MAX_BYTES+1)
    need(len(raw)<=MAX_BYTES,"byte limit")
    def bad_constant(_): raise ValueError("Invalid companion: nonfinite JSON constant")
    return validate(json.loads(raw.decode("utf-8"),object_pairs_hook=no_duplicate_keys,parse_constant=bad_constant))

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("manifest",type=Path)
    args=p.parse_args()
    load(args.manifest)
    print("Valid local draft aggregate. Not an approved publication contract.")
