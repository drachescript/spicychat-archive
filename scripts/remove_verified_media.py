"""One-time removal of the owner-confirmed, verified media backup only.

Never deletes bot JSON, indexes, source URLs or history. Refuses unexpected
inventory, validates a pinned backup manifest, and checks every batch response.
"""
from __future__ import annotations
import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re

from export_media_backup import inventory, validate_key

RUN_ID = "46459955838"
EXPECTED_OBJECTS = 16602
EXPECTED_BYTES = 1999994650
EXPECTED_PARTS = 5
SHA = re.compile(r"[0-9a-f]{64}")
BATCH = 1000

def checked_manifest(path: Path, sums: Path):
    raw = path.read_bytes()
    checks = {}
    for line in sums.read_text(encoding="utf-8").splitlines():
        fields = line.split("  ", 1)
        if len(fields) != 2 or not SHA.fullmatch(fields[0]) or fields[1] in checks:
            raise ValueError("Malformed backup checksum list")
        checks[fields[1]] = fields[0]
    if checks.get(path.name) != hashlib.sha256(raw).hexdigest():
        raise ValueError("Backup manifest checksum mismatch")
    m = json.loads(raw)
    if (m.get("schemaVersion") != 1 or m.get("githubRunId") != RUN_ID
            or m.get("verified") is not True or m.get("r2Deleted") != 0
            or m.get("bucket") != "spicychat-archiv" or m.get("prefix") != "media/"
            or m.get("objectCount") != EXPECTED_OBJECTS or m.get("objectBytes") != EXPECTED_BYTES):
        raise ValueError("Not the approved, verified backup")
    parts = m.get("parts")
    objects = m.get("objects")
    if not isinstance(parts,list) or len(parts) != EXPECTED_PARTS or not isinstance(objects,list) or len(objects) != EXPECTED_OBJECTS:
        raise ValueError("Incomplete backup manifest")
    names = {f"archive-media-{i:02d}.zip" for i in range(1, EXPECTED_PARTS+1)}
    if {p.get("file") for p in parts} != names or set(checks) != names | {path.name}:
        raise ValueError("Unexpected ZIP parts")
    for p in parts:
        if not SHA.fullmatch(str(p.get("sha256",""))) or checks[p["file"]] != p["sha256"] or type(p.get("objects")) is not int or p["objects"] <= 0:
            raise ValueError("Invalid ZIP part evidence")
    rows = {}
    counts = Counter()
    for o in objects:
        key = o.get("key")
        validate_key(key,"media/")
        if (key in rows or type(o.get("size")) is not int or o["size"] < 0
                or not isinstance(o.get("etag"),str) or not o["etag"]
                or not SHA.fullmatch(str(o.get("sha256",""))) or o.get("part") not in names):
            raise ValueError("Invalid backed-up object")
        rows[key] = {k:o[k] for k in ("key","size","etag")}
        counts[o["part"]] += 1
    if sum(o["size"] for o in rows.values()) != EXPECTED_BYTES or any(counts[p["file"]] != p["objects"] for p in parts):
        raise ValueError("Backup totals do not reconcile")
    return rows

def remove(store, approved, *, allow_resume=False):
    before = inventory(store)
    if any(approved.get(o["key"]) != o for o in before):
        raise RuntimeError("Unexpected or changed media inventory; no deletion")
    if not allow_resume and len(before) != len(approved):
        raise RuntimeError("Media inventory does not exactly match backup; no deletion")
    # Re-read inventory immediately before mutation. The shared writer lock
    # serializes Archive jobs; no external writers may use this media namespace.
    if inventory(store) != before:
        raise RuntimeError("Media inventory changed during preflight; no deletion")
    deleted = 0
    attempted = False
    try:
        for i in range(0,len(before),BATCH):
            batch = before[i:i+BATCH]
            keys = {o["key"] for o in batch}
            attempted = True
            response = store.s3.delete_objects(
                Bucket=store.bucket,Delete={"Objects":[{"Key":o["key"]} for o in batch],"Quiet":False})
            got = [o.get("Key") for o in response.get("Deleted",[])]
            if response.get("Errors") or len(got)!=len(keys) or set(got)!=keys:
                raise RuntimeError("Media batch deletion incomplete; stop and reconcile")
            deleted += len(batch)
            print(f"Confirmed deletion of {deleted:,}/{len(before):,} backed-up media objects",flush=True)
        after = inventory(store)
        if after:
            raise RuntimeError("Media remains after deletion; stop and reconcile")
    finally:
        if attempted:
            # Batch deletes bypass the incremental usage ledger. Reconcile from
            # the complete live listing even when a partial delete fails.
            usage = store.recalculate_usage()
    if not attempted:
        usage = store.recalculate_usage()
    if usage.get("mediaBytes") != 0:
        raise RuntimeError("Reconciled usage still contains media")
    return {
        "schemaVersion":1,"backupRunId":RUN_ID,"status":"completed",
        "completedAt":datetime.now(timezone.utc).isoformat(),
        "backupObjects":len(approved),"alreadyAbsent":len(approved)-len(before),
        "deletedObjects":deleted,"deletedPayloadBytes":sum(o["size"] for o in before),
        "remainingMediaObjects":0,"remainingMediaBytes":0,
        "reconciledTotalPayloadBytes":usage["totalBytes"],"reconciledObjects":usage["objects"]
    }

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--manifest",type=Path,required=True)
    p.add_argument("--checksums",type=Path,required=True)
    p.add_argument("--quota",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--allow-resume",action="store_true")
    args=p.parse_args()
    from archive import load_config
    from storage_r2 import R2ArchiveStore
    config=load_config()
    storage=config["storage"]
    if (storage["mode"]!="r2" or storage["r2"]["media_limit_bytes"]!=0
            or config["crawler"]["image_archive_enabled"] is not False
            or config["crawler"]["image_budget"]!=0):
        raise RuntimeError("Links-only policy must remain active")
    quota=json.loads(args.quota.read_text())
    u=quota.get("usage") or {}
    guard=storage["quota_guard"]
    if (quota.get("selectedMode")!="r2" or quota.get("r2ReadAllowed") is not True
            or quota.get("imagesAllowed") is not False
            or type(u.get("classA")) is not int or u["classA"]<0
            or u["classA"]+5000>=int(guard["class_a_pause"])
            or type(u.get("classB")) is not int or u["classB"]<0
            or u["classB"]+50000>=int(guard["class_b_pause"])):
        raise RuntimeError("Fresh quota guard did not permit safe cleanup")
    approved=checked_manifest(args.manifest,args.checksums)
    store=R2ArchiveStore(config)
    if not store.is_migrated():
        raise RuntimeError("Archive migration marker missing")
    result=remove(store,approved,allow_resume=args.allow_resume)
    args.output.write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(result,indent=2),flush=True)

if __name__=="__main__":
    main()
