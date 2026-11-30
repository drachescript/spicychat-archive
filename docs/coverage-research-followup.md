# Coverage and research follow-up

The full bot-file inventory now counts actual stored object bytes from existing LIST responses. The byte total is complete only when the number of canonical objects with sizes equals the verified stored-file count; it excludes images, discovery shards, indexes and bucket metadata. No extra per-object HEAD calls, deletion, history pruning or recompression migration is performed. Avoid unchanged research state writes and retain existing immutable checkpoints.

Public count diagnostics distinguish matching tracked totals from mismatched snapshots and identify the source/date of the public count. A signed arithmetic difference is not a list of bots and does not establish present-day membership. Continue independent availability checks; do not classify absent listings as deleted.

## Native tokenizer calibration

Run `python scripts/tokenizer_calibration.py --output calibration.json` after installing requirements-research.txt. The synthetic probes cover plain text, whitespace, placeholders, structured formats, Unicode and emoji. They provide reference tokenizer counts and QoL estimates only. For native tests, record the exact field and model, baseline and edited native counts, placeholder substitutions, and the observation date. Until controlled native evidence or official documentation is available, native tokenizer and counting scope remain unconfirmed. No private user creations or chat records are required.

## Support-reported context behavior (November 30, 2026)

The project owner relayed an edited staff response: chat models can use different tokenizers; the creator counts all fields except title (specific name/tag and alternate-greeting treatment still to clarify); placeholders are counted before replacement in the creator and after replacement in chat. Chatbot and Persona content are added at the start of chat. Lorebooks and Rulebooks are added and removed as needed, with limited maximum token occupancy. This is staff-reported behavior, not independent instrumentation or confirmation of permanent retention.

Keep native creation counts, initial chatbot/Persona text, potential Lorebook/Rulebook text, and observed active allocations distinct. The latter allocations and remaining conversation capacity are unknown. Do not assume separate budgets, a specific activation unit, context ordering or fixed caps. Preserve core character behavior in the core definition when it must remain consistent; situational Rulebooks can reinforce it. Archived token_count fields remain scope-unknown and cannot be calibrated directly to the reported creator count without provenance. Existing aggregate token benchmarks are reference estimates; no research checkpoints are reset.
