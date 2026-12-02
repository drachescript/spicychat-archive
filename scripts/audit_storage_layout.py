#!/usr/bin/env python3
"""Read-only bucket layout and discovery-shard overlap audit.

Object existence and locator overlap are NOT evidence of historical equivalence.
This program only LISTs and GETs R2 objects; no content, IDs or object keys are
published. The report is written to a local file for the workflow artifact.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import gzip
import json
from pathlib import Path
import re

MAX_LIST_PAGES = 2400
MAX_JOURNALS = 128
SAMPLES_PER_GROUP = 20
RECORD_SAMPLES_PER_SHARD = 8
UUID = re.compile(r"^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$")
HEX = re.compile(r"^[0-9a-f]{2}\.json$")


def prefixes(config):
    r = (config.get("storage") or {}).get("r2") or {}
    return {k: str(r.get(k) or default).strip("/") + "/" for k, default in {
        "bot_prefix":"bots", "media_prefix":"media", "rankings_prefix":"rankings",
        "meta_prefix":"_meta", "discovery_shard_prefix":"discovery/shards",
        "discovery_index_prefix":"indexes/discovery"}.items()}


def category(key, p):
    for field, label in (("bot_prefix","botObjects"),("media_prefix","media"),
                         ("rankings_prefix","rankings"),("discovery_shard_prefix","discoveryShards"),
                         ("discovery_index_prefix","discoveryLocators")):
        if key.startswith(p[field]):
            return label
    if key.startswith(p["meta_prefix"]):
        rest = key[len(p["meta_prefix"]):]
        if rest.startswith("character-optimization-"):
            return "researchCheckpoints"
        if rest.startswith("discovery-locator-journal/"):
            return "discoveryLocatorJournals"
        if rest.startswith("discovery-journal/"):
            return "discoveryIdJournals"
        if rest.startswith("bot-fingerprints"):
            return "fingerprintMetadata"
        if rest.startswith("discovery-order") or rest.startswith("discovered-ids"):
            return "discoveryOrderMetadata"
        return "otherCrawlerMetadata"
    if key.startswith("indexes/text-search"):
        return "textSearchIndexes"
    if key.startswith("indexes/"):
        return "otherIndexes"
    if key.startswith("lorebooks/"):
        return "lorebookObjects"
    if key.startswith("rulebooks/"):
        return "rulebookObjects"
    return "otherObjects"


def quota_allows(status, config):
    u=status.get("usage") or {}
    g=(config.get("storage") or {}).get("quota_guard") or {}
    return (status.get("selectedMode")=="r2" and status.get("r2ReadAllowed") is True
            and all(type(u.get(k)) is int and u[k]>=0 for k in ("classA","classB","storageBytes"))
            and u["classA"]+MAX_LIST_PAGES+25000 < int(g.get("class_a_pause") or 950000)
            and u["classB"]+2000+50000 < int(g.get("class_b_pause") or 6000000))


def object_metadata(obj):
    """Validate S3 metadata without exposing object keys or content in logs."""
    if not isinstance(obj,dict):
        raise RuntimeError("Invalid bucket inventory object row")
    key,size=obj.get("Key"),obj.get("Size")
    if not isinstance(key,str) or not key:
        raise RuntimeError("Invalid bucket inventory object key")
    if isinstance(size,bool) or not isinstance(size,int) or size<0:
        raise RuntimeError("Invalid bucket inventory object size")
    return key,int(size)


def inventory(store, p, max_pages=MAX_LIST_PAGES):
    categories=defaultdict(lambda: {"objects":0,"bytes":0})
    samples=defaultdict(list)
    media_shape=Counter()
    bots=set()
    shards={}
    locators=[]
    journals=[]
    total_objects=total_bytes=pages=0
    token=None
    tokens=set()
    while True:
        if pages>=max_pages:
            raise RuntimeError("Bucket inventory page cap reached; refusing partial totals")
        args={"Bucket":store.bucket,"MaxKeys":1000}
        if token:
            args["ContinuationToken"]=token
        page=store.s3.list_objects_v2(**args)
        pages+=1
        for obj in page.get("Contents") or []:
            key,size=object_metadata(obj)
            label=category(key,p)
            categories[label]["objects"]+=1
            categories[label]["bytes"]+=size
            total_objects+=1
            total_bytes+=size
            if label in {"lorebookObjects","rankings","otherIndexes","textSearchIndexes","discoveryLocators","researchCheckpoints"} and key.endswith(".json"):
                samples[label].append((key,size))
            if label=="media":
                relative=key[len(p["media_prefix"]):]
                match=re.fullmatch(r"([0-9a-f]{2})/([0-9a-f]{64})\.[a-zA-Z0-9]{1,10}",relative)
                kind="contentAddressed" if match and match.group(2).startswith(match.group(1)) else "unrecognized"
                media_shape[kind+"Objects"]+=1
                media_shape[kind+"Bytes"]+=size
            if label=="botObjects":
                bid=key.rsplit("/",1)[-1].removesuffix(".json")
                if UUID.fullmatch(bid) and key==store.bot_key(bid):
                    bots.add(bid)
            elif label=="discoveryShards" and key.endswith(".json"):
                shards[key]=size
            elif label=="discoveryLocators" and HEX.fullmatch(key[len(p["discovery_index_prefix"]):]):
                locators.append(key)
            elif label=="discoveryLocatorJournals" and key.endswith(".json"):
                journals.append(key)
        if not page.get("IsTruncated"):
            break
        token=page.get("NextContinuationToken")
        if not isinstance(token,str) or not token or token in tokens:
            raise RuntimeError("Bucket inventory continuation token missing or repeated")
        tokens.add(token)
    if sum(x["bytes"] for x in categories.values())!=total_bytes or sum(x["objects"] for x in categories.values())!=total_objects:
        raise RuntimeError("Storage category totals do not reconcile")
    return {"categories":dict(sorted(categories.items())), "objects":total_objects,
            "bytes":total_bytes,"listPages":pages,"mediaKeyShape":dict(media_shape)},bots,shards,locators,journals,samples


def read_locators(store, locators, journals, shards, p, standalone_ids=()):
    """Aggregate live references from both locator files and pending journals."""
    refs=defaultdict(set)
    missing_shard_refs=0
    invalid=0
    invalid_files=0
    journal_shards=set()
    absent_with_standalone=0
    targets_by_id={}
    conflicting_ids=set()
    def add(bid,key,expected_prefix=None):
        nonlocal missing_shard_refs,invalid,absent_with_standalone
        if (not isinstance(bid,str) or not UUID.fullmatch(bid)
                or (expected_prefix is not None and not bid.startswith(expected_prefix))
                or not isinstance(key,str) or not key.startswith(p["discovery_shard_prefix"])):
            invalid+=1
            return
        prior=targets_by_id.setdefault(bid,key)
        if prior!=key:
            conflicting_ids.add(bid)
        if key not in shards:
            missing_shard_refs+=1
            absent_with_standalone+=int(bid in standalone_ids)
            return
        refs[key].add(bid)
    for key in sorted(locators):
        row=store.get_json(key,None)
        prefix=key.rsplit("/",1)[-1][:2]
        if (not isinstance(row,dict) or row.get("schemaVersion")!=1
                or row.get("prefix")!=prefix or not isinstance(row.get("bots"),dict)
                or row.get("count")!=len(row["bots"])):
            invalid_files+=1
            continue
        for bid,shard in row["bots"].items():
            add(bid,shard,prefix)
    examined_journals=sorted(journals)[:MAX_JOURNALS]
    for key in examined_journals:
        row=store.get_json(key,None)
        if (not isinstance(row,dict) or row.get("schemaVersion")!=1
                or not isinstance(row.get("ids"),list) or not isinstance(row.get("shard"),str)):
            invalid_files+=1
            continue
        journal_shards.add(row["shard"])
        for bid in row["ids"]:
            add(bid,row["shard"])
    stats={"locatorFiles":len(locators),"journalFiles":len(journals),
           "journalsRead":len(examined_journals),"invalidFiles":invalid_files,
           "invalidReferenceRows":invalid,"referencesToAbsentShards":missing_shard_refs,
           "referencesToAbsentShardsWithStandalone":absent_with_standalone,
           "referencesToAbsentShardsWithoutStandalone":missing_shard_refs-absent_with_standalone,
           "distinctReferencedIds":len(targets_by_id),"idsWithConflictingShardTargets":len(conflicting_ids),
           "allListedLocatorFilesReadable":invalid_files==0 and invalid==0 and len(examined_journals)==len(journals),
           "referenceConsistencyVerified":invalid_files==0 and invalid==0 and missing_shard_refs==0 and not conflicting_ids and len(examined_journals)==len(journals)}
    return refs,journal_shards,stats


def locator_groups(shards, refs, bots, journal_shards):
    groups=defaultdict(list)
    stats=defaultdict(lambda: {"shards":0,"bytes":0,"referencedMembers":0,"membersWithStandalone":0,"pendingJournalShards":0})
    for key,size in shards.items():
        members=refs.get(key,set())
        materialized=len(members & bots)
        label=("noKnownLocator" if not members else
               "allReferencedMembersHaveStandalone" if materialized==len(members) else
               "someReferencedMembersHaveStandalone" if materialized else
               "noReferencedMembersHaveStandalone")
        groups[label].append(key)
        s=stats[label]
        s["shards"]+=1
        s["bytes"]+=size
        s["referencedMembers"]+=len(members)
        s["membersWithStandalone"]+=materialized
        s["pendingJournalShards"]+=int(key in journal_shards)
    return groups,dict(sorted(stats.items()))


def stable_sample(keys, limit):
    return sorted(keys,key=lambda k:hashlib.sha256(("storage-audit-v1:"+k).encode()).digest())[:limit]


def structurally_contains(new, old):
    """Strict recursive preservation check; lists must match in order and full.
    This is only a structural signal, never a historical-equivalence proof.
    """
    if isinstance(old,dict):
        return isinstance(new,dict) and all(k in new and structurally_contains(new[k],v) for k,v in old.items())
    if isinstance(old,list):
        return isinstance(new,list) and len(new)==len(old) and all(structurally_contains(a,b) for a,b in zip(new,old))
    return type(new) is type(old) and new==old


def historical_value_evidence(old,new):
    """Count original lastKnown fields still equal or present in same-path history.
    No inference from similar text, and no claim of full record equivalence.
    """
    c=Counter()
    def leaves(value,prefix=""):
        if isinstance(value,dict):
            for k,v in value.items():
                yield from leaves(v,prefix+"."+k if prefix else k)
        else:
            yield prefix,value
    known=dict(leaves(new.get("lastKnown") or {}))
    history=defaultdict(list)
    for e in new.get("fieldHistory") or []:
        if isinstance(e,dict) and isinstance(e.get("path"),str):
            history[e["path"]].extend(e[k] for k in ("from","to") if k in e)
    for path,value in leaves(old.get("lastKnown") or {}):
        c["originalLastKnownFields"]+=1
        if path in known and structurally_contains(known[path],value):
            c["originalFieldsInLastKnown"]+=1
        elif any(structurally_contains(v,value) for v in history[path]):
            c["originalFieldsInSamePathHistory"]+=1
        else:
            c["originalFieldsWithoutExactEvidence"]+=1
    return c


def compression_evidence(value):
    raw=json.dumps(value,ensure_ascii=False,separators=(",",":")).encode()
    a=len(gzip.compress(raw,compresslevel=6,mtime=0))
    b=len(gzip.compress(raw,compresslevel=9,mtime=0))
    return {"rawJsonBytes":len(raw),"gzip6Bytes":a,"gzip9Bytes":b,
            "gzip9PositiveReductionBytes":max(0,a-b)}


def sample_shards(store, groups, shards, refs, bots):
    """Check actual record membership, not just locator index membership."""
    output={}
    for label,keys in sorted(groups.items()):
        c=Counter()
        for key in stable_sample(keys,SAMPLES_PER_GROUP):
            c["selectedShards"]+=1
            row=store.get_json(key,None)
            if (not isinstance(row,dict) or row.get("schemaVersion")!=1
                    or not isinstance(row.get("records"),dict)
                    or row.get("count")!=len(row["records"])
                    or not all(isinstance(k,str) and UUID.fullmatch(k)
                               and isinstance(v,dict) and v.get("id")==k
                               for k,v in row["records"].items())):
                c["invalidOrUnreadableShards"]+=1
                continue
            ids=set(row["records"])
            materialized=ids & bots
            c["readableShards"]+=1
            c.update(compression_evidence(row))
            c["actualMembers"]+=len(ids)
            c["actualMembersWithStandalone"]+=len(materialized)
            c["actualMembersWithoutLocatorToThisShard"]+=len(ids-refs.get(key,set()))
            c["locatorMembersAbsentFromPayload"]+=len(refs.get(key,set())-ids)
            if ids and ids==materialized:
                c["allActualMembersHaveStandaloneShards"]+=1
                c["allActualMembersHaveStandaloneShardBytes"]+=shards[key]
            selected=stable_sample(materialized,RECORD_SAMPLES_PER_SHARD)
            preserved=0
            for bid in selected:
                c["recordComparisonsAttempted"]+=1
                standalone=store.get_json(store.bot_key(bid),None)
                if not isinstance(standalone,dict) or standalone.get("id")!=bid:
                    c["standaloneUnreadable"]+=1
                elif standalone==row["records"][bid]:
                    c["exactRecordMatches"]+=1
                    preserved+=1
                else:
                    c["differentRecordsRequireHistoryReview"]+=1
                    c.update(historical_value_evidence(row["records"][bid],standalone))
                    if structurally_contains(standalone,row["records"][bid]):
                        c["structurallyContainedDifferentRecords"]+=1
                        preserved+=1
                    else:
                        c["originalStructureNotFullyPresent"]+=1
            if ids and ids==materialized and len(selected)==len(ids):
                c["fullyComparedShardBodies"]+=1
                if preserved==len(ids):
                    c["fullyComparedStructurallyPreservedShards"]+=1
                    c["fullyComparedStructurallyPreservedShardBytes"]+=shards[key]
        output[label]=dict(c)
    return output


def snapshot_roundtrip_evidence(value):
    """Measure a reversible in-memory snapshot-table representation.
    Preserve all version metadata, ordering and repeated observations.
    Never save this representation or change the live record schema.
    """
    versions=value.get("versions")
    if not isinstance(versions,list) or not versions or any(not isinstance(v,dict) or "snapshot" not in v for v in versions):
        return {}
    if "_researchSnapshotTable" in value or any("_researchSnapshotRef" in v for v in versions):
        return {"snapshotRoundtripSkipped":1}
    table=[]
    lookup={}
    encoded=[]
    for version in versions:
        raw=json.dumps(version["snapshot"],sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False)
        if raw not in lookup:
            lookup[raw]=len(table)
            table.append(version["snapshot"])
        encoded.append({**{k:v for k,v in version.items() if k!="snapshot"},"_researchSnapshotRef":lookup[raw]})
    compact={**value,"versions":encoded,"_researchSnapshotTable":table}
    restored={k:v for k,v in compact.items() if k!="_researchSnapshotTable"}
    restored["versions"]=[{**{k:v for k,v in row.items() if k!="_researchSnapshotRef"},"snapshot":table[row["_researchSnapshotRef"]]} for row in encoded]
    def canonical(v):
        return json.dumps(v,sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False)
    if canonical(restored)!=canonical(value):
        raise RuntimeError("Snapshot table roundtrip lost data")
    original=len(gzip.compress(canonical(value).encode(),compresslevel=6,mtime=0))
    proposed=len(gzip.compress(canonical(compact).encode(),compresslevel=6,mtime=0))
    return {"snapshotRoundtripVerified":1,"snapshotRoundtripVersions":len(versions),
            "snapshotRoundtripUniqueSnapshots":len(table),
            "snapshotOriginalGzip6Bytes":original,"snapshotTableGzip6Bytes":proposed,
            "snapshotTablePositiveReductionBytes":max(0,original-proposed),
            "snapshotTableGrowthBytes":max(0,proposed-original)}


def sample_other_objects(store,samples):
    result={}
    for label,objects in sorted(samples.items()):
        sizes=dict(objects)
        keys=stable_sample(sizes,24 if label=="lorebookObjects" else 8)
        c=Counter(selectedObjects=len(keys))
        for key in keys:
            c["listedBytes"]+=sizes[key]
            # Avoid unbounded decompression and oversized research work.
            if sizes[key]>2_000_000:
                c["skippedLargeObjects"]+=1
                continue
            value=store.get_json(key,None)
            if not isinstance(value,(dict,list)):
                c["unreadableObjects"]+=1
                continue
            c["readableObjects"]+=1
            c.update(compression_evidence(value))
            if label=="lorebookObjects" and isinstance(value,dict):
                c.update(snapshot_roundtrip_evidence(value))
                versions=value.get("versions")
                if isinstance(versions,list):
                    c["versionSnapshots"]+=len(versions)
                    snapshots=[v.get("snapshot") for v in versions if isinstance(v,dict) and "snapshot" in v]
                    hashes=[hashlib.sha256(json.dumps(v,sort_keys=True,ensure_ascii=False,separators=(",",":")).encode()).digest() for v in snapshots]
                    c["exactRepeatedSnapshots"]+=len(hashes)-len(set(hashes))
        result[label]=dict(c)
    return result


def audit(store,config):
    p=prefixes(config)
    layout,bots,shards,locators,journals,samples=inventory(store,p)
    refs,journal_shards,locator_stats=read_locators(store,locators,journals,shards,p,bots)
    groups,overlap=locator_groups(shards,refs,bots,journal_shards)
    return {"schemaVersion":1,"status":"completed","generatedAt":datetime.now(timezone.utc).isoformat(),
            "readOnly":True,"layout":layout,"canonicalStandaloneBotObjects":len(bots),
            "discoveryShardObjects":len(shards),"locatorEvidence":locator_stats,
            "locatorOverlap":overlap,"actualShardSamples":sample_shards(store,groups,shards,refs,bots),
            "otherCategorySamples":sample_other_objects(store,samples),
            "limitations":[
                "LIST object bytes exclude provider metadata and billing overhead.",
                "Writer queue serializes Archive jobs, not necessarily external clients; LIST is not an atomic bucket snapshot.",
                "Locator overlap is not proof of full shard membership or historical equivalence.",
                "Actual shard membership and exact-record equality are bounded deterministic samples, not a complete proof.",
                "Different records require history/provenance review; difference alone does not establish data loss.",
                "Structural containment requires equal scalar values and ordered lists; it is a conservative signal, not proof of equivalent history or safe deletion.",
                "Fully compared shard counts apply only to sampled shards whose entire membership fits the comparison cap.",
                "Historical matches are same-path lastKnown or fieldHistory values only; source and timestamp equivalence are not established.",
                "Compression figures compare synthetic re-encoding in memory; no object is rewritten and sampled results are not bucket-wide savings estimates.",
                "Lorebook snapshot-table roundtrip compares canonical JSON with every version and its metadata intact; it is a prototype, not a reader-compatible migration.",
                "Media key shapes inventory binary objects only; no object deletion or URL reachability test is performed.",
                "Bytes in overlapping shards are exposure for investigation, not verified reclaimable bytes. No deletion or rewrite performed."]}


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--quota",type=Path,required=True)
    ap.add_argument("--output",type=Path,required=True)
    args=ap.parse_args()
    import archive
    config=archive.load_config()
    status=json.loads(args.quota.read_text(encoding="utf-8"))
    if not quota_allows(status,config):
        report={"schemaVersion":1,"status":"skipped","reason":"insufficient fresh quota headroom","readOnly":True}
    else:
        from storage_r2 import R2ArchiveStore
        report=audit(R2ArchiveStore(config),config)
    raw=json.dumps(report,indent=2,sort_keys=True,allow_nan=False)+"\n"
    args.output.write_text(raw,encoding="utf-8")
    print(raw,end="")


if __name__=="__main__":
    main()
