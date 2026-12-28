"""Validate the copy-only artifact and split it into two independent release assets."""
from datetime import datetime, timezone, timedelta
from pathlib import Path
from hashlib import sha256
import argparse
import gzip
import json
import re
import shutil
import sys

from qol_mirror import (CONTRACT, MAX_AGE_DAYS, MAX_SHARD_BYTES, MAX_RAW_SHARD_BYTES,
                        encode, iso, project, shard_for, CandidateCatalog)
from recommendation_candidates import SHARDS

DATA = re.compile(r"data/([0-9a-f]{2})\.jsonl\.gz")
INTELLIGENCE = re.compile(r"intelligence/([0-9a-f]{2})\.json\.gz")
CANDIDATES = "intelligence/candidates.json.gz"
CANDIDATE_CONTRACT = "archive-qol-mirror-candidates-v1"
FIELDS = {"id", "source", "observedAt", "createdAt", "publishedAt", "nativeUpdatedAt",
          "tags", "themes", "messages"}

def require(condition, message):
    if not condition:
        raise ValueError(message)

def read_checked(root, name, info):
    path = root / name
    require(path.is_file() and not path.is_symlink(), "Missing or invalid asset")
    size = path.stat().st_size
    require(type(info.get("bytes")) is int and size == info["bytes"] <= MAX_SHARD_BYTES, "Invalid compressed size")
    payload = path.read_bytes()
    require(sha256(payload).hexdigest() == info.get("sha256"), "Asset checksum mismatch")
    with gzip.open(path, "rb") as stream:
        raw = stream.read(MAX_RAW_SHARD_BYTES + 1)
    require(type(info.get("rawBytes")) is int and len(raw) == info["rawBytes"] <= MAX_RAW_SHARD_BYTES, "Invalid expanded size")
    return raw

