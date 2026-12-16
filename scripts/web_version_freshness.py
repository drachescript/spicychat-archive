"""Cheap stale-watcher recovery from existing archive completion events."""
import argparse
from datetime import datetime,timezone,timedelta
import json
from pathlib import Path

def needed(catalog,event,now):
    if event!="workflow_run":return True
    try:
        at=datetime.fromisoformat(catalog["lastCheckAt"].replace("Z","+00:00"))
        if at.tzinfo is None:return False
        return now-at>=timedelta(hours=3)
    except (KeyError,TypeError,ValueError,AttributeError):return False

def main():
    p=argparse.ArgumentParser();p.add_argument("--catalog",type=Path,required=True);p.add_argument("--event",required=True);p.add_argument("--github-output",type=Path,required=True);a=p.parse_args()
    yes=needed(json.loads(a.catalog.read_text()),a.event,datetime.now(timezone.utc))
    with a.github_output.open("a") as f:f.write("needed="+str(yes).lower()+"\n")
    print("Version check eligible" if yes else "Recent or invalid watcher evidence; no recovery request")
if __name__=="__main__":main()
