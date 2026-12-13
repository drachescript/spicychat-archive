# Full name catalog and Guides statistics

The full catalog is a single compressed JSON response at https://data.spicychatarchive.drache.uk/indexes/name-catalog.json, derived from the same in-memory name counts as the existing 64 shards. No additional source reads or bot-record scans. One extra public object PUT and size HEAD per successful optional publication, plus any existing usage-ledger flush or retries. The existing workflow also runs on relevant main pushes, so this change may trigger one normal name/tag statistics run; no additional workflow or manual dispatch.

The new optional output uses the existing fresh provider guard, reserves 10,000 Class A operations below the 900,000 target, checks other safety headroom, and skips if the decoded JSON exceeds 128 MiB. A skipped output does not replace the previous snapshot; consumers must check its own timestamp. An authorized takedown invalidates the full aggregate because it contains no individual IDs; the next guarded publication rebuilds from non-suppressed rows. Normal caching and exact cache invalidation limits still apply.

The catalog contains exact normalized names, display names and counts; no character IDs, descriptions, definitions, creator/account identifiers or private collection information. Its scope is the existing indexed last-known names, not every possible live bot. A count cannot identify AI authorship.

The statistics directory links existing aggregate resources and supporting methodology JSON. It does not fetch or duplicate the datasets, or promise complete population statistics where no such dataset exists. Per-resource provenance, timestamp and denominators remain authoritative.
