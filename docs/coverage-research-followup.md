# Coverage and research follow-up

The full bot-file inventory now counts actual stored object bytes from existing LIST responses. The byte total is complete only when the number of canonical objects with sizes equals the verified stored-file count; it excludes images, discovery shards, indexes and bucket metadata. No extra per-object HEAD calls, deletion, history pruning or recompression migration is performed. Avoid unchanged research state writes and retain existing immutable checkpoints.

Public count diagnostics distinguish matching tracked totals from mismatched snapshots and identify the source/date of the public count. A signed arithmetic difference is not a list of bots and does not establish present-day membership. Continue independent availability checks; do not classify absent listings as deleted.

## Native tokenizer calibration

Run `python scripts/tokenizer_calibration.py --output calibration.json` after installing requirements-research.txt. The synthetic probes cover plain text, whitespace, placeholders, structured formats, Unicode and emoji. They provide reference tokenizer counts and QoL estimates only. For native tests, record the exact field and model, baseline and edited native counts, placeholder substitutions, and the observation date. Until controlled native evidence or official documentation is available, native tokenizer and counting scope remain unconfirmed. No private user creations or chat records are required.
