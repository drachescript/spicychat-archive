# SCT Creation Assistant — Archive integration v1

## Responsibilities and existing functionality

Archive owns static public research and original planning templates. SCT owns local prompt interpretation, preferences, display, editable drafts, permissions, and collaboration. No hosted model, paid API, image generation, or automatic text generation. QoL continues to use the existing optimization guide.

Existing Archive public search uses Typesense public-character metadata; its base filter excludes META and nonpublic results. Rich-field search and historical search are NOT assistant inputs. Recovery Lab has offline draft/expansion patterns, but it uses evidence and can reconstruct a particular character, so its output must never be used as inspiration content. Its local-only review UX is reusable. Archive for Dummies remains a recovery guide; existing tag statistics and token optimization research are reused here. No independent bot-idea corpus was found in the inspected Archive routes.

## Fetch and cache

Start with https://spicychatarchive.drache.uk/data/creation-assistant/manifest.json . Require schemaVersion=1 and contract=spicychat-creation-assistant-v1. Fetch only recognized resources by fixed HTTPS URL and enforce each byte cap; validate JSON contracts and keep the last known-good compatible version. Cache for six hours, allow stale data for seven days with a timestamp/notice, then omit stale evidence. Conditional requests where supported. Treat optional resources as independent failures; original templates can work without research or tags. Never fetch the full research report in the interactive assistant. The schema is at data/creation-assistant/schema.json relative to Archive's site.

Resources:
- templates.json: original English planning outlines; no existing creator text.
- research-summary.json: compact projection of existing guide/report, with sample sizes, coverage, format frequencies, field distributions, completeness, entry/keyword distributions, meter data where eligible, and language estimator benchmarks.
- Existing character-optimization-guide.json: recommendations, synthetic examples, format detection, known-tokenizer comparisons, risks and limitations.
- Existing data/tags.json and rulebook-tags.json: native vocabulary snapshots; archivedOnlyTags excluded, SCT should also verify the current native picker.
- Existing tag overview: aggregate top tags/pairs with taggedBots denominator and source date. It combines last-known indexed public metadata, not a current-public-only census. No per-creator lookup is needed.
- assets/creation-assistant.mjs: reference local matching implementation. Vendor/review source in SCT; do not execute fetched code dynamically.

## Local request/response contract

Input: {creationType:"chatbot"|"lorebook"|"rulebook"|"groupChat", query?:string, include?:string[], exclude?:string[], limit?:number, language?:string}. Bounds: 500 query characters, 20 items per include/exclude, 12 results. Normalize case and Unicode; match phrase/word boundaries, score explicit preferences higher, and apply explicit exclusions first. The reference matcher supports simple negation of known vocabulary phrases (longest match first) and checks explicit exclusions against all returned template suggestion fields. SCT must not imply semantic understanding; complex exclusions still belong in explicit filters. Explicit filters are authoritative; no matched terms means browse-only. Language research is not evidence that English templates understand other languages. Pass an explicitly chosen language code and optional research summary to the local matcher for a languageGuidance result; the result is reference-tokenizer evidence only, or not-measured. No language guessing from private prompts or remote requests.

Example input:
```json
{"creationType":"chatbot","query":"quiet patient scholar in a fantasy world","include":["Fantasy"],"exclude":["Horror"],"limit":2}
```

Example response excerpt (remaining outline fields omitted):
```json
{"schemaVersion":1,"creationType":"chatbot","matchMode":"lexical-match","inspirationOnly":true,"generatedContent":false,"results":[{"templateId":"quiet-guide","title":"Reserved guide","provenance":"original-template","confidence":"editorial","matchedTerms":["fantasy","quiet","patient","scholar"]}],"tagRecommendations":[{"tag":"Fantasy","reason":"selected-preference"}],"observedTagPairs":[]}
```
Actual response can contain additional matching terms, outline steps, relevant traits, settings, themes, scenario hooks, structural suggestions, and bounded observed pairs if the tag overview is available. Scores are relevance heuristics, not quality ratings or probabilities. Templates are original prompts for planning, not prewritten character definitions.

