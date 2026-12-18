# Archive → QoL For You, version 1

Base: `https://spicychat-archive-import.dragongraf.workers.dev/api/archive/recommendations/v1`.
Static machine-readable descriptor: [qol-for-you-contract.json](https://spicychatarchive.drache.uk/data/qol-for-you-contract.json).

This is public knowledge, not a recommendation engine for individual people. QoL owns ratings/reviews, Favorites/Later and exclusions, profiles, interaction statistics, learning, ranking and storage. Never send conversations, favorites/collections, reviews, an account/installation ID, private/hidden bot IDs or an identifiable preference profile. Request public topic batches independently of personal data; fetching a generic topic still reveals that topic to the service/network. Offer an Archive-off/native-only option and do not generate queries from sensitive personal profiles. No new telemetry, identity, native API request, writes or list operations on the request path.

## Existing infrastructure reused

- Exact historical reference API (see [reference-metadata-api.md](reference-metadata-api.md)); directly attributed public crawler metadata, raw metrics, freshness and availability. No full definitions exposed.
- [Collection catalogue](https://data.spicychatarchive.drache.uk/indexes/collection-recommendations.json): observed name/title terms and phrases, alternate spellings, language evidence, related keywords, tags, correlations (conditional share/lift/Jaccard); results are historical aggregate evidence, not synonyms or live totals. [Shared rules](https://spicychatarchive.drache.uk/data/public-classification-rules.json), [language palette](https://spicychatarchive.drache.uk/data/language-palette.json), [statistics directory](https://spicychatarchive.drache.uk/data/statistics-directory.json), [community themes](https://spicychatarchive.drache.uk/data/community-tags/manifest.json). Rule-based themes are distinct from verified community tags and official tags.
- Creator-index shard aggregation and the existing quota-checked tag-statistics pass; no new corpus traversal, API crawl or separate collection of hidden definitions. Candidate projection is added to existing creator rows when those records are updated or indexes are organically rebuilt. Older merged lastKnown rows are not considered independently trusted public evidence. Candidate coverage starts partial and increases as the index is refreshed.
- Publication: up to 64 bounded fixed R2 shard writes plus one manifest and normal usage checkpoint, only when optional collection publication has fresh headroom and nonempty candidate evidence. No new scheduled scan. The manifest is written last, and mixed shard snapshots fail closed. This first publication is a deployment dependency; metadata bulk can work before it exists. Creator queries reuse an existing shard independently of candidate publication.

## GET /manifest
No parameters. HTTP 200 even if the index is not yet published. Check `candidateIndex.status`, schemaVersion and contract; a missing index is not an empty corpus. Example (illustrative, not live counts):
```json
{
  "schemaVersion": 1, "contract": "archive-recommendations-v1", "ok": true,
  "candidateIndex": {
    "status": "available", "snapshot": "2026-12-18T08:00:00Z",
    "coverage": {"indexedRows": 1500000, "eligiblePublicRows": 12000, "incremental": true},
    "poolLimit": 150, "shards": 64
  },
  "limits": {"metadataIds": 20, "pageSize": 50, "poolSize": 150},
  "endpoints": {"metadata": "/api/archive/recommendations/v1/metadata",
    "candidates": "/api/archive/recommendations/v1/candidates",
    "vocabulary": "https://data.spicychatarchive.drache.uk/indexes/collection-recommendations.json"},
  "ratingScale": "unverified"
}
```

## GET /candidates
Parameters: `kind=all|tag|keyword|theme|creator`, `key` (max 120 chars; all requires `all`), `pool=relevant|recent|lesser-known` (default relevant), `limit=1..50` (default 50), `offset=0..149` (default 0), `snapshot` (required for next pages, use previous response exactly). One facet per request. Tag names/keywords NFKC normalized lower-case; creator exact public username (trimmed, case insensitive); themes use shared rule IDs. Keyword facets are exact allowlisted terms selected by the existing aggregate vocabulary discovery from name/title; not arbitrary full-text search. Related terms/aliases can be fetched from vocabulary and sampled as separate public facets; QoL merges them locally. Creator lookup is one existing hashed shard and returns only that creator's projected public candidates. It may be unavailable if the shard exceeds 32 MiB decoded/stored or the creator exceeds 50k indexed bots.

`GET /candidates?kind=theme&key=dragon&pool=recent&limit=2`
```json
{
  "schemaVersion": 1, "contract": "archive-recommendations-v1", "ok": true,
  "kind": "theme", "key": "dragon", "pool": "recent",
  "snapshot": "2026-12-18T08:00:00Z",
  "coverage": {"indexedRows": 1500000, "eligiblePublicRows": 12000, "incremental": true, "facetAvailable": true},
  "matchedIndexed": 140, "poolSize": 100,
  "ids": ["aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa", "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"],
  "nextOffset": 2, "currentVerified": "unknown"
}
```
IDs are illustrative. Relevant = deterministic diversified sample of matching rows, not a personalized score; recent orders by observed native published date, falling back to native creation date (not archive first-seen; creation is not publication); lesser-known sorts by observed ascending message count, including actual zero, excludes missing counts. Each pool is capped at 150; matchedIndexed counts eligible matching rows before sampling, not all live bots. Suppression can shorten pages; follow nextOffset, not returned array length. Empty/unknown facet does not establish that no bots exist. For creator, coverage is partial, plus creatorStats (portfolioRows, eligiblePublicRows, messageCountObservedRows, sumObservedMessages, scope). Creator counts/sum are historical, not lifetime or daily statistics. Different creators and facets can overlap; dedupe IDs. HTTP 409 snapshot changed: restart only that facet; HTTP 503 unavailable: fallback. Client verifies current public visibility before displaying/using a bot.

## GET /metadata?ids=UUID,UUID
1–20 distinct canonical lower-case UUIDs, no body or other parameters. Only IDs already independently known to be public; do not bulk-upload Favorites or private lists. Reuses existing exact lookup, cache infrastructure and shared two concurrent uncached reads and 30 uncached reads/min/isolate. Bulk classification projections have separate per-ID cache entries to preserve the strict reference-v1 response field set. No full corpus or discovery-shard scans. Results correspond to input order. Each result may be found, no-public-evidence, suppressed, rate-limited (retryAfter seconds), or temporarily-unavailable; complete=false if any transient result. HTTP 200 may be partial. No-public-evidence is not deleted; suppressed must not be shown. A found historic deleted bot must not be recommended.

```json
{
  "schemaVersion": 1, "contract": "archive-recommendations-v1", "ok": true,
  "servedAt": "2026-12-18T08:05:00.000Z", "complete": true,
  "results": [
    {"id":"aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa","result":"found",
      "metadata":{"name":{"value":"Example character","state":"observed","observedAt":"2026-12-18T07:00:00.000Z","source":"archive-public-crawler","nativeField":"name","historical":true,"nativeSource":"typesense"}},
      "availability":{"currentVerified":"unknown","lastObservedStatus":"public"},
      "classification":{"rulesVersion":1,"source":"typesense","observedAt":"2026-12-18T07:00:00.000Z",
        "inspectedFields":["tags","name","title","description"],
        "categories":[{"id":"fantasy","confidence":"explicit-tag","evidenceFields":["tags"]},
          {"id":"dragon","confidence":"text-candidate","evidenceFields":["description"]}],
        "potentialConflicts":[]}}
  ]
}
```
Example shortened for readability; actual found rows include all reference metadata, metrics, archive and coverage, with per-field observations (including null/missing), plus classification.metrics containing source-dated messageCount, ratingScoreRaw and ratingCount from the inspected snapshot. Prefer compatible source-dated numeric observations and explicit native data; do not treat missing as zero, infer a 0–1 or 0–5 scale, or average incompatible ratings. Native dates are separate from archive observation/publication times. Native metadata is more authoritative for present values.

Classification applies the existing controlled label rules to the newest dated trusted allowed public snapshot: name/title/description/greeting and, only with definition_visible explicitly true, personality/persona and scenario. Fields absent or over 16k characters are not inspected. Original tags stay distinct, text matches are provisional evidence, not verified traits or calibrated probabilities. No definition/greeting text is emitted in classification. Negation/context and unsupported languages may cause false positives/negatives; do not automatically hide or permanently learn unrelated negative traits based on a match. Source visibility checks exclude META, unverified imports, hidden definitions, merged lastKnown and unknown/private visibility from the Character API. Current verification stays unknown. Classification may be null (e.g. historical deleted record, no dated snapshot, missing source-dated public fields). Raw historical metrics or description coverage may be missing, especially shard-only or unmaterialized bots.

## GET /vocabulary
Redirect to existing bounded collection catalogue, which has its own schemaVersion/generation date. Cache it separately (refresh daily/weekly; respect its date). No synonym or translation guarantee; unspaced scripts are not segmented by the existing term extractor. Use native queries for arbitrary keywords or recently published bots missing from the incremental Archive cohort.

## Limits, cache and fallback
- Candidate manifest/shards: 5-minute internal cache; max 2 MiB each, 2 concurrent candidate R2 reads and 24 uncached reads/min per isolate (NOT a global rate limit). Creator shard cap 32 MiB. Candidate response cache recommendation at most 1h, manifest at most 5min.
- Reference positive per-ID cache 6h, negative 5min; bulk envelope no-store. QoL can locally cache positive metadata for up to 6h (expiry calculated separately from observation freshness), negative five minutes; stale while offline if clearly labeled. No cache of failures as absence. Batch 20 max; default practical batches 10–20, one outstanding bulk request at a time; stagger and dedupe across candidate facets.
- On 429 honor Retry-After or per-result retryAfter; exponential backoff with jitter; on 503 use native fallback rather than hammering Archive. No global provider request quota promised; deployment operator should monitor R2 Class B and configure service-wide rate limits if demand grows.
- 400 invalid input; 405 wrong method; 409 snapshot changed; 429 rate limited; 503 temporary index/read failure. Ignore unknown schema versions, gracefully fall back. Do not persist unavailable/unknown as negative preference. Respect takedown suppression and native access; never treat historical status as current.
- Native public Typesense search/metadata remains essential for newest publication discovery, uncovered creators/keywords and shard-only bots. QoL alone ranks unseen candidates across pools, applies local blocks/exclusions/reviews, and decides when idle scanning or refresh is appropriate. No requirement to upload private chats, favorites, reviews or profiles.
- Code and contract tests are not proof of live Worker deployment or candidate publication. Check /manifest and a known-public bot before enabling Archive-assisted discovery by default.
