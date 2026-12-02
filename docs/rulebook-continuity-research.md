# Rulebook continuity research

## Scope and priorities

Research portable continuity systems rather than character-specific progression systems. First priority: persistent character/scene state, independent NPC behavior and player agency. Next: Text Meter reliability, character-specific knowledge and hidden identities, preventing circular dialogue. Then combined rules and instruction efficiency. Numerical relationship progression is low priority.

Phase 1 publishes `data/rulebook-continuity-research.json` from the existing complete public Rulebook catalog. Candidate selection uses public metadata, never popularity as a proxy for quality; unknown visibility leads are only leads, and explicitly private definitions are excluded. The report inspects at most 100 current-public saved explicitly shared definitions, with existing R2 guard and FIFO queue. It never downloads private definitions, uses undocumented endpoints, imports, edits, or sends chat messages. It publishes structural counts, exact repeated influence strings (counts only), text lengths, text-meter value exposure flags, and topic matches, not instruction text. Captured content is not independently proven complete. No changes to the normal archive crawler or creation definitions.

## Evidence contract

Three independent, revision-specific dimensions: schema validation against a named/versioned schema; native import and readback (record whether unresolved validation errors or repairs remain); native playtest with specified model, scenarios, expected results and repeatability. Unknown is the default; passing one dimension never implies another. Curated evidence in `data/rulebook-research-evidence.json` must be reviewed by a human and pinned to the canonical SHA-256 of the captured definition. Each dimension needs status (passed/failed), method, source, observedAt and scope. Only status and basis are published; do not store private transcripts, credentials or private definitions. Current file is empty: no unsupported reliability claim.

## Acquisition next steps

Use the documented native clone/export route for genuinely shared content or creator-supplied authorized exports, recording provenance and capture completeness. Public catalog visibility alone is insufficient. Do not infer a public definition endpoint from metadata. Confirm native UI/export availability before expanding acquisition. Official starter templates are a separate reference cohort, not independent community examples. Official docs: https://docs.spicychat.ai/product-guides/rulebooks/import-export-and-ai ; https://docs.spicychat.ai/product-guides/rulebooks/examples-to-clone ; https://docs.spicychat.ai/product-guides/rulebooks/meters ; https://docs.spicychat.ai/product-guides/rulebooks/influence-rules ; https://docs.spicychat.ai/product-guides/rulebooks/playtest-and-checks .

## Always-active hypothesis tests

Compare complementary Journal conditions (empty/not recorded versus recorded), a single full-range level, clock coverage, and core instructions outside a Rulebook as control. No architecture is declared always-active on the basis of structure. Check initialization, empty and nonempty Journal, no-event turns, regeneration/alternate replies, state edits and long-context behavior. Verify actual instruction injection, gaps, simultaneous duplicates, instruction budget, and contradictory outputs. Text Meter value exposure is separate from instruction injection. Test location changes, off-screen characters, names and aliases, correction, negation, ambiguous mentions, stale state, and hidden identity leaks. Use manual native Playtest or specifically authorized test environments only; no automated chat messages here.

The stable v2.3 baseline remains unchanged; experimental Text Meter evaluation and later stable adoption are separate decisions. Research reports may inform original design, never automatically alter or reimport user Rulebooks. More examples and repeatable runtime observations are required before recommendations.

## Phase 2: public profile review queue

The first 12 portable-title-prioritized leads now have a review status and next action. The portable-title heuristic is only a hint, not a verified architectural classification. Record an explicitly observed native public profile outcome in `profileObservations` in the existing evidence file, keyed by UUID, with the exact public sourceUrl, observedAt, and outcome (`shared-export-available`, `shared-preview-only`, `private-definition`, `profile-unavailable`). These receipts are discovery leads only and never authorize retrieval or override a current private catalog flag. No public profile content was verified by the web reader in the December 2 attempt; native access and authorized exports are needed. Do not store private content, credentials or whole profile HTML. Supply a shared JSON export and profile provenance through the existing reviewed public seed route; no automatic clone, import or publication.
