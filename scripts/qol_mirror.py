"""Copy-only, source-attributed QoL metadata staging. No network or R2 access."""
from collections import Counter
from datetime import datetime, timedelta
import gzip
import hashlib
import json
from pathlib import Path
import shutil
import tempfile

from archive_takedowns import suppressed
from collection_recommendations import OFFICIAL
from public_metadata_enrichment import SOURCES, iso
from recommendation_candidates import CandidateCatalog, THEMES, UUID

CONTRACT = "archive-qol-mirror-v1"
MAX_AGE_DAYS = 30
MAX_SHARD_BYTES = 4 * 1024 * 1024
MAX_RAW_SHARD_BYTES = 16 * 1024 * 1024

def encode(value):
    return json.dumps(value, ensure_ascii=True, separators=(",", ":"), sort_keys=True).encode()

def shard_for(bot_id):
    return hashlib.sha256(bot_id.encode("ascii")).hexdigest()[:2]

def safe_labels(values, allowed):
    if not isinstance(values, list):
        return []
    return sorted({v for v in values if isinstance(v, str) and v in allowed})

def project(bot_id, meta, at):
    """Never export merged lastKnown, raw text, imports, hidden data or user data."""
    if not UUID.fullmatch(bot_id) or suppressed(bot_id) or meta.get("status") != "public":
        return None
    p = meta.get("recommendationPublic")
    if not isinstance(p, dict) or p.get("schemaVersion") != 1 or not isinstance(p.get("source"), str) or p["source"] not in SOURCES:
        return None
    observed = iso(p.get("observedAt"))
    if not observed:
        return None
    age = datetime.fromisoformat(at) - datetime.fromisoformat(observed)
    if not timedelta(0) <= age <= timedelta(days=MAX_AGE_DAYS):
        return None
    row = {"id": bot_id, "source": p["source"], "observedAt": observed,
           "createdAt": iso(p.get("createdAt")), "publishedAt": iso(p.get("publishedAt")),
           "nativeUpdatedAt": iso(p.get("nativeUpdatedAt")),
           "tags": safe_labels(p.get("tags"), OFFICIAL),
           "themes": safe_labels(p.get("themes"), THEMES),
           "messages": None}
    evidence = p.get("nsfwEvidence")
    safe_evidence = {}
    if isinstance(evidence, dict):
        for key in ("is_nsfw", "avatar_is_nsfw", "publicNsfwTag"):
            e = evidence.get(key)
            if not isinstance(e, dict) or type(e.get("value")) is not bool or not isinstance(e.get("source"), str) or e["source"] not in SOURCES:
                continue
            stamp = iso(e.get("observedAt"))
            if stamp and stamp <= at:
                safe_evidence[key] = {"value": e["value"], "source": e["source"], "observedAt": stamp}
    if safe_evidence:
        row["nsfwEvidence"] = safe_evidence
    messages = p.get("messages")
    if type(messages) is int and 0 <= messages <= 2**53-1:
        row["messages"] = messages
    return row

