"""Select bounded missing-file repair work from an actual R2 inventory.
Absence of a file never establishes SpicyChat deletion or visibility.
"""
import re
from datetime import datetime, timezone, timedelta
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

def safe_budget(status, config, *, automatic=False, now=None):
    from quota_maintenance import active, recovery_budget
    now=now or datetime.now(timezone.utc)
    if active(config,now):
        return recovery_budget(config,status,now) if automatic else 0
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

def automatic_coverage_decision(audit, last_run_at, now, *, min_candidates=5000):
    """Fail closed for stale/invalid coverage. No public-count arithmetic."""
    if not isinstance(audit,dict) or audit.get("complete") is not True or audit.get("readOnly") is not True or not valid_breakdown(audit):
        return False, "missing or invalid verified coverage"
    def stamp(value):
        try:
            d=datetime.fromisoformat(str(value).replace("Z","+00:00"))
            return d if d.tzinfo else None
        except (TypeError,ValueError):
            return None
    checked=stamp(audit.get("generatedAt"))
    if checked is None or not timedelta(0)<=now-checked<=timedelta(hours=48):
        return False,"verified coverage is stale"
    if audit["availabilityBreakdown"]["observedMissingNotConfirmedUnavailable"]<min_candidates:
        return False,f"fewer than {min_candidates:,} remaining candidates"
    last=stamp(last_run_at)
    if last_run_at and (last is None or now-last<timedelta(hours=12)):
        return False,"coverage cooldown"
    return True,"coverage candidates and cooldown allow a bounded batch"


def small_audit_candidates(audit, known, excluded, attempted, now, limit=10):
    """Reuse saved bounded examples, never list the bucket for a tiny gap.
    Only complete verified audits with <=100 gaps are eligible. The examples
    need not cover every missing ID, and are not proof that it is still absent.
    """
    if not isinstance(audit,dict) or audit.get("complete") is not True or audit.get("readOnly") is not True:
        return []
    try:
        if not valid_breakdown(audit):return []
        at=datetime.fromisoformat(audit["generatedAt"].replace("Z","+00:00"))
        if at.tzinfo is None or not timedelta(0)<=now-at<=timedelta(days=7):return []
        n=audit["observedWithoutStoredFile"]
        if type(n) is not int or not 0<n<=100:return []
    except (KeyError,ValueError,TypeError,AttributeError):return []
    examples=audit.get("observedWithoutStoredFileExamples")
    if not isinstance(examples,list) or len(examples)>100:return []
    return [x for x in dict.fromkeys(x for x in examples if isinstance(x,str) and UUID.fullmatch(x))
            if x in known and x not in excluded and x not in attempted][:max(0,min(10,limit))]
