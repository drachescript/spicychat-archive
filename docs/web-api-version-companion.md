# Final API version research companion v1

Approved December 8, 2026. Permanent markers: contract `spicychat-api-version-research-companion-v1`, schemaVersion integer 1, contractStatus `finalized`. Finalized describes the wire contract, not permission to publish any individual report. Only these two string markers change from the approved draft. See [the compatibility review](web-api-version-companion-draft.md) for evidence and the reviewed semantics.

Inspector may activate the explicitly manually initiated download, using the exact compact UTF-8 serialization and inclusive 262144-byte limit. Archive's final validator rejects draft markers, duplicate JSON keys, nonfinite values, extra fields, and invalid aggregate equations using the same reviewed research validator. Existing draft tests and legacy API observations v1 remain unchanged.

Local verification:
    python scripts/web_api_version_companion.py validate MANIFEST.json

Only after review of source, scope, provenance, aggregate privacy and publication suitability:
    python scripts/web_api_version_companion.py reviewed-import MANIFEST.json /path/to/history-checkout/catalog.json --approve-public-metadata

The command prepares a local atomic catalog update, not a commit, push, automatic upload or public release. The owner/reviewer must separately review and publish the history-branch diff, against its current head. Keep overlapping samples separate; do not add them as traffic counts or average percentiles. Exact document repeats are idempotent. The dedicated apiVersionResearchCompanions collection is separate from apiVersionObservations and frontend versions; catalog schemaVersion remains 1. Existing watchers preserve independent catalog fields. No change to December 7 producerVersion null or previous v1 records. No additional native traffic, generations, polling, R2 operations or automatic publication. The Web Version History page displays the optional collection separately, with a single selected report, explicit coverage denominators, version intervals, request/API pair counts, per-version and per-transport timing and HTTP status distributions. No cross-report pooling, deployment inference or browser/profile attestation. Unknown producers and missing timing samples stay unknown; the empty collection is displayed as no published reviewed evidence.

Tests convert all 21 approved aggregate fixtures to final markers, verify v1 and draft isolation, explicit approval, null provenance, exact-repeat behavior, bounds, JSON parsing and history capacity. Inspector reports its own download integration tests passed; Archive did not independently inspect the new UI integration source in this message.