def prepare(root, output, run_id, now=None):
    root, output = Path(root), Path(output)
    require(re.fullmatch(r"[1-9][0-9]{0,19}", str(run_id)) is not None, "Invalid source run ID")
    require(not output.exists(), "Output must be new")
    manifest_file = root / "manifest.json"
    require(manifest_file.is_file() and not manifest_file.is_symlink() and manifest_file.stat().st_size <= 512*1024, "Invalid source manifest")
    manifest_raw = manifest_file.read_bytes()
    m = json.loads(manifest_raw)
    require(m.get("schemaVersion") == 1 and m.get("contract") == CONTRACT, "Unknown source contract")
    at = iso(m.get("generatedAt"))
    require(at and at == m["generatedAt"], "Invalid generation time")
    now = now or datetime.now(timezone.utc)
    require(timedelta(0) <= now - datetime.fromisoformat(at) <= timedelta(hours=48), "Source artifact stale or future")
    files = m.get("files")
    require(isinstance(files, dict) and 66 <= len(files) <= 321, "Invalid asset inventory")
    require(all(isinstance(v, dict) for v in files.values()), "Invalid asset metadata")
    require(all(DATA.fullmatch(k) or INTELLIGENCE.fullmatch(k) or k == CANDIDATES for k in files), "Unrecognized asset")
    require({p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()} == set(files) | {"manifest.json"}, "Unlisted or missing asset")
    require(all(not p.is_symlink() for p in root.rglob("*")), "Symlink in input")
    require(m.get("additionalR2Reads") == m.get("additionalR2Writes") == 0, "Unexpected R2 copy usage")
    require(m.get("hashPartition") == "sha256-uuid-first-two-hex", "Invalid partition contract")
    coverage = m.get("coverage")
    require(isinstance(coverage, dict) and coverage.get("completeCatalog") is False and coverage.get("maximumObservationAgeDays") == MAX_AGE_DAYS, "Invalid coverage semantics")
    require(type(coverage.get("indexedRows")) is int and type(coverage.get("eligibleRows")) is int and 0 < coverage["eligibleRows"] <= coverage["indexedRows"], "Invalid coverage counts")
    builder = CandidateCatalog([])
    rows = 0
    for name, info in sorted(files.items()):
        match = DATA.fullmatch(name)
        if not match:
            continue
        require(set(info) == {"bytes","rawBytes","sha256","rows"}, "Invalid metadata file description")
        raw = read_checked(root, name, info)
        lines = raw.splitlines()
        require(type(info["rows"]) is int and len(lines) == info["rows"] > 0, "Row count mismatch")
        last = ""
        for line in lines:
            row = json.loads(line)
            require(isinstance(row,dict) and FIELDS <= set(row) <= FIELDS | {"nsfwEvidence"}, "Unapproved metadata field")
            bot = row["id"]
            require(isinstance(bot,str) and bot > last and shard_for(bot) == match[1], "Duplicate or misplaced ID")
            p = {**row, "schemaVersion": 1}
            # Reapply current source, visibility-shape, taxonomy and takedown checks.
            require(project(bot, {"status":"public","recommendationPublic":p}, at) == row, "Unapproved or suppressed row")
            builder.add(bot, {"status":"public","recommendationPublic":p})
            last = bot
            rows += 1
    require(rows == coverage["eligibleRows"], "Coverage mismatch")
    candidates, shards = builder.build(at)
    candidates["contract"] = CANDIDATE_CONTRACT
    candidates["kinds"] = ["all","tag","theme"]
    require(set(k for k in files if not DATA.fullmatch(k)) == {CANDIDATES} | {f"intelligence/{i:02x}.json.gz" for i in range(SHARDS)}, "Incomplete candidate set")
    for name, info in files.items():
        if DATA.fullmatch(name):
            continue
        require(set(info) == {"bytes","rawBytes","sha256"}, "Invalid candidate file description")
        raw = read_checked(root, name, info)
        wanted = candidates if name == CANDIDATES else {**shards[INTELLIGENCE.fullmatch(name)[1]], "contract":CANDIDATE_CONTRACT}
        require(json.loads(raw) == wanted, "Candidate index does not match approved metadata")
    require(m.get("compressedBytes") == sum(x["bytes"] for x in files.values()) and m.get("rawBytes") == sum(x["rawBytes"] for x in files.values()), "Size totals mismatch")
    # Only sanitized constants and checked values in the public release manifests.
    shared = {"schemaVersion":1, "contract":"archive-qol-release-v1",
              "snapshotId": f"qol-v1-{run_id}", "sourceRunId":str(run_id),
              "sourceManifestSha256":sha256(manifest_raw).hexdigest(),
              "generatedAt":at, "coverage":{"indexedRows":coverage["indexedRows"],"eligibleRows":rows,
                 "completeCatalog":False,"maximumObservationAgeDays":MAX_AGE_DAYS},
              "liveVisibilityVerified":False,"additionalR2Reads":0,"additionalR2Writes":0}
    for kind in ("data","intelligence"):
        dest = output / kind
        dest.mkdir(parents=True)
        selected = {}
        for name, info in sorted(files.items()):
            if name.startswith(kind + "/"):
                asset = Path(name).name
                shutil.copyfile(root / name, dest / asset)
                selected[asset] = info
        release = {**shared, "dataset":kind, "files":selected,
                   "compressedBytes":sum(v["bytes"] for v in selected.values())}
        if kind == "data":
            release["hashPartition"] = "sha256-uuid-first-two-hex"
            release["rowFields"] = sorted(FIELDS | {"nsfwEvidence"})
        else:
            release["facetPartition"] = "fnv1a32-and-63"
            release["pools"] = ["relevant","recent","lesser-known"]
            release["poolLimit"] = 150
        (dest / "manifest.json").write_bytes(encode(release))
    print(f"Validated {rows:,} eligible rows; {len(files)} assets; {m['compressedBytes']:,} compressed bytes.")
    return shared

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("input", type=Path); p.add_argument("output", type=Path); p.add_argument("run_id")
    args = p.parse_args()
    try:
        prepare(args.input,args.output,args.run_id)
    except (ValueError, OSError, TypeError, KeyError) as e:
        # Deliberately do not log untrusted record contents or paths.
        sys.exit("Mirror release validation failed; no assets may be published.")
