# Monthly Class A max-out
Every configured billing cycle, the last 72 hours before the assumed 28th 00:00 UTC boundary use the existing expanded rolling public verification profile. Only the remaining 995,000 cutoff headroom, minus the existing 10,000 per-run reserve and estimated operation costs, authorizes expansion. No monthly trajectory or green threshold. The ordinary six-hour runs continue; the existing four-hour missing-ID slot switches to additional rolling public maintenance during this window, with the last extra launch allowed at least five hours before the assumed boundary. The writer lock serializes jobs; guard checks happen after checkout, not at scheduling time. Delayed extra jobs must still pass the window, fresh matching provider status and at least the base planning room; otherwise they perform no crawl, replay, or fallback.

Prefer useful materialized public metadata maintenance and actual observations over repeated artificial writes. Existing 16 workers, 16,000 verification ceiling, 34,000 modeled operation ceiling, 20 latest pages, one-hour verification limit, Class B/storage limits, replay suspension and disabled images remain. No guaranteed write count: unchanged observations may cause no PUT; metrics lag, other account activity, runner queues and source availability affect the remaining allowance. The 995k boundary is based on fresh provider counters and practical buffers, not an atomic provider spending cap. The exact reset hour is unverified: the configured day and UTC boundary are a scheduling assumption; do not run new extra jobs across it. Normal guard operation resumes after the window.

For the current December 2026 cycle only, the temporary maintenance policy
also opts into the existing four-hour extra slot before the final 72-hour
window. A one-off `.github/rolling-maintenance-trigger.txt` push with the
commit message marker `Start extra rolling public maintenance` requests
the same rolling profile immediately. Both are subject to a fresh guard,
the same writer mutex, the 34k modeled operations / 16k checks ceiling,
and the five-hour pre-reset stop. Neither performs deep scans, replay,
fallback, or images. The early opt-in expires with the configured temporary
maintenance policy; later cycles keep the original 72-hour automation.

An explicitly requested bounded cursor discovery run may use the existing
deep Typesense cursor with a separate temporary guard-derived budget (at
most 35 pages, 750 modeled operations per page, plus an 8,000-operation
planning buffer; at least 250k Class B and 512 MiB storage headroom).
It uses the same writer lock, fresh provider report, five-hour stop and
995k cutoff; no rolling verification, image work, or fallback. A request
outside the permitted window or insufficient quota is skipped. This does
not unlock ordinary deep campaigns or fabricate writes.

### Full-catalog data cleanup

The four-hour extra slot now prioritizes sequential Character API verification of the entire known-ID order using the existing durable verificationSweep cursor. The regular six-hour run still checks newest/priority changes and advances the same cursor. During the extra window the scheduled deep-index slots become bounded cursor discovery rather than being skipped. Use the full-data-cleanup dispatch or the explicit full catalog cleanup trigger for another guarded batch. The full-data cleanup skips listing and priority work, retains deferred retries, and checks up to the existing 16,000-ID envelope per batch. A completed cursor pass means every position was attempted, not that every response succeeded; transient results are retried through the regular queue. Completion across the entire million-plus catalog requires many batches and is not guaranteed within the current billing cycle. No synthetic writes; only actual observed public changes are materialized.
