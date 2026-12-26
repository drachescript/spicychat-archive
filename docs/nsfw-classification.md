# Independent NSFW classification (v1)

Native `is_nsfw` and `avatar_is_nsfw` are nullable independent booleans. `publicNsfwTag` is derived only from an observed tag array; empty arrays are valid observations. No tag is inserted or removed. `classificationVersion: 1` marks new index semantics; old `isNsfw` values combined avatar and content and must not be interpreted as effective flags.

`classificationEvidence` retains source and observation time. A later incomplete observation does not erase a known value. Evidence is historical, not live verification; missing dates are unknown. Raw snapshots are unchanged except newly collected moderation `reportsType` is omitted by the bot cleaner. Existing records are not rewritten solely for this migration.

Public reference and QoL bulk metadata expose `metadata.is_nsfw`, `metadata.avatar_is_nsfw`, `metadata.publicNsfwTag` using observation envelopes. Expanded candidates accept `effectiveNsfw=true|false|unknown`; old candidate rows are unknown. Strict SFW requires explicit false, and consumers should use native fallback for missing or stale evidence. Content classification does not constrain private generation.

Tag statistics retain their existing meaning; the additive `nsfwClassification` section counts independent flags and combinations with an explicit denominator. Daily publications retain observed aggregate history, not retroactive estimates. Coverage increases through existing refresh and index rebuild paths; no full native rescan is required.

Kloe: effective true, avatar false, public tag absent. Attached lorebook classification is independent; no causal inference.

### Progressive migration and transition statistics

Projection version 5 restarts the existing quota-guarded creator-index backfill, including eligible deleted records, without rewriting raw records. Historical transition counters include only explicit known-to-known changes in retained field history, deduplicate identical dated transitions, and report the number of rows with retained history. These are observation transitions, not creator edits or a complete change ledger. Public candidate filters require the matching manifest capability. Additional website classification filters on live Typesense results operate on the loaded page; catalog-wide totals for those filters are not inferred.
