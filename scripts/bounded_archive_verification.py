"""Bounded verification; optional targeted restriction of sampled legacy records."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re

from archive_takedowns import suppressed
from lorebook_archive import entry_content_coverage, lorebook_key, index_key
from nsfw_classification import evidence, projection
from submission_privacy import has_legacy_import, scrub_imported_record
from public_metadata_enrichment import snapshot_rows, native_date
from entity_timestamps import detected_change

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

def audit(store,scope="all",repair_legacy=False):
    result={"bots":Counter(),"lorebooks":Counter(),"sampling":"fixed-prefix bots; evenly spaced indexed Lorebooks; non-random, not catalog-wide"}
    counts=result["bots"]
    for prefix in PREFIXES if scope=="all" else ():
        page=store.s3.list_objects_v2(Bucket=store.bucket,Prefix=store.key(store.bot_prefix,prefix)+"/",MaxKeys=16)
        counts["listPages"]+=1
        for item in page.get("Contents",[])[:16]:
            key=item.get("Key","")
            if not UUID_FILE.fullmatch(key.rsplit("/",1)[-1]):continue
            record=store.get_json(key,None)
            if not isinstance(record,dict):
                counts["unavailable"]+=1;continue
            counts["recordsRead"]+=1
            if has_legacy_import(record):
                counts["legacyUnverifiedRecords"]+=1
                record,changed=scrub_imported_record(record)
                if (record.get("importPrivacyReview") or {}).get("removedFieldCount",0):
                    counts["legacyFieldsRestrictedRecords"]+=1
                if repair_legacy and changed:
                    ident=record.get("id")
                    if not isinstance(ident,str) or store.bot_key(ident)!=key:
                        counts["legacyRepairIdentityMismatch"]+=1
                    elif suppressed(ident):
                        counts["legacyRepairSuppressed"]+=1
                    else:
                        # Preserve only the scrubbed record and its minimal review evidence.
                        store.put_json(key,record,public=True,category="bot")
                        counts["legacyRecordsRepaired"]+=1
            rows,_=snapshot_rows(record)
            if rows:
                counts["trustedPublicSnapshotRecords"]+=1
                for field in ("description","greeting","personality","scenario"):
                    counts[field+"Observed"]+=int(any(isinstance(doc.get(field),str) and bool(doc[field].strip()) and (field not in ("personality","scenario") or doc.get("definition_visible") is True) for _,_,doc in rows))
                counts["nativePublicationObserved"]+=int(bool(native_date(rows,("publishedAt","published_at"),record)))
                counts["meaningfulChangeObserved"]+=int(bool(detected_change(record)))
            p=projection(record)
            e=evidence(record)
            for key,field in (("isNsfw","is_nsfw"),("avatarIsNsfw","avatar_is_nsfw"),("publicNsfwTag","tags")):
                value=p[key] if e.get(field,{}).get("publicVerified") is True else None
                counts[key+("True" if value is True else "False" if value is False else "Unknown")]+=1
            if all(e.get(f,{}).get("publicVerified") is True for f in ("is_nsfw","tags")) and p["isNsfw"]!=p["publicNsfwTag"]:
                counts["verifiedTagDiscrepancy"]+=1
    if repair_legacy and result["bots"].get("legacyRecordsRepaired"):
        store.flush_usage(force=True)
    counts=result["lorebooks"]
    index=store.get_json(index_key(store),None)
    if not isinstance(index,dict) or not isinstance(index.get("lorebooks"),list):
        counts["indexUnavailable"]=1;return result
    counts["indexRows"]=len(index["lorebooks"])
    # Preserve both current public and historical non-public/deleted samples.
    by_status={}
    for row in index["lorebooks"]:
        if not isinstance(row,dict):continue
        ident=row.get("id")
        if not isinstance(ident,str) or not re.fullmatch(r"[a-zA-Z0-9_-]{8,100}",ident):continue
        label="public" if row.get("status")=="public" else "historical"
        by_status.setdefault(label,[]).append(ident.lower())
    for label,ids in by_status.items():
        ids=sorted(set(ids))
        n=min(24,len(ids))
        for i in range(n):
            ident=ids[i*len(ids)//n]
            record=store.get_json(lorebook_key(store,ident),None)
            if not isinstance(record,dict):
                counts["unavailable"]+=1;continue
            counts["recordsRead"]+=1
            counts[label+"RecordsRead"]+=1
            detail=record.get("detail")
            entries=detail.get("entries") if isinstance(detail,dict) else None
            if not isinstance(entries,list):
                counts["detailUnavailable"]+=1;continue
            counts[entry_content_coverage(entries)]+=1
            counts["entriesExactly100Chars"]+=sum(isinstance(e,dict) and isinstance(e.get("content"),str) and len(e["content"])==100 for e in entries)
            counts["entries"]+=len(entries)
            counts["entriesOver100Chars"]+=sum(isinstance(e,dict) and isinstance(e.get("content"),str) and len(e["content"])>100 for e in entries)
    return result

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--status",required=True)
    ap.add_argument("--scope",choices=("all","lorebooks"),default="all")
    ap.add_argument("--repair-legacy",action="store_true")
    args=ap.parse_args()
    status=json.loads(Path(args.status).read_text())
    if not allowed(status):
        print("Bounded verification skipped: insufficient verified quota headroom.")
        return
    from storage_r2 import R2ArchiveStore
    config=json.loads(Path(__file__).resolve().parents[1].joinpath("config.json").read_text())
    try:
        report=audit(R2ArchiveStore(config),args.scope,args.repair_legacy)
    except Exception:
        # SDK errors and record decoding can contain paths; never emit them here.
        raise SystemExit("Bounded verification incomplete: source read failed.")
    print(json.dumps(report,sort_keys=True))

if __name__=="__main__":main()
