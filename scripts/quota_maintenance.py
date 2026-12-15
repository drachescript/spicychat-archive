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

def active(config, now=None):
    policy=(config.get("storage") or {}).get("maintenance_window")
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
        storage=config["storage"]; policy=storage["maintenance_window"]; p=policy["class_a_pacing"]
        end=stamp(policy["until"]); anchor=stamp(p["anchor_at"])
        checked=stamp(status["checkedAt"])
        if not anchor<=now<end or not timedelta(0)<=now-checked<=timedelta(hours=2):return 0
        if status["monthStart"]!=p["month_start"] or status["selectedMode"]!="r2" or status["r2ReadAllowed"] is not True or status.get("reasonCodes"):return 0
        usage=status["usage"]
        a,b,stored=(usage[k] for k in ("classA","classB","storageBytes"))
        if any(type(x) is not int or x<0 for x in (a,b,stored)):return 0
        guard=storage["quota_guard"]
        start=p["anchor_class_a"];target=p["target_class_a"];pause=guard["class_a_pause"]
        if not 0<=start<=a or not start<target<=pause-50000:return 0
        if b>=guard["class_b_pause"]-50000 or stored>=guard["storage_pause_bytes"]-100000000:return 0
        # Allow a bounded lead so sparse/delayed scheduled runs can catch up.
        # If actual spending is above the trajectory, revert to basic upkeep.
        fraction=min(1,(now+timedelta(hours=p["lead_hours"])-anchor).total_seconds()/(end-anchor).total_seconds())
        ceiling=int(start+(target-start)*fraction)
        room=max(0,min(p["max_planned_ops_per_run"],ceiling-a,pause-a-guard["class_a_reserve_per_run"]))
        return room
    except (KeyError,TypeError,ValueError,AttributeError,OverflowError,ZeroDivisionError):
        return 0

def paced_caps(config,status,now):
    room=paced_room(config,status,now)
    if not room:return (4,100,50)
    p=config['storage']['maintenance_window']['class_a_pacing']
    extra=max(0,(room-p['base_reserve_ops'])//p['estimated_ops_per_extra_verification'])
    verification=min(p['max_verification_per_run'],100+extra)
    pages=min(p['max_latest_pages'],4+extra//300)
    return max(4,pages),max(100,verification),min(p.get('max_priority_per_run',1000),max(50,verification//4))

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
    p=config['storage']['maintenance_window']['class_a_pacing']
    guard=config['storage']['quota_guard']
    if status['usage']['classB']>=guard['class_b_pause']-1000000:
        return records,seconds
    return max(records,min(45000,int(p.get('research_max_records',records)))),max(seconds,min(2400,int(p.get('research_max_seconds',seconds))))

def recovery_budget(config,status,now):
    room=paced_room(config,status,now)
    if not room:return 0
    p=config['storage']['maintenance_window']['class_a_pacing']
    # Two complete bounded inventories (up to 2,000 LIST pages each),
    # index/baseline overhead and estimated writes per candidate.
    try:
        return max(0,min(p.get('recovery_max_checks',0),
            (room-p.get('recovery_inventory_reserve_ops',4000)-p['base_reserve_ops'])//p['estimated_ops_per_extra_verification']))
    except (KeyError,TypeError,ValueError,ZeroDivisionError):
        return 0


def apply(config, now=None, status=None):
    now=now or datetime.now(timezone.utc)
    if active(config,now):
        crawler=config.setdefault("crawler",{})
        crawler["quota_maintenance_active"]=True
        pages,verification,priority=(4,100,50)
        if crawler.get("coverage_sweep_only"):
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
                p=config["storage"]["maintenance_window"]["class_a_pacing"]
                crawler["maintenance_verification_time_limit_seconds"]=min(3600,max(
                    int(crawler.get("maintenance_verification_time_limit_seconds") or 1800),
                    int(p.get("max_verification_seconds",1800))))
        for key,cap in {"latest_max_pages":pages,"maintenance_verification_budget":verification,"maintenance_priority_budget":priority,
                        "missing_verification_budget":50,"enrichment_budget":min(200,verification),"explore_pages_per_run":50,"explore_pages_max":50}.items():
            crawler[key]=min(int(crawler.get(key) or cap),cap)
        print(f"Quota maintenance: latest pages={crawler['latest_max_pages']}, rolling checks={crawler['maintenance_verification_budget']}, priority={crawler['maintenance_priority_budget']}",flush=True)
    return config

if __name__=="__main__":
    print("true" if active(json.loads((ROOT/"config.json").read_text())) else "false")
