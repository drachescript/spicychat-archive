"""Local, provisional Lorebook activation estimates; no native requests."""
from collections import Counter
from datetime import datetime
import unicodedata

ORIGINS = ("persona", "chatbot")
ACTIVATION_FIELDS = ("activationDuration", "activation_duration", "duration",
                     "activationWindow", "activation_window", "enabled",
                     "caseSensitive", "case_sensitive", "matchWholeWords",
                     "match_whole_words", "wildcard", "useRegex", "use_regex")
ENTRY_IDS = ("id", "entry_id", "entryId")
CREATED = ("createdAt", "created_at")
UPDATED = ("updatedAt", "updated_at")


def identity(row, fields=ENTRY_IDS):
    values = {row[k] for k in fields if isinstance(row.get(k), str) and row[k].strip()}
    return next(iter(values)) if len(values) == 1 else None


def native_value(row, fields):
    values = [row[k] for k in fields if row.get(k) is not None]
    return values[0] if values and all(type(v) is type(values[0]) and v == values[0] for v in values) else None


def timestamp_key(value):
    # Do not guess units of numeric timestamps or timezone of naive dates.
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed if parsed.tzinfo is not None else None
    except ValueError:
        return None


def keywords(row):
    raw = row.get("keywords")
    if isinstance(raw, str):
        raw = raw.split(",")
    return {unicodedata.normalize("NFKC", x).strip().casefold()
            for x in raw if isinstance(x, str) and x.strip()} if isinstance(raw, list) else set()


def exact_keyword_candidates(attachments, triggers, count_tokens):
    """Lexical what-if only. Caller supplies matched trigger terms and token counter.
    For wildcard, duration, placeholders or native traces use already matched rows
    directly with combined_estimate instead of this helper.
    """
    keys = keywords({"keywords": list(triggers)})
    result = []
    for attachment in attachments:
        entries = []
        for row in attachment["entries"]:
            if keywords(row) & keys:
                content = row.get("content")
                if isinstance(content, str):
                    entries.append({**row, "estimatedTokens": count_tokens(content)})
        result.append({**attachment, "entries": entries})
    return result


