# Archive → QoL For You, version 1

Base: `https://spicychat-archive-import.dragongraf.workers.dev/api/archive/recommendations/v1`.
Static machine-readable descriptor: [qol-for-you-contract.json](https://spicychatarchive.drache.uk/data/qol-for-you-contract.json).

This is public knowledge, not a recommendation engine for individual people. QoL owns ratings/reviews, Favorites/Later and exclusions, profiles, interaction statistics, learning, ranking and storage. Never send conversations, favorites/collections, reviews, an account/installation ID, private/hidden bot IDs or an identifiable preference profile. Request public topic batches independently of personal data; fetching a generic topic still reveals that topic to the service/network. Offer an Archive-off/native-only option and do not generate queries from sensitive personal profiles. No new telemetry, identity, native API request, writes or list operations on the request path.

## Existing infrastructure reused

- Exact historical reference API (see [reference-metadata-api.md](reference-metadata-api.md)); directly attributed public crawler metadata, raw metrics, freshness and availability. No full definitions exposed.
- [Collection catalogue](https://data.spicychatarchive.drache.uk/indexes/collection-recommendations.json): observed name/title terms and phrases, alternate spellings, language evidence, related keywords, tags, correlations (conditional share/lift/Jaccard); results are historical aggregate evidence, not synonyms or live totals. [Shared rules](https://spicychatarchive.drache.uk/data/public-classification-rules.json), [language palette](https://spicychatarchive.drache.uk/data/language-palette.json), [statistics directory](https://spicychatarchive.drache.uk/data/statistics-directory.json), [community themes](https://spicychatarchive.drache.uk/data/community-tags/manifest.json). Rule-based themes are distinct from verified community tags and official tags.
- Creator-index shard aggregation and the existing quota-checked tag-statistics pass; no new corpus traversal, API crawl or separate collection of hidden definitions. A missing description may also use a separately dated independently public observation with explicit internal descriptionEvidence provenance; explicit clears are not filled, and no private or merged source is used. Candidate projection is added to existing creator rows when those records are updated or indexes are organically rebuilt. Older merged lastKnown rows are not considered independently trusted public evidence. Candidate coverage starts partial and increases as the index is refreshed.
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


## Expanded QoL v0.3.33 contracts

The original candidate endpoint, exact reference-v1 shape, 20-ID bulk limit,
rating semantics and request budgets remain unchanged. The manifest adds
`timestampContract`, `expandedIndex`, `expandedLimits` and two endpoint URLs.
The expanded index may be temporarily unavailable until the guarded statistics
pass publishes it. The standalone data copy is not a live API.

### GET /timestamps?ids=UUID,UUID&type=chatbot

One to 20 canonical public UUIDs; type defaults to chatbot and also accepts
lorebook, rulebook, groupChat and persona (Persona returns unsupported-type).
Group timestamps use only an existing archived record with an explicitly
public, typed `META` snapshot. The ordinary crawler excludes META, so
`timestampCapabilities.groupCatalogIndexed=false`; expect no-public-evidence
for most groups and use native/local fallback. No native group request,
private group membership, group contents or Persona data are collected.
Reference-v1 group behavior remains unsupported.
No personal lists or other parameters. Bulk metadata found rows add a
`timestamps` object; the timestamp route reuses the same per-ID cached
projection for chatbots and returns only timestamp evidence. It reads no
native API. Shared limits: two in flight, 30 uncached reference reads/minute
per isolate; an attachment catalog read counts once against the same budget.
No additional per-attachment reads; public catalog cached for 15 minutes.
Concurrent lookups share the same in-flight request; a failed catalog read
backs off for 60 seconds. `attachments.lookupState` explicitly identifies
unresolved, resolved-public-catalog, temporarily-unavailable, rate-limited,
not-required or not-collected. Transient failures make the bulk response
`complete:false`, with a short per-ID cache rather than six hours.
Use `If-None-Match` with a previous successful response's weak ETag on the
same exact URL to get HTTP 304 when the semantic results are unchanged.
Bulk responses with transient failures are no-store and have no ETag.
Successful responses use a five-minute client cache; per-ID positive
projections cache for six hours and negatives for five minutes. This is
conditional refresh, not an exhaustive incremental event stream.
The historical reference endpoint remains unchanged.

Each field is an observation: `value` (ISO UTC or null), `state`
(observed/unavailable), `source`, `observedAt`, `confidence`. Native
dates additionally include `nativeField` where known. The timestamp object
has contract `archive-entity-timestamps-v1`, schemaVersion 1, resource,
currentVerified unknown, and:

* nativeCreatedAt, nativePublishedAt, nativeUpdatedAt: native-source dates
  only; ISO timestamps or native integer Unix milliseconds (2000–2099). Seconds, numeric strings and invalid dates are not guessed. No first-seen fallback; conflicting aliases unavailable. General native
  updates may be caused by message counts and MUST NOT be labeled creator edits.
* archiveFirstObservedAt, archiveLastObservedAt, archiveLastScannedAt:
  trusted public observation dates; scanned means last explicit Character API
  snapshot (books: recorded public detail scan). Unknown if not collected.
* archiveLastContentChangeAt: detection time of compared same-source public
  snapshots with actual changed fields, not the edit time; no counters, rating,
  ranking, token count, hidden definition or first capture. For older chatbot
  history, only sequential attributable public `to` values for name/title/
  description/tags are compared; never merged prior values. Book content
  detections compare stored public versions when catalog records refresh;
  native entry timestamps and counts alone are not content changes.
* latestAttachedLorebookUpdateAt, latestAttachedLorebookContentChangeAt:
  latest observed public catalog evidence among bounded explicit native
  attachment IDs (32 max). Unresolved IDs are counted, not returned. No private
  book content or IDs are exposed. Catalog dates may postdate an association.
* effectiveUpdatedAt, effectiveContentChangeAt: only where attachment coverage
  is complete as observed (explicit no attachments, or book itself). Otherwise
  null, not guessed. effectiveUpdatedAtLowerBound /
  effectiveContentChangeAtLowerBound report direct evidence and public attached-book dates no later than the
  attachment observation. A historical association cannot establish a current
  lower bound. All are
  historical, current public status remains unverified.
* attachments: coverage unknown / partial-historical / explicit-none-observed /
  not-applicable, complete, observedAt, source, publicResolvedCount,
  unresolvedCount. Explicit none requires both false flag and empty list;
  nonempty lists are not assumed complete. Historical relationship catalogue
  remains separately available; unresolved links and group configurations are
  not verified in this API.

Example (shortened; values illustrative):
```json
{"id":"aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa","result":"found","timestamps":{
 "contract":"archive-entity-timestamps-v1","schemaVersion":1,"currentVerified":"unknown",
 "nativeUpdatedAt":{"value":"2026-12-20T12:00:00.000Z","state":"observed","source":"typesense",
 "observedAt":"2026-12-20T13:00:00.000Z","confidence":"source-attributed","nativeField":"updated_at"},
 "archiveLastContentChangeAt":{"value":null,"state":"unavailable","source":null,"observedAt":null,"confidence":"unknown"},
 "effectiveUpdatedAt":{"value":null,"state":"unavailable","source":null,"observedAt":null,"confidence":"unknown"},
 "attachments":{"coverage":"partial-historical","complete":false,"publicResolvedCount":1,"unresolvedCount":0}
}}
```

### GET /expanded-candidates

Same base and generic public query contract. Kinds: all, tag, tag-pair,
keyword, theme, fandom, language, topic, creator (exact normalized username; existing
/candidates also remains supported). Keys: all: all; tag exact normalized official tag; tag-pair
two supported official tags joined by URL-encoded plus, sorted by server;
keyword exact vocabulary term recognized from name/title/description or bounded
public greeting and explicitly visible definition text;
topic exact bounded lexical phrase (NFKC, lowercase, collapse whitespace)
from public name/title/description or visible content, matched via a
64-bit SHA-256 prefix; no raw content or arbitrary query is sent upstream.
Topic facets select up to 8,192 unique term hashes independently of
popularity/creator order and contain up to 100 relevant and 20 other
candidates per pool (may be reduced by storage caps). Missing topic facet
means not indexed in this bounded sample, not no matching bot. No automatic
broadening. Lexical matches are not semantic verification; use native fallback
for unsupported names, spellings, negations, or scripts.
Theme controlled classification ID; fandom exact slug advertised in
expandedIndex.fandoms; language ISO code in shared palette. Fandom evidence is
explicit lexical alias matching, NOT verified franchise membership. No
automatic broadening of strict fandom requests. The alias catalogue is intentionally bounded (54 franchises); topic discovery
expands beyond it, while native search remains necessary for uncovered terms.
Alternative spellings, related keywords and correlations remain available
through the existing vocabulary; resolve them locally, not by sending a
private profile. Language evidence is inferred/reported, not verified fluency.

Pools:
- relevant: deterministic daily rotated sample, up to 600 for all/tag/theme/
  fandom, up to 300 for other facets.
- lesser-known: observed low message counts, includes known zero.
- recently-created, recently-published: exact native date only.
- recently-updated: general native update, including activity.
- recently-changed: same-source observed meaningful changes only.
- recently-effective-updated / recently-effective-changed: complete historical
  attachment evidence only (currently explicit no attachments).
- recently-effective-updated-lower-bound / recently-effective-changed-lower-bound:
  direct entity evidence plus positively resolved public Lorebook dates no
  later than the attachment observation. Not confirmed current effective
  dates. For recommendations use meaningful-change pools, not native updates.
- recent: publication date, falling back to native creation date (compatibility).
- older: oldest observed creation dates.
- refreshed: observedAt, suitable for opportunistic incremental refresh.
  This is NOT an exhaustive changes feed.
Other pools are up to 150–300; creator pools up to 600. Samples may be
trimmed within the aggregate size cap. Creator date ranges filter the existing
creator portfolio before sampling; all other date ranges filter sampled rows. Request limit 1–50, offset 0–599, snapshot required
for subsequent pages. HTTP 409 if snapshot changed. Optional from (inclusive)
and to (exclusive) ISO UTC or YYYY-MM-DD (UTC) are allowed only on date pools,
and filter the bounded sample, not the entire archive; matchedIndexed is the
unfiltered facet count. Date filters must remain unchanged across pages.
Unknown dates excluded. Native verification still required. Missing index/facet
does not mean no matching bot. Use native search for full date ranges.

Example:
`/expanded-candidates?kind=fandom&key=jujutsu-kaisen&pool=recently-created&from=2026-12-01&limit=30`

No additional corpus scan. The separate index uses the same source-attributed
creator aggregation and 64 fixed shards + manifest written last (65 extra
guarded Class A writes plus normal usage checkpoint), 4 MiB per shard and
64 MiB aggregate raw cap, at least 192 MiB storage headroom. Shares the existing
2-flight/24 uncached-read-per-minute candidate budget and 5-minute shard cache.
Existing rows without the new evidence are not backfilled by an extra
full-catalog crawl; organic refresh and any independently authorized index
rebuild progressively increase coverage. During ordinary index update, a
public Lorebook catalogue is cached once per process for historical bounds,
not refreshed per bot; only dates are persisted (never attachment IDs).
Manifest coverage includes per-date evidence counts; feature availability
is gated by the actual published pool/kind list. On older snapshots unsupported
pools return HTTP 400 rather than a misleading empty result.
The public copy retains the reviewed allowlist (no free-text keywords);
native general-update dates are now included where available. Expanded
intelligence stays on the worker until a separately validated public
mirror projection and removal/retention process is established.

First public mirror snapshot: `qol-v1-50600436085`, 4,551 rows (partial).
Data and Intelligence manifests must match snapshot and source digest.
Continue using native fallback, cache shards, and never send private data.

### Incremental public projection migration

The normal creator aggregation can also upgrade 10,000–30,000 already-stored
public-record projections per guarded run (no native requests, bot-object
writes, or R2 List calls). It resumes from a private cursor through the
creator shards, batches changes into the existing shard object, and skips
records already upgraded. It requires the fresh full-catalog guard plus
100,000 Class B and 10,000 Class A operations of headroom and 384 MiB of
storage headroom. Creator shards exceeding 28 MiB stop the migration rather
than risking the Worker read limit. The migration is not a guarantee that old
records have trustworthy public-source snapshots; records lacking such
evidence remain ineligible. Current live manifest coverage is authoritative.
A complete pass at the initial cap and daily cadence can take months;
ordinary scans upgrade rows independently.

### Integration verification (December 22)

The machine-readable static descriptor is [qol-for-you-contract.json](../data/qol-for-you-contract.json).
Synthetic response fixtures are [qol-for-you-examples.json](../data/qol-for-you-examples.json).
Consult the live manifest first, especially `expandedIndex.kinds`, `pools`,
`coverage.dateEvidenceRows`, and `timestampCapabilities`. A published pool
can legitimately contain zero date-attributed rows. The new native-date
parser revisits old projection versions using the existing guarded
record checkpoint migration; no data is inferred from scan dates. Only public
records with source evidence qualify. Archive mirrors remain separate,
copy-only and not a live timestamp service.

Native source dates are preserved across partial later snapshots with their
original observation time. The normal scan saves these compact date
observations only when a record would otherwise be written; the date capture
does not itself schedule bot-object writes. Existing records with dates only
in unattributed merged lastKnown remain unavailable. Public Lorebook
catalogs additionally publish field-attributed native dates on ordinary
catalog refreshes; older summaries retain catalog-level provenance.

### Content matching (additive v1)

Bulk metadata still accepts up to 20 UUIDs. Check the live manifest for
`contentMatching.version: 1`. Each found chatbot can have
`classification.contentMatching` containing:

- `fields.name/title/description/greeting/scenario/personality`: independent
  lexical theme IDs, evidence state, native field, source, observedAt and
  confidence. Personality may use the public native persona field when the
  personality field is absent. Scenario and personality are classified only when
  `definition_visible === true`. Empty or missing text is unavailable.
- `titleKeywords` and `titlePhrases`: up to 48 distinct one-to-three-word
  lexical signals combined, stripped of generic words, URLs, template placeholders
  and email-like strings. These are candidates, not a semantic interpretation.
  No greeting, scenario or personality text is returned.
- `definitionVisible`, `definitionSizeCategory`, `tokenCount`: dated native
  observations, never inferred from text length. Existing native size categories
  are small, medium, large, very-large and very_large. Do not infer a size from
  tokens; missing, invalid or unknown values are null. Token count is a
  nonnegative safe integer reported by the native snapshot, not independently
  retokenized.
- `imageGeneration`: metadata only, `rankingSignal: false`. An explicit
  public boolean `image_generation_enabled` is accepted if present; native
  availability/name has not been independently verified and otherwise the
  observation is missing. Never infer this from images, tags or descriptions.

The rules are published at `/data/qol-content-rules.json`. Phrase extraction
is bounded to the first 400 characters and 48 tokens per field. Curated themes
and existing fandom aliases inspect up to 16,000 characters of visible fields.
No unsegmented CJK keyword inference; existing curated multilingual fandom
aliases and language facets remain available. Theme matches are lexical, may
include negated or incidental mentions, and must not be treated as confirmed
creator classifications.

When the live **expandedIndex.contentMatching.version** is 1, the expanded
candidate endpoint supports independent `name-theme`, `title-theme`,
`description-theme`, `greeting-theme`, `scenario-theme`, `personality-theme`
and `title-topic` facets. Use the manifest's `fieldThemes` vocabulary for
theme keys and exact normalized title words/phrases for title-topic. Existing
`topic`, `fandom`, tag and date pools remain available. Query lexical topics
one at a time; combine/deduplicate native UUIDs locally. Topic and title-topic
selection is bounded (8,192 and 2,048 terms respectively), not an exhaustive
search engine. Common retained lexical terms matching over 20% of eligible
projected rows and at least 100 rows are suppressed at publication; per-bot
title terms are stop-word filtered but do not establish corpus rarity.

Example:

```text
GET /api/archive/recommendations/v1/expanded-candidates?kind=personality-theme&key=loyal&includeTags=Fantasy,Drama&excludeTags=Horror&definitionSizes=medium,large&limit=20
```

Optional comma-separated `includeTags` (all-of), `excludeTags` (none-of),
`definitionSizes` (any-of). Values are case-insensitive and normalized;
use the published filter vocabulary, at most 12 tags per list and 5 sizes.
Unknown values, duplicates and overlapping included/excluded tags return
400 `invalid_filter`. An older published manifest without these filters
returns 400 `unsupported_filter`. Missing tag evidence rejects either tag
filter; missing size rejects a size filter. Unknown is not proof that a tag
is absent. Filters run before offset/limit against the bounded sample (or
creator index), with no extra per-candidate record fetches. `matchedIndexed`
is the unfiltered facet count; `poolSize` is the filtered bounded pool size.
Retain exactly the same facet, pool, filters, date range and snapshot on
subsequent pages. Deduplicate UUIDs across facets. Continue using private
ranking and preferences locally.

Projection version 4 is built gradually by the existing quota-guarded
backfill, normally 10,000 and up to 30,000 stored public records per run; no extra native
scans. Old projection rows have unknown new filter evidence. Check manifest
coverage and `contentMatching.filterEvidenceRows`; an empty filtered result
does not mean no matching chatbot exists. The same shard byte ceilings,
cache TTLs, request limits and timestamp semantics remain unchanged.

### Aggregate dashboard

`https://spicychatarchive.drache.uk/qol-foryou/` presents compact public
statistics at `/data/qol-foryou-stats.json` (contract
`archive-qol-foryou-stats-v1`). Generated only after expanded candidate
publication succeeds, during the existing pass; no additional R2 reads,
writes, or native requests are made to collect these statistics. The
dashboard reads the GitHub Pages JSON only. Counts are historical public
projections, not current live bot counts. Unknown fields include old
projections; explicitly hidden and unavailable fields are counted separately
when that evidence exists. Pool eligibility and returned bounded pool sizes
are distinct. Daily snapshots cover up to 90 days. A skipped or failed
publication retains the last successful snapshot. Mirror publication and
API health are separate live resources, linked but not polled by the page.

The projection batch may expand to 30,000 only with at least 50,000 Class A, 500,000 Class B and 1 GiB storage guard headroom. Otherwise the normal 10,000-record batch and bounded checkpoint remain in force. No projection cursor reset or extra native requests.

## Independent NSFW evidence
See [classification semantics](nsfw-classification.md). Bulk metadata includes nullable native flags and independent public-tag evidence. Expanded candidates accept `effectiveNsfw=true|false|unknown`. Missing or stale evidence requires native fallback; strict SFW accepts explicit false only. Attached lorebook classifications are returned independently in timestamp attachment evidence when available.
