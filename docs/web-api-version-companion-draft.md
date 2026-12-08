
# Inspector expanded API evidence: local draft validator

The exact v0.1.28 Chrome runtime ZIP and Markdown proposal were reviewed on December 8. The existing diagnostic-api-versions.js Git blob hash matches v0.1.27 (ba427b7bcd6f5659720eeba35aeb140324f46b02). This is a local, strict validator for the proposal-only format; it has no import or publication path.

Run: python scripts/web_api_version_companion_draft.py MANIFEST.json

The independent Archive synthetic tests cover empty/nonempty samples, identity equations, producer coverage, pairs, bounds, transport partitions, nonfinite JSON, duplicate keys, and the reproduced v0.1.28 rounding defect. The separate official synthetic fixture/test package is not in the Chrome release ZIP and must still be reviewed. No official nine-scenario result is claimed.

Blocking defect: the runtime rounds median to 0.001 ms but leaves minimum, nearest-rank percentiles and maximum unrounded. For a single synthetic duration of 1.23456 ms, median is 1.235 and all other statistics 1.23456, violating the proposal's monotonicity and bounds. Request consistent rounding for all statistics (or an explicitly revised precision policy) plus sub-millisecond regression cases. Strict draft validation intentionally rejects this result. The finalized wire contract remains unapproved.

Only aggregate values are accepted; exact fields, fixed policy strings, finite numeric bounds, response/accounting partitions and version/pair marginals are checked. The validator cannot independently verify source identity, raw input deduplication or percentile calculation from aggregate-only documents. No new native traffic, R2 work or historical data changes.
