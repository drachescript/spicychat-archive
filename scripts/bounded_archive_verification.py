"""Count-only bounded verification of existing Archive records; never mutate R2."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re

from lorebook_archive import entry_content_coverage
from nsfw_classification import evidence, projection
from submission_privacy import has_legacy_import, scrub_imported_record

PREFIXES=("00","20","40","60","80","a0","c0","e0")
UUID_FILE=re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\.json")

def allowed(status):
    try:
        u,l=status["usage"],status["limits"]
        return (status["selectedMode"]=="r2" and status["r2ReadAllowed"] is True
            and not status["reasonCodes"]
            and l["classAPause"]-u["classA"]>=10000+256
            and l["classBReadDisable"]-u["classB"]>=5000)
    except (KeyError,TypeError,ValueError):return False

def audit(store):
    result={"bots":Counter(),"lorebooks":Counter(),"sampling":"fixed-prefix-first-page; non-random, not catalog-wide"}
    for kind,limit in ((store.bot_prefix,16),("lorebooks",6)):
        counts=result["lorebooks" if kind=="lorebooks" else "bots"]
        for prefix in PREFIXES:
            page=store.s3.list_objects_v2(Bucket=store.bucket,Prefix=store.key(kind,prefix)+"/",MaxKeys=limit)
            counts["listPages"]+=1
            for item in page.get("Contents",[])[:limit]:
                key=item.get("Key","")
                if not UUID_FILE.fullmatch(key.rsplit("/",1)[-1]):continue
                record=store.get_json(key,None)
                if not isinstance(record,dict):
                    counts["unavailable"]+=1;continue
                counts["recordsRead"]+=1
                if kind=="lorebooks":
                    detail=record.get("detail")
                    entries=detail.get("entries") if isinstance(detail,dict) else None
                    if not isinstance(entries,list):
                        counts["detailUnavailable"]+=1;continue
                    counts[entry_content_coverage(entries)]+=1
                    counts["entries"]+=len(entries)
                    counts["entriesOver100Chars"]+=sum(isinstance(e,dict) and isinstance(e.get("content"),str) and len(e["content"])>100 for e in entries)
                    continue
                if has_legacy_import(record):
                    counts["legacyUnverifiedRecords"]+=1
                    record,_=scrub_imported_record(record)
                    if (record.get("importPrivacyReview") or {}).get("removedFieldCount",0):
                        counts["legacyFieldsRestrictedRecords"]+=1
                p=projection(record)
                e=evidence(record)
                for key,field in (("isNsfw","is_nsfw"),("avatarIsNsfw","avatar_is_nsfw"),("publicNsfwTag","tags")):
                    value=p[key] if e.get(field,{}).get("publicVerified") is True else None
                    counts[key+("True" if value is True else "False" if value is False else "Unknown")]+=1
                if all(e.get(f,{}).get("publicVerified") is True for f in ("is_nsfw","tags")) and p["isNsfw"]!=p["publicNsfwTag"]:
                    counts["verifiedTagDiscrepancy"]+=1
    return result

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--status",required=True)
    args=ap.parse_args()
    status=json.loads(Path(args.status).read_text())
    if not allowed(status):
        print("Bounded verification skipped: insufficient verified quota headroom.")
        return
    from storage_r2 import R2ArchiveStore
    config=json.loads(Path(__file__).resolve().parents[1].joinpath("config.json").read_text())
    try:
        report=audit(R2ArchiveStore(config))
    except Exception:
        # SDK errors and record decoding can contain paths; never emit them here.
        raise SystemExit("Bounded verification incomplete: source read failed.")
    print(json.dumps(report,sort_keys=True))

if __name__=="__main__":main()
