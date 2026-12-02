# Storage layout investigation

The current immutable discovery shards are written before locator journals and
discovery-order checkpoints. A standalone materialized record takes precedence
at read time, but no retirement of its original shard member occurs.

Run the **Audit Archive storage layout** workflow for a complete bounded R2 LIST
byte/object inventory by category and a locator overlap report. It checks all
listed locator index files and up to 128 pending locator journals, and samples up
to 12 actual shard bodies per overlap category with up to four standalone
record comparisons per shard. Only aggregate evidence is emitted; no IDs,
object keys, or record text are published. The report excludes provider metadata
overhead. The shared writer queue and fresh quota guard remain in effect.

A shard whose referenced IDs all have standalone files is only a candidate for
further review. Actual shard membership may differ from locator membership;
a standalone file may not preserve every original observation, field or source
snapshot. No deletion, pointer rewrite, history trimming, or recompression is
authorized by this audit.

Before proposing cleanup, reconcile complete shard payload membership with
standalone records and durable locators/journals, verify every historical
observation is preserved or independently backed up, account for public reader
caching and crash recovery, and require a separate reversible migration plan.
No candidate byte count is treated as verified reclaimable storage.

## Evidence improvements

The audit separates fingerprint and discovery-order metadata where recognized, reports locator conflicts and missing targets with/without standalone files, and distinguishes exact record equality from conservative recursive structural containment. Ordered lists must match completely. A fully compared shard is counted only when all payload members have standalone files and every member fits the sample comparison limit. These measurements are diagnostic, not a deletion plan; no reclaimable byte total is asserted. Invalid listing metadata fails closed with a category-specific error without logging object keys.

## Links-only media policy and additional storage research

New binary media uploads are disabled in crawler configuration and at the R2 write boundary. The site prefers original recorded image URLs; legacy archive references remain in historical JSON but are not used as active image URLs. An original URL can expire or become unavailable, particularly for deleted bots. The media key-shape inventory measures the exact content-addressed and unrecognized binary objects under the configured media prefix without deletion. Do not remove existing media until the owner accepts that upstream failures cannot be recovered from those copies and the scope is verified. The audit now samples JSON compression levels for Lorebooks, derived indexes, rankings, locators and research checkpoints, reports exact repeated Lorebook snapshots, and checks same-path historical values in overlapping bot records. None of these metrics establish safe deletion or full historical equivalence. No archive data is rewritten by this audit.

## Reversible snapshot experiment (December 2)

Expanded shard sampling to 20 per group and eight standalone comparisons per shard; sampled up to 24 Lorebook objects. The in-memory snapshot table deduplicates exact canonical snapshot values while preserving every version's metadata, order, and repeated observation. It reconstructs the complete original record and checks canonical equality before reporting gzip-6 size comparisons, including growth. This is a research encoding only: existing readers are unchanged and no live records or discovery shards are rewritten. A reader migration and full roundtrip validation would be required before any production use.
