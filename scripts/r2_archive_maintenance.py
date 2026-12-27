#!/usr/bin/env python3
"""Post-backfill archive maintenance mode.

Automatic runs:
- scan newest Typesense pages first and stop after a small known-overlap window;
- skip the deep Typesense sweep (available through manual discovery);
- rotate through stored bot IDs with the public character API so richer fields
  (greeting/personality/scenario/etc.) are refreshed when they change;
- requires repeated 404 evidence before marking a bot deleted.

The rolling character-API sweep is checkpointed in R2 state, so scheduled runs
resume where the previous run stopped instead of starting over.
"""
from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime, timezone
from typing import Any

import archive as legacy
import r2_archive_batched as batched
import r2_archive_optimized as optimized
from coverage_sweep import select_missing, small_audit_candidates


_original_configure_cloud = optimized.optimized_configure_cloud


def _positive_int(value: Any, default: int, *, minimum: int = 1, maximum: int | None = None) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        parsed = default
    parsed = max(minimum, parsed)
    if maximum is not None:
        parsed = min(maximum, parsed)
    return parsed


def _unique_docs(docs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """De-duplicate shifting Typesense pages while preserving first-seen order."""
    seen: set[str] = set()
    out: list[dict[str, Any]] = []
    for doc in docs:
        bot_id = legacy.normalize_id(doc)
        if bot_id:
            if bot_id in seen:
                continue
            seen.add(bot_id)
        out.append(doc)
    return out


class _ReplayTypesenseClient:
    """Feed already-fetched latest docs through the optimized listing ingester."""

    def __init__(self, docs: list[dict[str, Any]], found: int | None):
        self.docs = docs
        self.found = found

    def multi_search(self, searches: list[dict[str, Any]]) -> legacy.HTTPResult:
        request = searches[0] if searches else {}
        page = _positive_int(request.get("page"), 1)
        per_page = _positive_int(request.get("per_page"), 250, maximum=250)
        start = (page - 1) * per_page
        rows = self.docs[start : start + per_page]
        found = self.found if self.found is not None else len(self.docs)
        result = {
            "found": found,
            "hits": [{"document": row} for row in rows],
        }
        return legacy.HTTPResult(
            True,
            200,
            data={"results": [result]},
            url="memory://latest-overlap",
        )


def _scan_latest_until_overlap(
    client,
    config: dict[str, Any],
    *,
    name: str,
    sort_by: str,
    at: str,
    state: dict[str, Any],
    store,
    ingest_listing,
) -> dict[str, Any]:
    crawler = config.get("crawler") or {}
    page_size = _positive_int(
        crawler.get("latest_page_size") or crawler.get("listing_page_size"),
        250,
        maximum=250,
    )
    overlap_target = _positive_int(crawler.get("latest_overlap_pages"), 3, maximum=20)
    max_pages = _positive_int(crawler.get("latest_max_pages"), 20, maximum=200)

    known_at_start = set(store.known_ids)
    deleted_at_start = set(store.deleted_index)
    docs: list[dict[str, Any]] = []
    found: int | None = None
    overlap_streak = 0
    pages_completed = 0
    stop_reason = "max-pages"

    print(
        f"{name}: newest-first scan; stop after {overlap_target} consecutive "
        f"all-known pages (max {max_pages} pages × {page_size}).",
        flush=True,
    )

    for page in range(1, max_pages + 1):
        request = legacy.typesense_search(
            config,
            page=page,
            per_page=page_size,
            sort_by=sort_by,
        )
        response = client.multi_search([request])
        if not response.ok:
            return {
                "ok": False,
                "error": response.error,
                "status": response.status,
                "count": len(docs),
                "ids": [],
                "pagesCompleted": pages_completed,
                "overlapPages": overlap_streak,
                "stopReason": "request-error",
            }

        result = (response.data.get("results") or [{}])[0]
        hits, found_now = legacy.extract_hits(result)
        if found is None:
            found = found_now
        if not hits:
            stop_reason = "end-of-results"
            break

        pages_completed += 1
        docs.extend(hits)

        page_ids = [
            bot_id
            for bot_id in (legacy.normalize_id(doc) for doc in hits)
            if bot_id
        ]
        interesting = sum(
            1
            for bot_id in page_ids
            if bot_id not in known_at_start or bot_id in deleted_at_start
        )
        if interesting == 0:
            overlap_streak += 1
        else:
            overlap_streak = 0

        print(
            f"  {name} page {page}: {len(hits):,} hits; "
            f"{interesting:,} new/restored candidates; "
            f"known-overlap streak {overlap_streak}/{overlap_target}",
            flush=True,
        )

        if overlap_streak >= overlap_target:
            stop_reason = "known-overlap"
            break
        if len(hits) < page_size:
            stop_reason = "end-of-results"
            break

    docs = _unique_docs(docs)
    if not docs:
        return {
            "ok": True,
            "found": found,
            "count": 0,
            "new": 0,
            "changed": 0,
            "ids": [],
            "metrics": {},
            "pagesCompleted": pages_completed,
            "overlapPages": overlap_streak,
            "stopReason": stop_reason,
        }

    # Reuse the existing optimized fingerprint/R2 ingestion path instead of
    # duplicating it. The replay client serves the docs collected above from
    # memory, so this stage does not hit Typesense a second time.
    replay_config = deepcopy(config)
    replay_crawler = replay_config.setdefault("crawler", {})
    replay_crawler["listing_page_size"] = page_size
    replay_crawler["listing_max_hits"] = len(docs)
    info = ingest_listing(
        _ReplayTypesenseClient(docs, found),
        replay_config,
        name,
        sort_by,
        at,
        state,
    )
    info["pagesCompleted"] = pages_completed
    info["overlapPages"] = overlap_streak
    info["overlapTarget"] = overlap_target
    info["stopReason"] = stop_reason
    return info


def _seed_missing_404(
    run_state: dict[str, Any],
    bot_id: str,
    at: str,
) -> None:
    """Record the first explicit 404 without allowing same-run confirmation."""
    checks = run_state.setdefault("missingChecks", {})
    info = checks.setdefault(
        bot_id,
        {
            "count": 0,
            "lastAt": None,
            "lastStatus": None,
            "reason": "character-api-maintenance-404",
            "queuedAt": at,
        },
    )
    if int(info.get("count") or 0) <= 0:
        info["count"] = 1
        info["lastAt"] = at
        info["lastStatus"] = 404
        info.setdefault("reason", "character-api-maintenance-404")
        info.setdefault("queuedAt", at)


def _maintenance_character_refresh(
    client,
    run_config: dict[str, Any],
    at: str,
    run_state: dict[str, Any],
    *,
    store,
) -> dict[str, Any]:
    """Refresh richer character data across the stored corpus with a resumable cursor."""
    crawler = run_config.get("crawler") or {}
    if crawler.get("maintenance_verification_enabled") is False:
        sweep = run_state.setdefault("verificationSweep", {})
        order = store.discovery_order
        total = len(order)
        cursor = max(0, int(sweep.get("cursor", run_state.get("enrichmentCursor") or 0)))
        if total:
            cursor %= total
        else:
            cursor = 0
        print(
            "maintenance verification: skipped for discovery-focused manual run; "
            "scheduled runs will continue the rolling Character API sweep.",
            flush=True,
        )
        sweep.update(
            {
                "lastRunAt": at,
                "lastRunProcessed": 0,
                "lastRunEnriched": 0,
                "lastRunContentChanged": 0,
                "lastRunMetricUpdates": 0,
                "lastRunMissing": 0,
                "lastRunRestricted": 0,
                "lastRunRestored": 0,
                "lastRunTransient": 0,
                "lastRunPriority": 0,
                "lastRunSequential": 0,
                "lastRunCovered": 0,
                "lastRunWorkers": 0,
                "lastRunDurationSeconds": 0,
                "lastRunTimeLimited": False,
                "lastRunSkipped": True,
            }
        )
        return {
            "processed": 0,
            "enriched": 0,
            "changed": 0,
            "contentChanged": 0,
            "metricUpdates": 0,
            "missing": 0,
            "restricted": 0,
            "restored": 0,
            "transient": 0,
            "priorityProcessed": 0,
            "sequentialProcessed": 0,
            "sequentialCovered": 0,
            "verificationWorkers": 0,
            "verificationCursor": cursor,
            "verificationTotal": total,
            "verificationPass": int(sweep.get("completedPasses") or 0) + 1,
            "verificationCompletedPasses": int(sweep.get("completedPasses") or 0),
            "timeLimited": False,
            "durationSeconds": 0,
            "skipped": True,
            "skipReason": "manual-discovery-only",
        }

    budget = _positive_int(
        crawler.get("maintenance_verification_budget")
        or crawler.get("enrichment_budget"),
        5000,
        maximum=50000,
    )
    priority_budget = _positive_int(
        crawler.get("maintenance_priority_budget"),
        min(1000, budget),
        maximum=budget,
    )
    time_limit = _positive_int(
        crawler.get("maintenance_verification_time_limit_seconds"),
        1800,
        minimum=60,
        maximum=5400,
    )
    workers = _positive_int(
        crawler.get("maintenance_verification_workers"),
        8,
        maximum=16,
    )

    full_catalog=bool(crawler.get("quota_full_catalog_verification"))
    if full_catalog:
        priority_budget=0
    order = store.discovery_order
    total = len(order)
    priority = list(dict.fromkeys(run_state.setdefault("priorityEnrichment", [])))
    original_priority = set(priority)
    coverage, positions = [], []
    coverage_ids = set()
    recovery_only = bool(crawler.get("coverage_sweep_only") and crawler.get("quota_maintenance_active"))
    indexed_coverage, indexed_positions = [], []
    coverage_state = None
    if crawler.get("coverage_sweep_only"):
        from audit_discovery_ids import inventory_bot_file_ids
        stored, inventory = inventory_bot_file_ids(store, max_pages=2000)
        coverage_state = run_state.setdefault("coverageSweep", {})
        excluded = set(store.deleted_index) | set(run_state.get("missingChecks") or {})
        # Separate cursors preserve fairness and interruption recovery.
        from publish_name_trends import _read_shards
        from audit_discovery_ids import INDEX_SHARDS
        search_only = set()
        for shard in _read_shards(store, "text-search", INDEX_SHARDS):
            search_only.update(bot_id for bot_id in shard if bot_id not in stored)
        target = min(budget, priority_budget)
        indexed_coverage, indexed_positions = select_missing(
            order, stored, excluded, int(coverage_state.get("indexedCursor") or 0),
            (target + 1) // 2, eligible=search_only)
        coverage, positions = select_missing(order, stored, excluded | set(indexed_coverage),
            int(coverage_state.get("cursor") or 0), target - len(indexed_coverage))
        coverage = indexed_coverage + coverage
        # Missing-file work can also be present in the old refresh queue.
        # Avoid duplicate requests and keep that queue separate from the cursor.
        coverage_ids = set(coverage)
        priority = [bot_id for bot_id in priority if bot_id not in coverage_ids]
        print(f"Coverage sweep: {len(coverage):,} known IDs without saved files prioritized; {inventory['r2ListPages']:,} R2 listing pages.", flush=True)
    # Small remaining gaps reuse the last complete inventory's bounded examples.
    # At most ten HEAD checks and ten ordinary verification slots; no R2 LIST.
    targeted = []
    targeted_state = None
    if crawler.get("scheduled_latest_only") and not full_catalog and not crawler.get("coverage_sweep_only") and not crawler.get("verify_missing_only"):
        try:
            audit = store.get_json(store.key("indexes","discovery-id-audit.json"),None)
            if isinstance(audit,dict) and isinstance(audit.get("generatedAt"),str):
                saved = run_state.get("smallGapRepair") or {}
                attempted = set(saved.get("attempted") or []) if saved.get("auditAt")==audit["generatedAt"] else set()
                choices = small_audit_candidates(audit,store.known_ids,
                    set(store.deleted_index)|set(run_state.get("missingChecks") or {}),attempted,
                    datetime.now(timezone.utc),min(priority_budget,budget,10))
                if choices:
                    targeted_state={"auditAt":audit["generatedAt"],"attempted":sorted(attempted)}
                    run_state["smallGapRepair"]=targeted_state
                    for bid in choices:
                        if store.exists(store.bot_key(bid)):
                            attempted.add(bid)
                        else:
                            targeted.append(bid)
                    targeted_state["attempted"]=sorted(attempted)
        except Exception as exc:
            print("Small-gap audit evidence unavailable:",type(exc).__name__,flush=True)
            targeted=[]
    targeted_ids=set(targeted)
    priority=[bid for bid in priority if bid not in targeted_ids]
    regular_room = max(0, min(priority_budget, budget)-len(coverage)-len(targeted))
    priority_selected = coverage + targeted + ([] if recovery_only else priority[:regular_room])
    remaining_priority = priority if recovery_only else priority[regular_room:]
    selected_ids = set(priority_selected)

    sweep = run_state.setdefault("verificationSweep", {})
    cursor = max(0, int(sweep.get("cursor", run_state.get("enrichmentCursor") or 0)))
    if total:
        cursor %= total
    else:
        cursor = 0

    completed_passes = max(0, int(sweep.get("completedPasses") or 0))
    pass_number = completed_passes + 1
    started_at = sweep.get("startedAt") or at
    checked_this_pass = max(0, int(sweep.get("checkedThisPass") or 0))

    processed = 0
    enriched = 0
    changed = 0
    metric_updates = 0
    missing = 0
    restricted = 0
    restored = 0
    transient = 0
    priority_processed = 0
    sequential_processed = 0
    sequential_covered = 0
    time_limited = False
    retry: list[str] = []
    started = time.monotonic()
    next_progress = 250

    print(
        "maintenance verification: "
        f"up to {budget:,} character API checks; "
        f"{workers} concurrent workers; "
        f"priority cap {min(priority_budget, budget):,}; "
        f"time limit {time_limit // 60}m; "
        f"cursor {cursor:,}/{total:,}; pass {pass_number:,}.",
        flush=True,
    )

    def out_of_time() -> bool:
        return (time.monotonic() - started) >= time_limit

    # requests.Session is not guaranteed to be thread-safe. The real crawler
    # therefore gives each concurrent slot its own Client/session while keeping
    # the same guest user id. Test/fake clients are shared deliberately.
    worker_clients = [client]
    if workers > 1 and isinstance(client, legacy.Client):
        for _ in range(workers - 1):
            clone = legacy.Client(run_config)
            clone.guest_user_id = getattr(client, "guest_user_id", clone.guest_user_id)
            worker_clients.append(clone)

    def fetch_batch(executor: ThreadPoolExecutor, bot_ids: list[str]) -> list[tuple[str, legacy.HTTPResult]]:
        futures = []
        for index, bot_id in enumerate(bot_ids):
            worker = worker_clients[index % len(worker_clients)]
            futures.append((bot_id, executor.submit(worker.character, bot_id)))

        results: list[tuple[str, legacy.HTTPResult]] = []
        for bot_id, future in futures:
            try:
                response = future.result()
            except Exception as exc:
                response = legacy.HTTPResult(False, 0, error=str(exc))
            results.append((bot_id, response))
        return results

    def process_response(bot_id: str, response: legacy.HTTPResult) -> None:
        nonlocal processed, enriched, changed, metric_updates
        nonlocal missing, restricted, restored, transient

        processed += 1
        if bot_id in targeted_ids and targeted_state is not None:
            targeted_state["attempted"]=sorted(set(targeted_state["attempted"])|{bot_id})

        if response.ok:
            payload = legacy.unwrap_character_payload(response.data)
            if not payload:
                transient += 1
                retry.append(bot_id)
                return

            payload.setdefault("character_id", bot_id)
            # The rolling verification pass exists to detect availability and
            # authored-content changes. Message/rating counters are high-churn
            # traffic metrics, not creator edits, so do not rewrite a bot record
            # just because those counters moved.
            for field in tuple(payload):
                if field in legacy.VOLATILE_FIELDS:
                    payload.pop(field, None)

            record = legacy.load_bot(bot_id)
            old_status = (record or {}).get("status", {}).get("current")
            old_history_len = len((record or {}).get("fieldHistory") or [])
            old_metrics = deepcopy(((record or {}).get("metrics") or {}).get("latest") or {})

            record, did_change = legacy.observe_bot(
                record,
                payload,
                source="character-api",
                at=at,
            )

            new_history_len = len((record or {}).get("fieldHistory") or [])
            new_metrics = deepcopy(((record or {}).get("metrics") or {}).get("latest") or {})
            substantive_change = (
                new_history_len > old_history_len
                or old_status != (record or {}).get("status", {}).get("current")
            )
            metrics_changed = new_metrics != old_metrics

            # Even if an immutable discovery fallback has identical content,
            # materialize a confirmed missing standalone object after explicit
            # public native evidence. Never rewrite just for a stale audit.
            repair_ids = targeted_ids | coverage_ids
            repair = (bot_id in repair_ids and payload.get("visibility")=="public"
                      and (record or {}).get("status",{}).get("current")=="public")
            if (did_change and bot_id not in repair_ids) or repair:
                legacy.save_bot(record)
                # Message/rating counters change constantly and are still worth
                # archiving, but they should not make the maintenance log claim
                # the creator edited the bot.
                if metrics_changed and not substantive_change:
                    metric_updates += 1
                else:
                    changed += 1

            if bot_id in run_state.setdefault("missingChecks", {}):
                run_state["missingChecks"].pop(bot_id, None)
            # Clearing a suspect/missing check is not a restoration. Count only
            # records that were actually confirmed deleted before this 200.
            if old_status == "deleted":
                restored += 1

            enriched += 1
            return

        if response.status in {401, 403, 404}:
            from submission_privacy import scrub_imported_record
            record=legacy.load_bot(bot_id)
            cleaned,remediation=scrub_imported_record(record)
            if remediation:legacy.save_bot(cleaned)

        if response.status == 404:
            missing += 1
            # Already-confirmed deleted bots stay in the rolling sweep so a
            # future 200 can restore them, but repeated 404s do not create a new
            # suspect queue for a bot that is already archived as deleted.
            if bot_id not in store.deleted_index:
                _seed_missing_404(run_state, bot_id, at)
            return

        if response.status in {401, 403}:
            restricted += 1
            return

        transient += 1
        retry.append(bot_id)

    def print_progress() -> None:
        nonlocal next_progress
        if processed < next_progress:
            return
        print(
            f"  maintenance verification {processed:,}/{budget:,}: "
            f"{enriched:,} ok, {changed:,} content changed, "
            f"{metric_updates:,} metric-only, {missing:,} 404; "
            f"cursor {cursor:,}/{total:,}",
            flush=True,
        )
        while next_progress <= processed:
            next_progress += 250

    try:
        with ThreadPoolExecutor(max_workers=workers) as executor:
            # Priority changes/new bots are refreshed first, but they cannot
            # consume the whole run forever; the rolling corpus sweep always
            # keeps most of the budget.
            priority_index = 0
            while (
                priority_index < len(priority_selected)
                and processed < budget
                and not out_of_time()
            ):
                room = min(
                    workers,
                    budget - processed,
                    len(priority_selected) - priority_index,
                )
                batch = priority_selected[priority_index : priority_index + room]
                for bot_id, response in fetch_batch(executor, batch):
                    process_response(bot_id, response)
                    priority_processed += 1
                    print_progress()
                priority_index += len(batch)

            if priority_index < len(priority_selected) and processed < budget:
                time_limited = True

            # Walk the stored ID order. Advancing the cursor over a bot already
            # checked through the priority queue still counts as covering that
            # corpus position.
            traversed = 0
            while (
                total
                and not recovery_only
                and processed < budget
                and traversed < total
                and not out_of_time()
            ):
                batch: list[str] = []
                room = min(workers, budget - processed)

                while len(batch) < room and traversed < total:
                    bot_id = order[cursor]
                    cursor += 1
                    traversed += 1
                    sequential_covered += 1
                    checked_this_pass += 1

                    if cursor >= total:
                        cursor = 0
                        completed_passes += 1
                        pass_number = completed_passes + 1
                        sweep["lastCompletedAt"] = at
                        sweep["lastCompletedBots"] = total
                        started_at = at
                        checked_this_pass = 0

                    if bot_id in selected_ids:
                        continue
                    selected_ids.add(bot_id)
                    batch.append(bot_id)

                if not batch:
                    continue

                for bot_id, response in fetch_batch(executor, batch):
                    process_response(bot_id, response)
                    sequential_processed += 1
                    print_progress()

            if out_of_time() and processed < budget:
                time_limited = True
    finally:
        for worker in worker_clients[1:]:
            try:
                worker.session.close()
            except Exception:
                pass

    elapsed = int(time.monotonic() - started)

    run_state["enrichmentCursor"] = cursor
    if coverage_state is not None:
        attempted_coverage = min(priority_processed, len(coverage))
        attempted_indexed = min(attempted_coverage, len(indexed_coverage))
        attempted_general = attempted_coverage - attempted_indexed
        if attempted_indexed:
            coverage_state["indexedCursor"] = indexed_positions[attempted_indexed-1]
        if attempted_general:
            coverage_state["cursor"] = positions[attempted_general-1]
        coverage_state.update(lastRunAt=at, lastAttempted=attempted_coverage,
                              lastSelected=len(coverage), lastIndexedAttempted=attempted_indexed,
                              lastIndexedSelected=len(indexed_coverage))
        print(f"Coverage sweep: {attempted_coverage:,}/{len(coverage):,} missing-file candidates checked; {max(0, processed-attempted_coverage):,} other checks.", flush=True)
    if targeted_state is not None:
        targeted_state["lastRunAt"]=at
        targeted_state["lastSelected"]=len(targeted)
    run_state["priorityEnrichment"] = []
    unprocessed_priority = [bid for bid in priority_selected[priority_processed:] if bid not in targeted_ids or bid in original_priority]
    if coverage_state is not None:
        # The coverage cursor resumes unattempted missing IDs. Do not flood the
        # ordinary bounded priority queue with up to 50k unattempted IDs.
        unprocessed_priority = [bot_id for bot_id in unprocessed_priority if bot_id in original_priority]
    run_state["priorityEnrichment"] = list(dict.fromkeys([*unprocessed_priority, *remaining_priority, *retry]))[-20000:]

    sweep.update(
        {
            "schemaVersion": 2,
            "cursor": cursor,
            "totalBots": total,
            "completedPasses": completed_passes,
            "pass": completed_passes + 1,
            "startedAt": started_at,
            "checkedThisPass": checked_this_pass,
            "lastRunAt": at,
            "lastRunProcessed": processed,
            "lastRunEnriched": enriched,
            "lastRunChanged": changed,
            "lastRunMetricUpdates": metric_updates,
            "lastRunMissing": missing,
            "lastRunRestricted": restricted,
            "lastRunRestored": restored,
            "lastRunTransient": transient,
            "lastRunPriority": priority_processed,
            "lastRunSequential": sequential_processed,
            "lastRunCovered": sequential_covered,
            "lastRunWorkers": workers,
            "lastRunDurationSeconds": elapsed,
            "lastRunTimeLimited": time_limited,
            "lastRunPurpose": "full-catalog-data-cleanup" if full_catalog else "rolling-verification",
            "lastRunSkipped": False,
        }
    )

    print(
        "maintenance verification: finished "
        f"{processed:,}/{budget:,} checks in {elapsed/60:.1f}m with {workers} workers; "
        f"{enriched:,} available, {changed:,} content changed, "
        f"{metric_updates:,} metric-only updates, {missing:,} 404, "
        f"{restricted:,} restricted, {restored:,} restored, "
        f"{transient:,} transient; cursor {cursor:,}/{total:,}; "
        f"completed passes {completed_passes:,}.",
        flush=True,
    )

    return {
        "processed": processed,
        "enriched": enriched,
        "changed": changed,
        "contentChanged": changed,
        "metricUpdates": metric_updates,
        "missing": missing,
        "restricted": restricted,
        "restored": restored,
        "transient": transient,
        "priorityProcessed": priority_processed,
        "coverageMissingFileAttempted": min(priority_processed, len(coverage)),
        "coverageMissingFileSelected": len(coverage),
        "sequentialProcessed": sequential_processed,
        "sequentialCovered": sequential_covered,
        "verificationWorkers": workers,
        "verificationCursor": cursor,
        "verificationTotal": total,
        "verificationPass": completed_passes + 1,
        "verificationCompletedPasses": completed_passes,
        "timeLimited": time_limited,
        "durationSeconds": elapsed,
    }


def should_start_missing_catchup(pending: int, catchup: Any, *, threshold: int = 1000) -> bool:
    """Start/restart automatic catch-up when a substantial new queue appears."""
    return pending >= threshold and (
        not isinstance(catchup, dict)
        or not catchup
        or catchup.get("enabled") is False
    )


def maintenance_configure_cloud(config: dict[str, Any], store):
    state, bloom = _original_configure_cloud(config, store)

    crawler = config.setdefault("crawler", {})
    if crawler.get("quota_maintenance_active"):
        # Leave catch-up state intact but do not promote the budget this cycle.
        crawler["missing_verification_budget"] = min(50, int(crawler.get("missing_verification_budget") or 50))
    elif crawler.get("verify_missing_only"):
        # One verification kickoff enables scheduled catch-up until the
        # missing-ID queue actually drains. No arbitrary run-count expiry.
        pending = len(state.get("missingChecks") or {})
        state["missingVerificationCatchup"] = {
            "enabled": bool(pending),
            "perRunBudget": 5000,
            "startedAt": legacy.utc_now(),
            "runsCompleted": 0,
            "lastPending": pending,
        }
        print(
            f"Missing-ID catch-up queued: {pending:,} suspects; "
            "up to 5,000 per scheduled run until the queue is empty.",
            flush=True,
        )
    elif crawler.get("scheduled_latest_only"):
        pending = len(state.get("missingChecks") or {})
        catchup = state.get("missingVerificationCatchup")
        if should_start_missing_catchup(pending, catchup):
            catchup = state.setdefault("missingVerificationCatchup", {})
            catchup.update({
                "enabled": True,
                "perRunBudget": 5000,
                "startedAt": legacy.utc_now(),
                "runsCompleted": 0,
                "lastPending": pending,
            })
            catchup.pop("completedAt", None)
            print(
                f"Automatic missing-ID catch-up activated for {pending:,} "
                "unresolved IDs (no manual kickoff required).",
                flush=True,
            )
        if isinstance(catchup, dict) and catchup:
            # Migrate the already-started 18-run campaign, even if the old
            # runsRemaining counter has reached zero.
            catchup.pop("runsRemaining", None)
            pending = len(state.get("missingChecks") or {})
            if pending == 0:
                if catchup.get("enabled") is not False:
                    catchup["completedAt"] = legacy.utc_now()
                catchup["enabled"] = False
            elif catchup.get("enabled") is not False:
                catchup["enabled"] = True
                crawler["missing_verification_budget"] = min(
                    5000, max(1, int(catchup.get("perRunBudget") or 5000))
                )
                crawler["missing_verification_catchup_active"] = True
                print(
                    f"Missing-ID catch-up: {pending:,} candidates remain; "
                    f"up to {crawler['missing_verification_budget']:,} checks "
                    "this scheduled run; no preset number of batches.",
                    flush=True,
                )

    optimized_scan_listing = legacy.scan_listing
    optimized_explore_more = legacy.explore_more
    optimized_observe_bot = legacy.observe_bot
    optimized_verify_missing = legacy.verify_missing

    def observe_with_change_refresh(
        record: dict[str, Any] | None,
        incoming: dict[str, Any],
        *,
        source: str,
        at: str,
    ):
        existed = record is not None
        observed, changed = optimized_observe_bot(
            record,
            incoming,
            source=source,
            at=at,
        )
        # The optimized Typesense path has already removed volatile counters and
        # updatedAt noise. A remaining change is useful enough to refresh richer
        # character-API fields such as greeting/personality when available.
        if existed and changed and source == "typesense":
            bot_id = str(observed.get("id") or "").lower()
            if bot_id:
                optimized.cloud._priority_add(state, "priorityEnrichment", bot_id)
        return observed, changed

    def maintenance_scan_listing(
        client,
        run_config: dict[str, Any],
        name: str,
        sort_by: str,
        at: str,
        run_state: dict[str, Any],
    ):
        if ((run_config.get("crawler") or {}).get("verify_missing_only") or
                (run_config.get("crawler") or {}).get("coverage_sweep_only") or
                (run_config.get("crawler") or {}).get("quota_full_catalog_verification")):
            # Preserve stored rankings and the site runtime config, while making
            # zero public Typesense discovery/listing requests.
            return {"ok": False, "skipped": True, "count": 0,
                    "new": 0, "changed": 0, "ids": []}
        if name == "latest":
            return _scan_latest_until_overlap(
                client,
                run_config,
                name=name,
                sort_by=sort_by,
                at=at,
                state=run_state,
                store=store,
                ingest_listing=optimized_scan_listing,
            )
        return optimized_scan_listing(
            client,
            run_config,
            name,
            sort_by,
            at,
            run_state,
        )

    def maintenance_explore_more(
        client,
        run_config: dict[str, Any],
        at: str,
        run_state: dict[str, Any],
    ):
        if (run_config.get("crawler") or {}).get("scheduled_latest_only"):
            # Do not touch saved deep-discovery cursor, bloom pass, page counter
            # or checkpoints. A later manual run resumes exactly where it left off.
            print(
                "explore: skipped for scheduled latest-only maintenance; "
                "manual discovery preserves the saved deep-sweep cursor.",
                flush=True,
            )
            return {
                "hits": 0,
                "new": 0,
                "changed": 0,
                "mode": str((run_state.get("exploration") or {}).get("mode") or "page"),
                "pageBudget": 0,
                "pagesCompleted": 0,
                "durationSeconds": 0,
                "timeLimited": False,
                "errors": [],
                "skipped": True,
                "purpose": "scheduled-latest-and-maintenance",
                "sweepPass": int((run_state.get("exploration") or {}).get("pass") or 0),
            }
        result = optimized_explore_more(client, run_config, at, run_state)
        if (run_config.get("crawler") or {}).get("catalog_audit_run"):
            complete = bool(result.get("naturalEnd")) and not result.get("errors") and not result.get("timeLimited")
            run_state["_catalogAuditReady"] = complete
            audit = run_state.setdefault("catalogAudit", {})
            audit.update({
                "lastAttemptAt": at,
                "lastPassComplete": complete,
                "lastPagesCompleted": int(result.get("pagesCompleted") or 0),
                "lastCandidatesQueued": int(result.get("missingQueued") or 0),
                "lastPublicChangesSaved": int(result.get("changed") or 0),
            })
            if complete:
                audit["lastCompletedAt"] = at
                audit["lastCompletedPass"] = int((run_state.get("exploration") or {}).get("pass") or 0)
            print(
                "catalog audit: " +
                ("public pass complete; begin bounded Character API checks for missing IDs"
                 if complete else "public pass not complete; preserve cursor and defer missing-ID checks"),
                flush=True,
            )
        result["purpose"] = "deep-refresh-and-deletion-sweep"
        result["sweepPass"] = int((run_state.get("exploration") or {}).get("pass") or 0)
        return result

    def maintenance_enrich_queue(
        client,
        run_config: dict[str, Any],
        at: str,
        run_state: dict[str, Any],
    ):
        return _maintenance_character_refresh(
            client,
            run_config,
            at,
            run_state,
            store=store,
        )

    def maintenance_verify_missing(
        client,
        run_config: dict[str, Any],
        at: str,
        run_state: dict[str, Any],
        seen_public: set[str],
    ):
        if (run_config.get("crawler") or {}).get("catalog_audit_run"):
            pass_complete = bool(run_state.pop("_catalogAuditReady", False))
            if not pass_complete:
                return {
                    "verified": 0, "deleted": 0, "restored": 0,
                    "skipped": True, "skipReason": "awaiting-complete-public-pass",
                    "deferredSameRun404": 0,
                }

        # A first 404 discovered by the rolling character sweep is already one
        # explicit observation. Do not immediately hit the same bot again a few
        # minutes later and count that as an independent confirmation.
        checks = run_state.setdefault("missingChecks", {})
        deferred: dict[str, dict[str, Any]] = {}
        for bot_id, info in list(checks.items()):
            if (
                int(info.get("lastStatus") or 0) == 404
                and str(info.get("lastAt") or "") == at
            ):
                if bot_id in seen_public:
                    checks.pop(bot_id, None)
                else:
                    deferred[bot_id] = checks.pop(bot_id)

        try:
            result = optimized_verify_missing(
                client,
                run_config,
                at,
                run_state,
                seen_public,
            )
        finally:
            for bot_id, info in deferred.items():
                checks.setdefault(bot_id, info)
        result["deferredSameRun404"] = len(deferred)
        if (run_config.get("crawler") or {}).get("missing_verification_catchup_active"):
            catchup = run_state["missingVerificationCatchup"]
            catchup["runsCompleted"] = int(catchup.get("runsCompleted") or 0) + 1
            catchup["lastBatchAt"] = at
            catchup["lastBatchChecked"] = int(result.get("verified") or 0)
            catchup["lastPending"] = len(checks)
            if checks:
                catchup["enabled"] = True
                print(
                    f"Missing-ID catch-up: {len(checks):,} candidates remain "
                    f"after batch {catchup['runsCompleted']:,}; "
                    "the next scheduled archive will continue.",
                    flush=True,
                )
            else:
                catchup["enabled"] = False
                catchup["completedAt"] = at
                print(
                    f"Missing-ID catch-up complete after "
                    f"{catchup['runsCompleted']:,} scheduled batches; "
                    "normal verification budget resumes.",
                    flush=True,
                )
        return result

    legacy.observe_bot = observe_with_change_refresh
    legacy.scan_listing = maintenance_scan_listing
    legacy.explore_more = maintenance_explore_more
    legacy.enrich_queue = maintenance_enrich_queue
    legacy.verify_missing = maintenance_verify_missing

    return state, bloom


def main() -> int:
    # optimized.main() installs whatever is currently bound to
    # optimized.optimized_configure_cloud, so patch it before entering the
    # existing batched/sharded runner.
    optimized.optimized_configure_cloud = maintenance_configure_cloud
    try:
        return batched.main()
    finally:
        optimized.optimized_configure_cloud = _original_configure_cloud


if __name__ == "__main__":
    raise SystemExit(main())

