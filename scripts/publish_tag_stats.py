#!/usr/bin/env python3
"""Publish archived tag-field usage, comparisons and forward-only trends.

Tags are observed last-known tags arrays in public creator-index shards.
Not an official taxonomy, sitewide live totals or past tag assignments.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime, timezone
from itertools import combinations
from typing import Any, Iterable

import archive as legacy
from publish_name_trends import _read_shards, full_catalog_allowed
from archive_takedowns import suppressed
from site_indexes import _fnv1a32
from storage_r2 import R2ArchiveStore
from public_performance import PortfolioResearch, ranking_samples

SCHEMA_VERSION = 1
CREATOR_SHARDS = 256
TAG_SHARDS = 16
HISTORY_KEEP = 90


def norm_tag(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    return " ".join(unicodedata.normalize("NFKC", value).split()).strip().lower()


def bucket_for(tag: str) -> str:
    return f"{_fnv1a32(tag) & (TAG_SHARDS - 1):02x}"


def count_rows(counts: Counter[str], labels: dict[str, str], limit: int, *, least: bool = False) -> list[dict[str, Any]]:
    order = sorted(counts.items(), key=lambda row: (row[1] if least else -row[1], row[0]))
    return [{"tag": labels.get(tag, tag), "key": tag, "count": count} for tag, count in order[:limit]]


def aggregate(shards: Iterable[dict[str, Any]], generated_at: str, rankings=(), *, recommendations=None, candidate_catalog=None, mirror=None, expanded=None) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    performance = PortfolioResearch(generated_at,rankings)
    counts: Counter[str] = Counter()
    labels: dict[str, str] = {}
    pairs: Counter[tuple[str, str]] = Counter()
    by_creator: dict[str, Counter[str]] = defaultdict(Counter)
    creator_labels: dict[str, str] = {}
    counted_ids: set[str] = set()
    classification = Counter()
    transition_counts = Counter()
    transition_rows = 0
    indexed = tagged = assignments = 0
    creators: set[str] = set()

    for shard in shards:
        for creator_key, row in shard.items():
            if not isinstance(row, dict):
                continue
            username = str(creator_key or "").strip().lower()
            display = str(row.get("display") or creator_key or "").strip()
            if username:
                creators.add(username)
                creator_labels.setdefault(username, display)
            bots = row.get("bots") or {}
            if not isinstance(bots, dict):
                continue
            for bot_id, meta in bots.items():
                # A bot moving creators may briefly appear twice; count ID once.
                bot_key = str(bot_id or "").strip().lower()
                if not bot_key or bot_key in counted_ids or not isinstance(meta, dict) or suppressed(bot_key):
                    continue
                counted_ids.add(bot_key)
                indexed += 1
                effective = meta.get("isNsfw") if meta.get("classificationVersion")==1 else None
                avatar = meta.get("avatarIsNsfw") if meta.get("classificationVersion")==1 else None
                public = meta.get("publicNsfwTag") if meta.get("classificationVersion")==1 else None
                if public is None and isinstance(meta.get("tags"),list) and meta["tags"]:
                    public=any(norm_tag(t)=="nsfw" for t in meta["tags"])
                def state(v):return "true" if v is True else "false" if v is False else "unknown"
                classification["effective:"+state(effective)]+=1
                classification["avatar:"+state(avatar)]+=1
                classification["tag:"+state(public)]+=1
                classification["combination:"+state(effective)+":"+state(public)]+=1
                trans=meta.get("classificationTransitions")
                if isinstance(trans,dict):
                    transition_rows+=1
                    for key,value in trans.items():
                        if key in {f"{k}:{d}" for k in ("is_nsfw","avatar_is_nsfw","tags") for d in ("toTrue","toFalse")} and type(value) is int and value>=0:transition_counts[key]+=value
                if expanded is not None:
                    expanded.add(bot_key, meta)
                if mirror is not None:
                    mirror.add(bot_key, meta)
                if candidate_catalog is not None:
                    candidate_catalog.add(bot_key, meta)
                raw_tags = meta.get("tags")
                if not isinstance(raw_tags, list):
                    performance.add(bot_key, meta, [])
                    if recommendations is not None:
                        recommendations.add(bot_key, username, meta, set())
                    continue
                tags: set[str] = set()
                for value in raw_tags:
                    key = norm_tag(value)
                    if key:
                        tags.add(key)
                        labels.setdefault(key, " ".join(unicodedata.normalize("NFKC", value).split()).strip())
                performance.add(bot_key, meta, tags)
                if recommendations is not None:
                    recommendations.add(bot_key, username, meta, tags)
                if not tags:
                    continue
                tagged += 1
                assignments += len(tags)
                for key in tags:
                    counts[key] += 1
                    if username:
                        by_creator[key][username] += 1
                for a, b in combinations(sorted(tags), 2):
                    pairs[a, b] += 1

    all_pairs: dict[str, dict[str, int]] = defaultdict(dict)
    for (a, b), count in pairs.items():
        all_pairs[a][b] = count
        all_pairs[b][a] = count

    lookup: dict[str, dict[str, Any]] = {f"{i:02x}": {} for i in range(TAG_SHARDS)}
    for key in sorted(counts):
        creator_count = by_creator.get(key, Counter())
        lookup[bucket_for(key)][key] = {
            "tag": labels[key],
            "count": counts[key],
            "creatorCount": len(creator_count),
            "topCreators": [
                {"name": creator_labels.get(creator, creator), "count": amount}
                for creator, amount in sorted(creator_count.items(), key=lambda x: (-x[1], x[0]))[:15]
            ],
            "withTags": all_pairs.get(key, {}),
        }

    for compound, value in performance.tags.items():
        tag, _, group = compound.rpartition("|")
        # Compound key is tag|source|age; split from the right so tag text is opaque.
        tag, _, source = tag.rpartition("|")
        entry = lookup[bucket_for(tag)].get(tag)
        if entry is not None:
            entry.setdefault("performance", {})[source+"|"+group] = value
    best_pairs = sorted(pairs.items(), key=lambda row: (-row[1], row[0]))[:75]
    overview = {
        "schemaVersion": SCHEMA_VERSION,
        "generatedAt": generated_at,
        "coverage": {
            "indexedBots": indexed,
            "taggedBots": tagged,
            "tagAssignments": assignments,
            "indexedCreators": len(creators),
            "creatorShards": CREATOR_SHARDS,
            "tagShards": TAG_SHARDS,
            "source": "Last-known tag fields on creator-indexed Archive bots",
        },
        "performance": {**performance.report(), "rankingTagSamples": performance.ranking_report({key for key,_ in counts.most_common(80)})},
        "nsfwClassification": {"denominator":indexed,"generatedAt":generated_at,"counts":dict(classification),"historicalTransitions":{"rowsWithRetainedHistory":transition_rows,"counts":dict(transition_counts),"coverage":"partial retained field history; not creator edits"},"effectiveKnown":classification["effective:true"]+classification["effective:false"],"source":"creator-index; legacy combined flags excluded; historical observations"},
        "distinctTags": len(counts),
        "oneUseTags": sum(n == 1 for n in counts.values()),
        "allTagLabels": [labels[key] for key in sorted(counts)],
        "topTags": count_rows(counts, labels, 80),
        "rareTags": count_rows(counts, labels, 80, least=True),
        "topPairs": [{"a": labels[a], "b": labels[b], "count": count} for (a, b), count in best_pairs],
    }
    return overview, lookup


def updated_history(existing: Any, overview: dict[str, Any], all_counts: dict[str, int]) -> dict[str, Any]:
    """Actual daily publications, no fabricated historical changes."""
    if existing is None:
        existing = {}
    if not isinstance(existing, dict) or (existing and int(existing.get("schemaVersion") or 0) != SCHEMA_VERSION):
        raise RuntimeError("Existing tag stats history has an incompatible schema")
    rows = existing.get("snapshots") or []
    if not isinstance(rows, list):
        raise RuntimeError("Malformed tag-statistics history")
    date = overview["generatedAt"][:10]
    entry = {"date": date, "indexedBots": overview["coverage"]["indexedBots"], "counts": all_counts}
    if "nsfwClassification" in overview:entry["nsfwClassification"]=overview["nsfwClassification"]
    # Keep only top 80 tags per snapshot; no old performance is fabricated.
    if overview.get("performance"):
        entry["performance"] = overview["performance"]["coverage"]
    replacement = [r for r in rows if isinstance(r, dict) and r.get("date") != date]
    replacement.append(entry)
    replacement.sort(key=lambda r: str(r.get("date") or ""))
    return {"schemaVersion": SCHEMA_VERSION, "snapshots": replacement[-HISTORY_KEEP:]}


def publish(store: R2ArchiveStore, overview: dict[str, Any], lookup: dict[str, dict[str, Any]]) -> None:
    history_key = store.key("indexes", "tag-stats-history.json")
    old_history = store.get_json(history_key, None)
    all_counts = {key: entry["count"] for group in lookup.values() for key, entry in group.items()}
    history = updated_history(old_history, overview, all_counts)
    if overview.get("performance"):
        top = {row["key"] for row in overview.get("topTags", [])}
        current = next(row for row in history["snapshots"] if row["date"] == overview["generatedAt"][:10])
        current["tagPerformance"] = {tag: {group: {"count": m["count"], "sum": m["sum"]} for group,m in lookup[bucket_for(tag)][tag]["performance"].items()} for tag in sorted(top) if lookup[bucket_for(tag)][tag].get("performance")}
    for shard, entries in sorted(lookup.items()):
        store.put_json(
            store.key("indexes", "tag-stats", shard + ".json"),
            {"schemaVersion": SCHEMA_VERSION, "tags": entries},
            public=True,
        )
    store.put_json(history_key, history, public=True)
    store.put_json(store.key("indexes", "tag-stats.json"), overview, public=True)
    store.flush_usage(force=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument('--collection-candidates', type=Path)
    ap.add_argument('--collection-status', type=Path)
    ap.add_argument('--qol-mirror-dir', type=Path, help='Stage a copy during the existing pass; no additional R2 IO')
    ap.add_argument('--qol-dashboard', type=Path, help='Write aggregate Pages snapshot after successful expanded publication')
    args = ap.parse_args()
    config = legacy.load_config()
    if not R2ArchiveStore.credentials_present():
        raise RuntimeError("R2 credentials missing")
    store = R2ArchiveStore(config)
    if not store.is_migrated():
        raise RuntimeError("R2 migration is not complete")
    timestamp = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    # Bounded sample of already-stored ranking snapshots; a failure is not zero performance.
    try:
        rankings = ranking_samples(store, timestamp)
        ranking_status = "sampled" if rankings else "no-eligible-samples"
    except Exception as exc:
        print("Ranking sample unavailable:", type(exc).__name__, flush=True)
        rankings = []
        ranking_status = "temporarily-unavailable"
    recommendations = None
    candidate_catalog = None
    expanded = None
    if not args.dry_run and args.collection_candidates and args.collection_status:
        from collection_recommendations import Verification
        try:
            status = json.loads(args.collection_status.read_text(encoding="utf-8"))
            candidates = json.loads(args.collection_candidates.read_text(encoding="utf-8"))
            age = (datetime.fromisoformat(timestamp.replace("Z","+00:00")) -
                   datetime.fromisoformat(candidates["generatedAt"].replace("Z","+00:00"))).total_seconds()
            if full_catalog_allowed(status) and 0 <= age <= 7200:
                recommendations = Verification(candidates)
                from recommendation_candidates import CandidateCatalog
                candidate_catalog = CandidateCatalog(recommendations.candidates)
                from expanded_candidates import ExpandedCatalog
                expanded = ExpandedCatalog(recommendations.candidates,timestamp)
        except (OSError, ValueError, KeyError, TypeError):
            print("Collection recommendations skipped: missing or invalid candidates/guard.", flush=True)
    mirror = None
    if args.qol_mirror_dir and not args.dry_run:
        from qol_mirror import MirrorStage
        try:
            mirror = MirrorStage(args.qol_mirror_dir, timestamp)
        except (OSError, ValueError):
            print("QoL mirror staging unavailable; continuing existing publication.", flush=True)
    backfill = None
    if expanded is not None and full_catalog_allowed(status):
        from qol_projection_backfill import ProjectionBackfill, batch_limit
        limit=batch_limit(status)
        if limit:
            try:
                backfill = ProjectionBackfill(store,timestamp,limit=limit)
                print(f"QoL projection backfill planned batch: {limit:,} records.",flush=True)
            except Exception:
                print("QoL projection backfill unavailable; continuing statistics.",flush=True)
    overview, lookup = aggregate(_read_shards(store, "creators", CREATOR_SHARDS, transform=backfill.transform if backfill else None), timestamp, rankings, recommendations=recommendations, candidate_catalog=candidate_catalog, mirror=mirror, expanded=expanded)
    if backfill is not None:
        try:
            backfill.finish()
        except Exception:
            print("QoL projection checkpoint unavailable; next run may repeat this batch.",flush=True)
    overview["performance"]["rankingSampleStatus"] = ranking_status
    print(
        f"Tag stats: {overview['coverage']['indexedBots']:,} bots indexed, "
        f"{overview['coverage']['taggedBots']:,} tagged, "
        f"{overview['distinctTags']:,} distinct tags.",
        flush=True,
    )
    if not args.dry_run:
        publish(store, overview, lookup)
        print("Published tag statistics and updated daily snapshot history.", flush=True)
        if recommendations is not None and full_catalog_allowed(status):
            from collection_recommendations import KEY
            if recommendations.indexed and recommendations.discovery["sampledBots"] and recommendations.candidates:
                catalog = recommendations.result(timestamp)
                store.put_json(store.key(KEY), catalog, public=True)
                store.flush_usage(force=True)
                if candidate_catalog is not None and full_catalog_allowed(status):
                    from recommendation_candidates import publish as publish_candidates
                    try:
                        if publish_candidates(store, candidate_catalog, timestamp):
                            print("QoL public candidates:", candidate_catalog.eligible, "eligible rows.", flush=True)
                    except ValueError as exc:
                        print("QoL candidate publication skipped:", str(exc), flush=True)
                print("Collection recommendations:", len(catalog["recommendations"]), "text themes;",
                      len(catalog["officialTags"]), "official tags;", len(catalog["tagPairs"]), "tag pairs;",
                      catalog["coverage"]["indexedBots"], "verified indexed rows.", flush=True)
            else:
                print("Collection recommendations skipped: empty source evidence.", flush=True)
    if (expanded is not None and full_catalog_allowed(status) and
            int(status["usage"]["storageBytes"]) < int(status["limits"]["storagePauseBytes"]) - 192*1024*1024):
        from expanded_candidates import publish as publish_expanded
        try:
            if publish_expanded(store,expanded,args.qol_dashboard):
                print("Expanded QoL candidates:",expanded.eligible,"eligible rows; date evidence:",dict(expanded.evidence_counts),flush=True)
        except ValueError:
            print("Expanded candidate index exceeds size bound; previous snapshot retained.",flush=True)
    if mirror is not None:
        mirror.finish()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