def combined_estimate(attachments, *, budget=None, separator_overhead=None,
                      precedence="unknown", overflow_policy="stop", identity_dedup=True):
    """Estimate from already matched/active entry candidates, not native selection.
    Budget and total separator overhead are caller-supplied scenario parameters.
    Missing native identity is never inferred from content, timestamps or position.
    """
    if type(identity_dedup) is not bool:
        raise ValueError("Invalid identity deduplication scenario")
    if precedence not in ("unknown", "older-first", "newer-first"):
        raise ValueError("Unknown precedence scenario")
    if overflow_policy not in ("stop", "skip"):
        raise ValueError("Unknown overflow scenario")
    for value in (budget, separator_overhead):
        if value is not None and (type(value) is not int or value < 0):
            raise ValueError("Invalid scenario token amount")
    merged = []
    by_id = {}
    duplicates = 0
    for attachment in attachments:
        origin = attachment["origin"]
        if origin not in ORIGINS:
            raise ValueError("Unknown attachment origin")
        book = attachment.get("lorebookId")
        for row in attachment["entries"]:
            n = row["estimatedTokens"]
            if type(n) is not int or n < 0:
                raise ValueError("Invalid estimated token count")
            entry = identity(row)
            # Unreliable editor/local fallback IDs are not native identity evidence.
            reliable = attachment.get("identityReliable", True) is True and row.get("identityReliable", True) is True
            key = (book, entry) if reliable and isinstance(book, str) and book.strip() and entry else None
            created = native_value(row, CREATED)
            if identity_dedup and key is not None and key in by_id:
                item = by_id[key]
                if item["tokens"] != n or (item["created"] is not None and created is not None and item["created"] != created):
                    raise ValueError("Conflicting observations for same entry identity")
                # Same token length is not enough to reconcile different content.
                content = row.get("content")
                if item["content"] is not None and content is not None and item["content"] != content:
                    raise ValueError("Conflicting content for same entry identity")
                if item["created"] is None:
                    item["created"] = created
                if item["content"] is None:
                    item["content"] = content
                item["origins"].add(origin)
                duplicates += 1
                continue
            item = {"identity": key, "tokens": n, "created": created,
                    "content": row.get("content"), "origins": {origin}}
            merged.append(item)
            if key is not None:
                by_id[key] = item

    def contribution(items):
        totals = {"personaOnly": 0, "chatbotOnly": 0, "bothOrigins": 0}
        for item in items:
            source = "bothOrigins" if len(item["origins"]) == 2 else next(iter(item["origins"])) + "Only"
            totals[source] += item["tokens"]
        return totals

    payload = sum(item["tokens"] for item in merged)
    estimated_total = payload + separator_overhead if separator_overhead is not None else None
    capacity = None if budget is None else max(0, budget - (separator_overhead or 0))
    selected = None
    selection = "budget-not-supplied"
    if capacity is not None:
        if separator_overhead is not None and separator_overhead > budget:
            selection = "assumed-overhead-exceeds-budget"
        elif payload <= capacity:
            selected = merged
            selection = "fits-assumed-overhead" if separator_overhead is not None else "payload-fits-overhead-unknown"
        elif precedence == "unknown":
            selection = "overflow-precedence-unknown"
        else:
            stamps = [timestamp_key(item["created"]) for item in merged]
            if any(t is None for t in stamps) or len(set(stamps)) != len(stamps):
                selection = "overflow-incomparable-or-tied-creation-times"
            else:
                ordered = sorted(zip(stamps, merged), key=lambda pair: pair[0], reverse=precedence == "newer-first")
                selected = []
                remaining = capacity
                for _, item in ordered:
                    if item["tokens"] <= remaining:
                        selected.append(item)
                        remaining -= item["tokens"]
                    elif overflow_policy == "stop":
                        break
                selection = "provisional-" + precedence + "-" + overflow_policy
    return {"status": "provisional-estimate", "nativeVerifiedTokens": None,
            "budget": budget, "separatorOverhead": separator_overhead,
            "matchedEntries": len(merged), "identityDuplicatesRemoved": duplicates,
            "entriesWithoutIdentity": sum(x["identity"] is None for x in merged),
            "entryPayloadTokens": payload, "estimatedTotalTokens": estimated_total,
            "originPayloadTokens": contribution(merged),
            "overflowLowerBound": None if budget is None else max(0, payload - budget),
            "selectionStatus": selection, "selectedEntries": None if selected is None else len(selected),
            "selectedPayloadTokens": None if selected is None else sum(x["tokens"] for x in selected),
            "selectedOriginPayloadTokens": None if selected is None else contribution(selected),
            "precedence": precedence, "overflowPolicy": overflow_policy,
            "identityDeduplicationAssumed": identity_dedup}


