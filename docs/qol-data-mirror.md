# QoL copy-only data mirror (audit phase)

R2 stays authoritative. This is a distribution copy, not a new crawler or
replacement storage layer. No R2 keys are moved, deleted, or rewritten by the
mirror; existing stable APIs remain unchanged.

## Measured baseline and opportunity

The provider's 2026-12-20 05:49 UTC usage report lists 792,194 Class A and
3,493,306 Class B operations, 5,592,008,068 storage bytes and 1,538,713 objects.
The Class A split is 665,559 PutObject and 126,635 ListObjects. These are
account/bucket totals, **not** per-workflow attribution. Do not count all puts
as avoidable copy traffic. Current configured Class A stop is 995,000.

* Per-bot records: keep existing authoritative writes. Do not copy by reading
  all ~1.5 million objects.
* Creator index: the guarded daily name/tag stats job already reads 256
  creator shards in each respective pass. The new exporter runs inside the
  existing tag aggregation pass, consuming the same source-attributed
  recommendationPublic projection. It does not use the R2 store at all.
* Recommendation index: existing candidate publication is up to 64 shards
  plus a manifest per eligible run. The pilot produces separate all/tag/theme
  samples in the same pass, without additional R2 writes. Removing the
  existing 65 writes is NOT part of this audit and would require a measured
  API-compatible transition.
* Lorebook/rulebook catalog: existing reference API reads public catalog
  indexes with historical availability. Future safe book projections should
  reuse those publisher passes, not add a second crawl. Group metadata is
  currently unsupported in the reference API. No group, book, or relationship
  data is exported by the pilot.
* Existing public aggregate catalogs/keyword vocabulary, creator statistics,
  date/change projections and public version observations are expansion
  candidates. Do not mirror raw free text, private information or merged
  unverified history; establish redistribution eligibility before extending
  the allowlist. No individual client requests or personal data are needed.

## Audit output

Daily existing quota-guarded name/tag workflow stages a 3-day
`qol-mirror-audit` Actions artifact when it has eligible records. It is
not a live consumer URL, and no new R2 scan is scheduled. The artifact
contains one generated snapshot:

* `manifest.json` (`archive-qol-mirror-v1`): timestamps, coverage, byte
  counts, file checksums (SHA-256 of compressed bytes), and row count
  for metadata shards. Byte metrics exclude the manifest itself.
* `data/<prefix>.jsonl.gz`: selected metadata split by first two hex digits
  of SHA-256 of the lowercase UUID. Omitted partitions have no eligible rows.
  ID, native source, observedAt, native created/published timestamps (null
  when absent), nativeUpdatedAt (null in this pilot), controlled official tags
  and theme label candidates, and public message count (null if unavailable).
  No raw names, titles, usernames, greetings, personality, scenarios,
  Lorebook contents or unreviewed keywords.
* `intelligence/candidates.json.gz` and `intelligence/<prefix>.json.gz`:
  bounded all/official-tag/theme candidate samples using the existing FNV
  facet partition and relevant/recent/lesser-known pools. Recent uses
  native published or created date, never observation or message activity.
  Candidate themes are classification evidence, not confirmed native tags.

Only rows last recorded as public and source-attributed to approved public
sources, observed within 30 days of the export, are included. Takedown
suppression is applied again and no stale/hidden/deleted entries are
exported deliberately. This is not a native live-visibility guarantee or
complete catalog. Do not present archival observedAt as creation/edit time.
Native updatedAt may advance with message counters; the pilot does not
claim actual creator edits.

Files are bounded at 16 MiB uncompressed / 4 MiB compressed each; duplicate,
empty, failed or oversized staging does not publish a manifest. Existing
R2 publication is unchanged. A synthetic 100,000-record test produced
4,755,160 compressed metadata bytes and 5,841,667 bytes including candidate
indexes (31,212,361 uncompressed), in about 5 seconds in the test environment.
This is not a measurement of actual Archive data or guaranteed production
coverage. Real compressed size will be reported by the scheduled run.

## Proposed destinations / promotion gate

* `drachescript/spicychat-archive-data` — bounded public metadata snapshots.
* `drachescript/spicychat-archive-intelligence` — candidate indexes and
  eligible aggregate resources.

These repositories are not created by this workflow. Create them privately
first, review the audit output and coverage, then configure a narrowly
scoped cross-repository publisher. Prefer release assets for large snapshots,
not a perpetual history of compressed binaries. Publish a manifest only
after all assets pass checksums; retain limited generations, honor takedowns
and visibility changes, and avoid dual-write data as a permanent extra cost.
Public release needs explicit review of redistribution rights and content.
Never put publisher credentials into QoL.

QoL should continue using the native/Archive API fallback until a reviewed
release is actually published and verified. Once available, cache immutable
shards by manifest digest and load only needed ID partitions or bounded
candidate facets; do not download the complete catalog. Revalidate public
availability before showing recommendations; absence in this partial copy
does not mean deleted/private. Keep all preferences, reviews, chats and
personal ranking local; no telemetry or preference uploads.

No savings are claimed until traffic shifts from R2 to the reviewed copy.
The exporter itself has exactly zero additional R2 calls; the existing
statistics workflow still performs its usual guarded operations.
