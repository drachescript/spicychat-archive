"""Temporary maintenance and conservative Class A pacing; hard guard is authoritative."""
from datetime import datetime, timezone, timedelta
from pathlib import Path
import json
import os

ROOT=Path(__file__).resolve().parents[1]

def stamp(value):
    d=datetime.fromisoformat(value.replace("Z","+00:00"))
    if d.tzinfo is None:raise ValueError("timezone required")
    return d

def maxout_window(config, now=None):
    """Configured billing boundary, not proof of the provider's exact reset time."""
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    try:
        storage = config["storage"]
        policy = storage["monthly_maxout"]
        day = int(storage["quota_guard"]["billing_cycle_day"])
        lead = int(policy["lead_hours"])
        if policy["enabled"] is not True or not 1 <= day <= 28 or not 5 <= lead <= 168:
            return None
        end = now.replace(day=day, hour=0, minute=0, second=0, microsecond=0)
        if now >= end:
            end = (end.replace(day=28) + timedelta(days=4)).replace(day=day)
        if not end - timedelta(hours=lead) <= now < end:
            return None
        start = (end.replace(day=1) - timedelta(days=1)).replace(day=day)
        return {**policy, "until": end.isoformat().replace("+00:00", "Z"),
                "class_a_pacing": {**policy["class_a_pacing"],
                                   "month_start": start.isoformat().replace("+00:00", "Z")}}
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
        return None

def maxout_extra(config, now=None):
    now = now or datetime.now(timezone.utc)
    window = maxout_window(config, now)
    # One-cycle opt-in to earlier extra slots. The configured expiry and
    # fresh matching provider counters remain mandatory.
    if window is None:
        early=(config.get("storage") or {}).get("maintenance_window")
        if isinstance(early,dict) and early.get("extra_rolling_enabled") is True:
            window=early
    try:
        stop = int(window["extra_stop_hours"])
        return 4 <= stop <= 24 and now < stamp(window["until"]) - timedelta(hours=stop)
    except (KeyError, TypeError, ValueError, AttributeError):
        return False

def effective_policy(config, now):
    return maxout_window(config, now) or (config.get("storage") or {}).get("maintenance_window")

def active(config, now=None):
    now=now or datetime.now(timezone.utc)
    policy=effective_policy(config,now)
    if not policy:return False
    try:
        return (now or datetime.now(timezone.utc))<stamp(policy["until"])
    except (TypeError,ValueError,KeyError,AttributeError):
        return True

def fresh_status():
    # Only a workflow explicitly passing its just-checked guard output may
    # authorize the higher budgets. Manual/local invocations stay conservative.
    path=os.environ.get("SPICYCHAT_ARCHIVE_MAINTENANCE_STATUS")
    if not path:return None
    try:return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError,ValueError,TypeError):return None

def paced_room(config,status,now):
    """Shared planning envelope; require a fresh matching provider report."""
    try:
        storage=config["storage"]; policy=effective_policy(config,now); p=policy["class_a_pacing"]
        end=stamp(policy["until"])
        checked=stamp(status["checkedAt"])
        if not now<end or not timedelta(0)<=now-checked<=timedelta(hours=2):return 0
        if status["monthStart"]!=p["month_start"] or status["selectedMode"]!="r2" or status["r2ReadAllowed"] is not True or status.get("reasonCodes"):return 0
        usage=status["usage"]
        a,b,stored=(usage[k] for k in ("classA","classB","storageBytes"))
        if any(type(x) is not int or x<0 for x in (a,b,stored)):return 0
        guard=storage["quota_guard"]
        pause=guard["class_a_pause"]
        if b>=guard["class_b_pause"]-50000 or stored>=guard["storage_pause_bytes"]-100000000:return 0
        # Plan against remaining hard-limit headroom, not a calendar trajectory.
        return max(0,min(p["max_planned_ops_per_run"],pause-a-guard["class_a_reserve_per_run"]))
    except (KeyError,TypeError,ValueError,AttributeError,OverflowError,ZeroDivisionError):
        return 0

