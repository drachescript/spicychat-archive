# API version observations v1

Contract: `spicychat-api-version-observations-v1`, schemaVersion 1. This is a companion aggregate export, NOT a change to the strict `spicychat-web-capture-v1` manifest. Frontend app-version and service-reported version are separate signals. Neither establishes a release timestamp or fleet-wide deployment.

See the synthetic example in data/web-api-version-fixture.json and canonical strict validator scripts/web_api_version_import.py. All keys required; unknown values use JSON null where permitted. producer is inspector; producerVersion is the actual capture producer version if known (not the version of a later exporter). reportDate is the date of the report, not a release date. observedFrom/observedTo are actual UTC bounds of eligible captured responses, never import time. scope native-generation-responses; method POST and routeTemplate /chat for directly verified samples, null pair for unverified owner reports. headerName is the exact normalized lowercase approved version-header name (validator restricts names; request extension if native name differs). Synthetic fixture uses x-api-version as an example only, not an observed native header. eligibleResponses is count of distinct eligible native responses in the sample, including absent/invalid headers, or null if unavailable. headerBearingResponses is the subset with one valid normalized version value; versionCounts sums exactly to that subset. Exclude conflicting duplicate header values, record missing/malformed separately locally. Deduplicate repeated Inspector representations of the same response using local evidence; if uncertain do not claim distinct responses. Never export request IDs or raw header maps. Counts are positive integers; producer version and service versions follow bounded native version syntax. Direct observed-passive-aggregate requires known interval, route and header; owner-reported-aggregate permits unknowns. Do not infer per-response frontend association from a separate saved HTML.

Validate locally:
    python scripts/web_api_version_import.py validate MANIFEST.json

Prepare explicitly reviewed public metadata in local history-branch checkout:
    python scripts/web_api_version_import.py reviewed-import MANIFEST.json /path/to/catalog.json --approve-public-metadata

Exact repeats are idempotent. Distinct reports may overlap; do not sum across them. Review corrected/superseding reports before replacing; no automatic merging. Catalog schemaVersion remains 1. Public apiVersionObservations is separate from versions, currentObservedVersion, first/last HTTP observations and release evidence. No auto-upload, capture, replay, authenticated navigation, generation or R2 writes. No private HTML, IDs, raw headers, payloads, account data, message content or full recordings. Only approved aggregate distributions are published. Owner reports remain marked as such until direct evidence can be inspected. No consumer changes required for existing structural captures.

## Expanded companion review — December 8, 2026

Inspector reports a local preview of `spicychat-api-version-research-companion-draft-v1` in v0.1.28. Architecture is compatible in principle; the draft is **not yet an approved import contract**. Exact proposal, synthetic input/expected output fixtures and the producer implementation must be reviewed before finalizing its name, schema or publication format. Do not infer fields from the summary or loosen the strict v1 validator. No historical catalog mutation is necessary. December 7's existing producerVersion remains null; the reported hard-coded v0.1.25 identifiers do not identify the actual producer.

Acceptance gates for the actual package:

- Distinct request app-version, response API-version and DOM frontend evidence; no inferred pair or deployment timestamp.
- Exact allowlisted aggregate fields, finite bounded sizes, integer counts (not booleans), normalized version syntax, no private IDs, raw headers, payloads, free-form sensitive fields or per-response records.
- Document deduplication, ambiguous identity exclusion, eligibility and coverage denominators; reconcile header classifications, per-version counts, pair marginals and HTTP status totals against their explicitly stated populations.
- Validate UTC interval and per-version first/last bounds; no import-time substitution.
- Define duration unit, sample population, missing/conflicting duration handling, transport categories, quantile algorithm and rounding. Validate empty groups, ordered finite nonnegative quantiles, sample totals, and subgroup bounds where populations align. Do not average percentiles or add overlapping reports.
- Distinguish installed, source-stamped producer, bridge and exporter versions; preserve unknowns and mixtures without backfilling historical observations.
- Run Inspector's exact synthetic inputs and expected outputs, v1 compatibility and negative/privacy tests before acceptance. Separate reviewed publication from local validation; exact repeat idempotence; no automatic uploads or R2 operations.

Both normal and slow December 7 observations used API 4.13.10. Timing evidence does not establish deployment causation. No additional native requests, polling or generations are authorized by this review.
