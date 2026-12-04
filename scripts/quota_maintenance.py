"""Temporary, fail-closed maintenance policy; hard R2 guard remains authoritative."""
from datetime import datetime, timezone
from pathlib import Path
import json

ROOT=Path(__file__).resolve().parents[1]
def active(config, now=None):
    policy=(config.get("storage") or {}).get("maintenance_window")
    if not policy:return False
    try:
        end=datetime.fromisoformat(policy["until"].replace("Z","+00:00"))
        if end.tzinfo is None:return True
        return (now or datetime.now(timezone.utc))<end
    except (TypeError,ValueError,KeyError,AttributeError):
        return True

def apply(config, now=None):
    if active(config,now):
        crawler=config.setdefault("crawler",{})
        crawler["quota_maintenance_active"]=True
        for key,cap in {"latest_max_pages":4,"maintenance_verification_budget":100,"maintenance_priority_budget":50,
                        "missing_verification_budget":50,"enrichment_budget":50,"explore_pages_per_run":50,"explore_pages_max":50}.items():
            crawler[key]=min(int(crawler.get(key) or cap),cap)
    return config

if __name__=="__main__":
    print("true" if active(json.loads((ROOT/"config.json").read_text())) else "false")