class MirrorStage:
    """Stage in a temporary sibling, publish manifest last via atomic directory rename."""
    def __init__(self, output, at):
        self.output = Path(output)
        self.at = iso(at)
        if not self.at or self.output.exists():
            raise ValueError("Mirror output must be new and timestamp valid")
        self.output.parent.mkdir(parents=True, exist_ok=True)
        self.tmp = Path(tempfile.mkdtemp(prefix="qol-mirror-", dir=self.output.parent))
        self.handles = {}
        self.counts = Counter()
        self.indexed = 0
        self.catalog = CandidateCatalog([])
        self.failed = False

    def abort(self):
        for f in self.handles.values():
            f.close()
        self.handles.clear()
        shutil.rmtree(self.tmp, ignore_errors=True)
        self.failed = True

    def add(self, bot_id, meta):
        # Caller already deduplicates exact IDs during the existing creator pass.
        if self.failed:
            return
        self.indexed += 1
        try:
            row = project(bot_id, meta, self.at)
            if row is None:
                return
            b = shard_for(bot_id)
            if b not in self.handles:
                self.handles[b] = (self.tmp / (b + ".jsonl")).open("wb")
            self.handles[b].write(encode(row) + b"\n")
            self.counts[b] += 1
            self.catalog.add(bot_id, {"status": "public", "recommendationPublic": {
                "schemaVersion": 1, "observedAt": row["observedAt"], "tags": row["tags"],
                "themes": row["themes"], "messages": row["messages"],
                "createdAt": row["createdAt"], "publishedAt": row["publishedAt"]}})
        except (OSError, ValueError, TypeError):
            self.abort()
            print("QoL mirror staging failed; existing Archive publication unaffected.", flush=True)

    def finish(self):
        if self.failed:
            return
        try:
            for f in self.handles.values():
                f.close()
            self.handles.clear()
            if not self.counts:
                self.abort()
                print("QoL mirror unavailable: no eligible source-attributed rows.", flush=True)
                return
            data = self.tmp / "data"
            intelligence = self.tmp / "intelligence"
            data.mkdir()
            intelligence.mkdir()
            files = {}
            def pack(directory, name, raw, count=None):
                if len(raw) > MAX_RAW_SHARD_BYTES:
                    raise ValueError("Uncompressed mirror shard exceeds limit")
                payload = gzip.compress(raw, compresslevel=6, mtime=0)
                if len(payload) > MAX_SHARD_BYTES:
                    raise ValueError("Compressed mirror shard exceeds limit")
                (directory / name).write_bytes(payload)
                item = {"sha256": hashlib.sha256(payload).hexdigest(), "bytes": len(payload), "rawBytes": len(raw)}
                if count is not None:
                    item["rows"] = count
                files[str((directory / name).relative_to(self.tmp))] = item
            for b, count in sorted(self.counts.items()):
                path = self.tmp / (b + ".jsonl")
                if path.stat().st_size > MAX_RAW_SHARD_BYTES:
                    raise ValueError("Mirror shard exceeds limit")
                # Canonical order independent of creator traversal.
                lines = sorted(path.read_bytes().splitlines(), key=lambda l: json.loads(l)["id"])
                if len(lines) != count or len({json.loads(l)["id"] for l in lines}) != count:
                    raise ValueError("Duplicate or missing rows")
                pack(data, b + ".jsonl.gz", b"\n".join(lines) + b"\n", count)
                path.unlink()
            manifest, shards = self.catalog.build(self.at)
            manifest["contract"] = "archive-qol-mirror-candidates-v1"
            manifest["kinds"] = ["all", "tag", "theme"]
            # Only all/tag/theme facets, no unreviewed keyword or creator text.
            for b, payload in sorted(shards.items()):
                payload["contract"] = manifest["contract"]
                pack(intelligence, b + ".json.gz", encode(payload))
            pack(intelligence, "candidates.json.gz", encode(manifest))
            coverage = {"indexedRows": self.indexed, "eligibleRows": sum(self.counts.values()),
                        "completeCatalog": False, "maximumObservationAgeDays": MAX_AGE_DAYS}
            report = {"contract": CONTRACT, "schemaVersion": 1, "generatedAt": self.at,
                      "coverage": coverage, "hashPartition": "sha256-uuid-first-two-hex",
                      "statusSemantics": "last observed public, not native live verification",
                      "timestampSemantics": "native creation/publication/general update; update may reflect activity; not edit time",
                      "rowFields": ["id", "source", "observedAt", "createdAt", "publishedAt", "nativeUpdatedAt", "tags", "themes", "messages", "nsfwEvidence"],
                      "files": files, "additionalR2Reads": 0, "additionalR2Writes": 0,
                      "compressedBytes": sum(x["bytes"] for x in files.values()),
                      "rawBytes": sum(x["rawBytes"] for x in files.values())}
            (self.tmp / "manifest.json").write_bytes(encode(report))
            self.tmp.rename(self.output)
            print("QoL mirror audit:", coverage, "compressed bytes:", report["compressedBytes"], flush=True)
            return report
        except (OSError, ValueError, TypeError):
            self.abort()
            print("QoL mirror validation failed; no mirror published.", flush=True)