def bounded_discovery_pages(config,status,now):
    """One explicitly requested cursor sweep, with conservative per-page room."""
    if not maxout_extra(config,now):return 0
    room=paced_room(config,status,now)
    if room<12000:return 0
    try:
        u,l=status["usage"],status["limits"]
        if l["classBPause"]-u["classB"]<250000 or l["storagePauseBytes"]-u["storageBytes"]<512*1024*1024:return 0
        # Up to 250 public hits/page. Reserve for records, batched indexes,
        # checkpoint/locator amplification and routine final publication.
        return min(35,max(0,(room-8000)//750))
    except (KeyError,TypeError,ValueError):return 0

def paced_caps(config,status,now):
    room=paced_room(config,status,now)
    if not room:return (4,100,50)
    p=effective_policy(config,now)['class_a_pacing']
    extra=max(0,(room-p['base_reserve_ops'])//p['estimated_ops_per_extra_verification'])
    verification=min(p['max_verification_per_run'],100+extra)
    pages=min(p['max_latest_pages'],4+extra//300)
    return max(4,pages),max(100,verification),min(p.get('max_priority_per_run',1000),max(50,verification//4))

def full_catalog_budget(config,status,now):
    if not maxout_extra(config,now) or paced_room(config,status,now)<5500:return 0
    try:
        guard=config["storage"]["quota_guard"]
        usage=status["usage"]
        if guard["storage_pause_bytes"]-usage["storageBytes"]<512*1024*1024:return 0
        # Reserve for index publication/inventory and multiple reads per check.
        read_room=max(0,guard["class_b_pause"]-usage["classB"]-250000)
        return min(paced_caps(config,status,now)[1],read_room//4)
    except (KeyError,TypeError,ValueError):return 0

def inventory_due(config,status,audit,now):
    """During the window, refresh stale complete inventories only with paced room."""
    if not active(config,now):
        return True
    if paced_room(config,status,now)<5500:
        return False
    try:
        if audit.get("complete") is True and audit.get("readOnly") is True:
            checked=stamp(audit["generatedAt"])
            if checked>now:
                return False
            return now-checked>=timedelta(hours=48)
    except (KeyError,TypeError,ValueError,AttributeError):
        pass
    # No trusted previous report: a bounded read-only inventory is useful.
    return True

def research_caps(config,status,now,records,seconds):
    """Temporary larger stored-record batches, never higher native API concurrency."""
    records,seconds=min(30000,records),min(1800,seconds)
    if not active(config,now) or paced_room(config,status,now)<10000:
        return records,seconds
    p=effective_policy(config,now)['class_a_pacing']
    guard=config['storage']['quota_guard']
    if status['usage']['classB']>=guard['class_b_pause']-1000000:
        return records,seconds
    return max(records,min(45000,int(p.get('research_max_records',records)))),max(seconds,min(2400,int(p.get('research_max_seconds',seconds))))

def recovery_budget(config,status,now):
    room=paced_room(config,status,now)
    if not room:return 0
    p=effective_policy(config,now)['class_a_pacing']
    # Two complete bounded inventories (up to 2,000 LIST pages each),
    # index/baseline overhead and estimated writes per candidate.
    try:
        return max(0,min(p.get('recovery_max_checks',0),
            (room-p.get('recovery_inventory_reserve_ops',4000)-p['base_reserve_ops'])//p['estimated_ops_per_extra_verification']))
    except (KeyError,TypeError,ValueError,ZeroDivisionError):
        return 0


def apply(config, now=None, status=None):
    now=now or datetime.now(timezone.utc)
    flags=config.get("crawler") or {}
    if flags.get("quota_full_catalog_verification") and (full_catalog_budget(config,status,now)<100):
        raise RuntimeError("Full catalog cleanup refused: outside extra window or insufficient fresh quota")
    if flags.get("quota_bounded_discovery") and not active(config,now):
        raise RuntimeError("Bounded cursor discovery refused: maintenance window closed")
    if active(config,now):
        crawler=config.setdefault("crawler",{})
        crawler["quota_maintenance_active"]=True
        pages,verification,priority=(4,100,50)
        explore=50
        if crawler.get("quota_bounded_discovery"):
            explore=bounded_discovery_pages(config,status,now)
            if not explore:raise RuntimeError("Bounded cursor discovery refused: insufficient fresh quota headroom")
            crawler["maintenance_verification_enabled"]=False
            crawler["image_archive_enabled"]=False
            crawler["explore_time_limit_seconds"]=min(2700,int(crawler.get("explore_time_limit_seconds") or 2700))
            crawler["manual_request_delay_seconds"]=max(.30,float(crawler.get("manual_request_delay_seconds") or 0))
            print(f"Bounded quota discovery: {explore} pages; no rolling verification or images",flush=True)
        elif crawler.get("quota_full_catalog_verification"):
            verification=full_catalog_budget(config,status,now)
            crawler["maintenance_verification_enabled"]=True
            crawler["image_archive_enabled"]=False
            crawler["maintenance_verification_budget"]=verification
            crawler["maintenance_verification_time_limit_seconds"]=3600
            print(f"Class A full catalog data cleanup: up to {verification} sequential API checks; resume saved cursor",flush=True)
        elif crawler.get("coverage_sweep_only"):
            recovery=recovery_budget(config,status,now)
            if recovery < 101:
                crawler["maintenance_verification_enabled"]=False
            else:
                verification=priority=recovery
        elif crawler.get("scheduled_latest_only") and not crawler.get("verify_missing_only"):
            pages,verification,priority=paced_caps(config,status,now)
            # Temporary raised ceiling; ordinary post-window default is unchanged.
            crawler["maintenance_verification_budget"]=max(int(crawler.get("maintenance_verification_budget") or 0),verification)
            crawler["maintenance_priority_budget"]=max(int(crawler.get("maintenance_priority_budget") or 0),priority)
            if verification>7500:
                p=effective_policy(config,now)["class_a_pacing"]
                crawler["maintenance_verification_time_limit_seconds"]=min(3600,max(
                    int(crawler.get("maintenance_verification_time_limit_seconds") or 1800),
                    int(p.get("max_verification_seconds",1800))))
        for key,cap in {"latest_max_pages":pages,"maintenance_verification_budget":verification,"maintenance_priority_budget":priority,
                        "missing_verification_budget":50,"enrichment_budget":min(200,verification),"explore_pages_per_run":explore,"explore_pages_max":explore}.items():
            crawler[key]=min(int(crawler.get(key) or cap),cap)
        print(f"Quota maintenance: latest pages={crawler['latest_max_pages']}, rolling checks={crawler['maintenance_verification_budget']}, priority={crawler['maintenance_priority_budget']}",flush=True)
    return config

if __name__=="__main__":
    import sys
    config=json.loads((ROOT/"config.json").read_text())
    print("true" if (maxout_extra(config) if "--maxout-extra" in sys.argv else active(config)) else "false")
