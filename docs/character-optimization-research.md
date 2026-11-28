# Character optimization research (v1)

Stable consumer endpoint: https://spicychatarchive.drache.uk/data/character-optimization-guide.json

Schema: https://spicychatarchive.drache.uk/data/character-optimization-guide.schema.json

Larger report: https://spicychatarchive.drache.uk/data/character-optimization-research.json

The initial guide is explicitly awaiting-data. It contains manually authored synthetic examples and conservative advice, not measured corpus results. The workflow runs every eight hours and on explicit dispatch or research code changes. It uses the shared Archive writer lock, a fresh quota guard, a conservative 20,000-record upper bound and resumable shard checkpoints. No SpicyChat API requests. The guide is published only when aggregate evidence changes and passes validation. Failed runs leave the previous public guide intact.

## Consumer contract

Require schemaVersion=1 and contract=spicychat-character-optimization-guide-v1. guideVersion increases on successful evidence publication. Cache the last supported validated version. Treat unknown methods, fields and detection kinds as unsupported, never execute remote code. All recommendations are review-only. Null accuracy or savings means unknown, not zero. Native counts are recorded separately because their field scope and tokenizer are unknown. Reference tokenizer counts are exact only for the named encoding and the supplied text. Persona is guidance only, never a research input.

Dataset coverage counts stored object records, not the entire discovered ID index; catalog-only Rulebooks are separate. Active, archived, unknown and historical field samples are separate. Complete-pass means every prefix shard has been visited, not a synchronized snapshot. ETag changes cause shard recomputation; unchanged shards avoid object reads. Checkpoints contain aggregates, not creator text. No creator rankings or raw definitions are published. Historical and imported data are included only with conservative public provenance. Relationship comparisons use observed links only.

The larger report uses slash-delimited aggregate keys. Histogram labels are inclusive upper bounds (overflow is above 64000), counts and sums describe samples, and format detections can overlap. Benchmark absoluteError and signedError are sums, divided by n for MAE and mean bias; referenceTokens and characters support format comparisons. Unknown or missing fields are not zero-length samples. Language metadata is distinct from heuristic Unicode script classification. Lexical similarity is not semantic equivalence. No model behavior or quality measurements are claimed.

QoL and SCT can fetch the compact guide, validate it and perform all editor analysis locally. Never automatically change or publish a creation. Keep character identity, facts, relationships, negations, numerical conditions, placeholders, scope, user agency and intended roleplay behavior. Lorebook activation and Rulebook conditions must be reviewed separately from permanent character text.