## Evidence semantics

Use active cohorts for creation guidance by default. Archived/history cohorts are aggregate research only, not examples or content to copy. Field samples count available nonempty text, not full creations; combinedAvailableFields does not establish native context length. Histogram boundaries are inclusive upper limits; overflow is >64000. Formats overlap; sample counts are descriptive, not a quality comparison. Language benchmarks use explicitly reported language and a minimum of 20 samples; unknown language is not English. Native token scope remains unknown. Rulebook catalog-only metadata is separate from accessible shared definition samples; meter distributions are suppressed below 20 shared definitions. Rulebook meter combinations are currently not measured: template combinations are editorial. Group Chats are not measured: public bot filter excludes META and multi-character chatbot metadata is not Group Chat evidence. No fabricated Group Chat corpus, native token calibration or popularity-quality score.

## Privacy and UX

Never send a prompt, draft, private workspace ID, account ID, conversation, or selected project to Archive. No remote query endpoint is needed: bounded queries run locally on cached JSON. The public browse links are static and optional, user-clicked only; do not append draft text or automatically fetch individual records. Do not retrieve hidden, deleted, or historical definitions for creation assistance. Render results as suggestions separately from the editor. Insertion of selected original template components requires explicit user action and review, and never publishes. SCT should preserve native field limits, ownership, and collaboration permissions. No automatic copy of another creator's greeting, personality, Lorebook entry or Rulebook. No model/provider configuration needed.

## Updates

The summary is generated by scripts/project_creation_assistant.mjs using the already-published guide and larger report. Matching snapshot dates and coverage are required. The projection is a closed vocabulary of numeric aggregate fields, not a second research dataset. It is rebuilt after successful research publication or relevant code/data pushes; validation failure leaves the previous summary untouched. Tag data retains its own publishing schedule. Templates are editorial and versioned independently. The first release has 20 templates across four creation types. Dataset version 2 adds known-phrase exclusions, explicit language evidence and schema validation before publication. Unknown or unavailable data must remain null/clearly unavailable.

## Consumer acceptance checks

Use the manifest, templates and research summary with a Draft 2020-12 JSON Schema validator and enforce resource byte limits separately. The reference matcher is source for review and vendoring; it is not a remotely executed script. Unknown dataset versions should fall back to the last supported version. The matcher takes (request, templates, vocabulary, optionalTagOverview, optionalResearchSummary). Native Group Chat tags must be confirmed against the SCT picker; chatbot vocabulary is only a candidate source.

## Additional coverage and research semantics

The full-file inventory can include an availabilityBreakdown based on exact membership in the saved confirmed-unavailable index, not the live public count. Remaining IDs are verification candidates, not proof of recoverability. Search-only metadata is retained. The Lorebook lexical activation sample is a separate bounded sample of distinct attached active books already read during relationship analysis (at most 200 relationship observations, 200 entries/book, 20 keywords/entry). It estimates simultaneous entry cost for an identical normalized keyword; it does not model native matching, context windows, activation priorities, overhead, or actual chat messages. Sample sizes and truncation are explicit. No text, keyword values or IDs are published. No existing corpus checkpoint is invalidated; native tokenizer calibration remains unknown.

## November 30 research and coverage follow-up

The activation sample now selects up to 384 distinct currently indexed public Lorebooks by a stable salted ID hash (not popularity or attachment evidence). It rechecks each saved record's public status and uses at most 200 entries and 20 keywords per entry. Report the eligible population, selected, unreadable, entry-bearing and truncated counts; no raw identifiers or keywords are exported. This is still a bounded lexical what-if, not native runtime cost. The original attachment-overlap research stays separate. Core research checkpoints remain intact; batches are capped at 30,000 records and scheduled every six hours, with fresh quota reserves and existing six read workers. Coverage maintenance has a single daily automatic batch capped at 20,000 checks, a 12-hour cooldown and a fresh verified inventory threshold of 5,000 candidates; explicit campaigns retain six sequential batches. No quota override.