def metadata_sample(record):
    """Aggregate only, bounded to 200 current entries and ten stored versions.
    No new reads, identifiers, timestamps, keywords or content in output.
    """
    counts = Counter()
    detail = record.get("detail") or {}
    if not isinstance(detail, dict):
        return counts
    def visible(row):
        return isinstance(row, dict) and str(row.get("visibility") or "").lower() not in ("private", "unlisted", "restricted")
    def read(snapshot, current=False):
        entries = snapshot.get("entries")
        if not isinstance(entries, list):
            return {}, None
        rows = [r for r in entries[:200] if visible(r)]
        if current:
            counts["books"] += 1
            counts["entries"] += len(rows)
            counts["truncatedBooks"] += int(len(entries) > 200)
            counts["booksWithObservedOrder"] += int(isinstance(snapshot.get("archiveEntryOrder"), dict))
            for row in rows:
                counts["entriesWithIdentity"] += int(identity(row) is not None)
                for label, fields in (("Creation", CREATED), ("Modification", UPDATED)):
                    value = native_value(row, fields)
                    counts["entriesWithNative"+label+"Time"] += int(value is not None)
                    counts["entriesWithComparable"+label+"Time"] += int(timestamp_key(value) is not None)
                counts["entriesWithPriority"] += int(row.get("sortPriority") is not None or row.get("priority") is not None)
                counts["entriesWithActivationField"] += int(any(k in row for k in ACTIVATION_FIELDS))
        by_id = {}
        duplicate = set()
        for row in rows:
            ident = identity(row)
            if ident is None:
                continue
            if ident in by_id:
                duplicate.add(ident)
            by_id[ident] = row
        for ident in duplicate:
            by_id.pop(ident, None)
        order = snapshot.get("archiveEntryOrder")
        observed = None
        if (isinstance(order, dict) and order.get("source") == "public-entry-search-returned-hits"
                and len(entries) <= 200 and len(by_id) == len(entries)):
            pos = order.get("positions")
            if isinstance(pos, list) and all(type(x) is int for x in pos) and sorted(pos) == list(range(len(entries))):
                observed = tuple(identity(entries[i]) for i in sorted(range(len(entries)), key=lambda i: pos[i]))
        return by_id, observed
    read(detail, True)
    # Order-only transitions are stored in compact history, not full new snapshots.
    for event in (record.get("history") or [])[-10:]:
        if isinstance(event, dict) and event.get("field") == "archiveEntryOrder" and event.get("orderOnly") is True:
            counts["historicalOrderOnlyEvents"] += 1
    previous = None
    for version in (record.get("versions") or [])[-10:]:
        if not isinstance(version, dict) or not str(version.get("source") or "").startswith("typesense:lorebooks_public"):
            previous = None
            continue
        snap = version.get("snapshot")
        if not visible(snap):
            previous = None
            continue
        rows, order = read(snap)
        if previous is not None:
            old, old_order = previous
            for ident in old.keys() & rows.keys():
                counts["historicalSameIdentityComparisons"] += 1
                if isinstance(old[ident].get("content"), str) and isinstance(rows[ident].get("content"), str):
                    counts["historicalSameIdentityContentPairs"] += 1
                    counts["historicalSameIdentityContentChanges"] += int(old[ident]["content"] != rows[ident]["content"])
                for label, fields in (("Creation", CREATED), ("Modification", UPDATED)):
                    a, b = native_value(old[ident], fields), native_value(rows[ident], fields)
                    if a is not None and b is not None:
                        counts["historicalComparable"+label+"Pairs"] += 1
                        counts["historicalChanged"+label+"Values"] += int(a != b)
            if old_order is not None and order is not None and set(old_order) == set(order):
                counts["historicalComparableObservedOrders"] += 1
                counts["historicalChangedObservedOrders"] += int(old_order != order)
        previous = rows, order
    return counts


def evidence():
    return {
        "source": "Kevin Karl, technical findings supplied by project owner",
        "reported": ["simultaneous Persona and Chatbot Lorebook activation",
                     "same keyword matching, wildcard, placeholder and duration mechanics"],
        "provisional": ["shared token allocation", "creation-order precedence",
                        "source-identifying separators", "same Lorebook/entry identity activates once"],
        "unknown": ["older/newer precedence direction", "global or per-book ordering",
                    "edit/import/replacement effects", "ties and overflow selection",
                    "exact allocation and separator formatting/token cost"],
        "estimateContract": {"mode": "combined-provisional", "nativeVerifiedTokens": None,
                             "sharedBudgetDefault": None, "separatorOverheadDefault": None,
                             "precedenceDefault": "unknown", "identityDeduplicationDefault": "provisional-enabled-configurable", "deduplicateBy": ["lorebookId", "entryId"],
                             "originBuckets": ["personaOnly", "chatbotOnly", "bothOrigins"],
                             "independentIdenticalTextDeduplicated": False},
        "privacy": "Public Archive only; no private Persona data or associations; local scenario inputs are not collected."
    }
