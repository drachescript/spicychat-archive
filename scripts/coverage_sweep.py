"""Select bounded missing-file repair work from an actual R2 inventory.
Absence of a file never establishes SpicyChat deletion or visibility.
"""
import re
UUID = re.compile(r"^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$")

def select_missing(order, stored, excluded, cursor, limit, *, eligible=None):
    total = len(order)
    selected, positions = [], []
    if not total or limit <= 0:
        return selected, positions
    cursor %= total
    seen = set()
    for i in range(total):
        pos = (cursor+i) % total
        bot_id = order[pos]
        if (bot_id not in stored and bot_id not in excluded and bot_id not in seen and
                (eligible is None or bot_id in eligible) and UUID.fullmatch(bot_id)):
            seen.add(bot_id)
            selected.append(bot_id)
            positions.append((pos+1) % total)
            if len(selected) >= limit:
                break
    return selected, positions

def safe_budget(status, config):
    usage = status.get("usage") or {}
    guard = (config.get("storage") or {}).get("quota_guard") or {}
    if status.get("selectedMode") != "r2" or not status.get("r2ReadAllowed"):
        return 0
    if not all(type(usage.get(k)) is int and usage[k] >= 0 for k in ("classA", "classB", "storageBytes")):
        return 0
    # Conservative planning reserve for data writes, index updates, inventory,
    # other scheduled work and delayed provider metrics. Existing hard limits
    # and rate limiting still apply in the crawler.
    a = max(0, int(guard.get("class_a_pause") or 950000)-usage["classA"]-25000)
    b = max(0, int(guard.get("class_b_pause") or 6000000)-usage["classB"]-50000)
    storage = max(0, int(guard.get("storage_pause_bytes") or 9400000000)-usage["storageBytes"]-100000000)
    return min(50000, a//8, b//5, storage//20000)

def valid_breakdown(report):
    data = report.get("availabilityBreakdown")
    if not isinstance(data, dict) or data.get("source") != "saved-authoritative-unavailable-index":
        return False
    keys = ("observedMissingConfirmedUnavailable", "observedMissingNotConfirmedUnavailable",
            "indexedMissingConfirmedUnavailable", "indexedMissingNotConfirmedUnavailable",
            "observedStoredConfirmedUnavailable")
    if set(data) != {"source", *keys} or not all(type(data.get(k)) is int and data[k] >= 0 for k in keys):
        return False
    return (data[keys[0]] + data[keys[1]] == report.get("observedWithoutStoredFile")
            and data[keys[2]] + data[keys[3]] == report.get("indexedWithoutStoredFile")
            and data[keys[4]] <= report["storedBotFileIds"])
