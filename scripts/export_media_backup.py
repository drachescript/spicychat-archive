"""Export the existing R2 media prefix without modifying R2.
Each ZIP is independent. Original object keys and exact stored bytes are retained.
"""
import argparse
import hashlib
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from zipfile import ZIP_STORED, ZipFile

PART_LIMIT = 500_000_000
MAX_BYTES = 2_100_000_000
MAX_OBJECTS = 25_000
MAX_PARTS = 6

def digest_file(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024*1024), b""):
            h.update(chunk)
    return h.hexdigest()

def validate_key(key, prefix):
    if not isinstance(key, str) or not key.startswith(prefix) or key.endswith("/"):
        raise ValueError("Unexpected media object key")
    if any(x in ("", ".", "..") for x in key.split("/")) or "\\" in key or any(ord(c)<32 or ord(c)==127 for c in key):
        raise ValueError("Unsafe ZIP member path")
    if ":" in key or PurePosixPath(key).is_absolute():
        raise ValueError("Unsafe ZIP member path")

def inventory(store):
    prefix = store.media_prefix.rstrip("/") + "/"
    if prefix != "media/" or store.bucket != "spicychat-archiv":
        raise ValueError("Unexpected archive bucket or prefix")
    rows, seen, tokens = [], set(), set()
    token = None
    total = 0
    while True:
        args = dict(Bucket=store.bucket, Prefix=prefix, MaxKeys=1000)
        if token:
            args["ContinuationToken"] = token
        page = store.s3.list_objects_v2(**args)
        for obj in page.get("Contents", []):
            key, size, etag = obj.get("Key"), obj.get("Size"), obj.get("ETag")
            validate_key(key, prefix)
            if key in seen or type(size) is not int or not 0 <= size <= PART_LIMIT or not isinstance(etag,str) or not etag:
                raise ValueError("Invalid or duplicate media object metadata")
            seen.add(key)
            rows.append(dict(key=key, size=size, etag=etag))
            total += size
            if total > MAX_BYTES or len(rows) > MAX_OBJECTS:
                raise RuntimeError("Media export safety cap exceeded")
        if not page.get("IsTruncated"):
            break
        token = page.get("NextContinuationToken")
        if not token or token in tokens:
            raise RuntimeError("Incomplete media listing")
        tokens.add(token)
    return sorted(rows,key=lambda x:x["key"])

def plan_parts(rows):
    result, part, n = [], [], 0
    for row in rows:
        if part and n + row["size"] > PART_LIMIT:
            result.append(part)
            part, n = [], 0
        part.append(row)
        n += row["size"]
    if part:
        result.append(part)
    if len(result) > MAX_PARTS:
        raise RuntimeError("Too many ZIP parts")
    return result

def write_part(store, rows, path):
    entries = []
    with ZipFile(path,"w",compression=ZIP_STORED,allowZip64=True) as z:
        for row in rows:
            obj = store.s3.get_object(Bucket=store.bucket,Key=row["key"],IfMatch=row["etag"])
            body = obj["Body"]
            h, n = hashlib.sha256(), 0
            try:
                if obj.get("ETag") != row["etag"] or obj.get("ContentLength") != row["size"]:
                    raise RuntimeError("Media object changed during export")
                with z.open(row["key"],"w",force_zip64=True) as out:
                    while True:
                        chunk = body.read(1024*1024)
                        if not chunk:
                            break
                        n += len(chunk)
                        if n > row["size"]:
                            raise RuntimeError("Media object exceeded listed size")
                        h.update(chunk)
                        out.write(chunk)
            finally:
                body.close()
            if n != row["size"]:
                raise RuntimeError("Incomplete media object download")
            entries.append({**row,"sha256":h.hexdigest()})
    with ZipFile(path) as z:
        if z.namelist() != [e["key"] for e in entries]:
            raise RuntimeError("ZIP member inventory mismatch")
        for e in entries:
            h = hashlib.sha256()
            with z.open(e["key"]) as f:
                for chunk in iter(lambda:f.read(1024*1024),b""):
                    h.update(chunk)
            if h.hexdigest() != e["sha256"] or z.getinfo(e["key"]).file_size != e["size"]:
                raise RuntimeError("ZIP readback mismatch")
    return dict(file=path.name,bytes=path.stat().st_size,sha256=digest_file(path),objects=len(entries)), entries

def export(store, directory):
    directory.mkdir(parents=True,exist_ok=False)
    rows = inventory(store)
    parts, objects = [], []
    for i, group in enumerate(plan_parts(rows),1):
        path=directory/f"archive-media-{i:02d}.zip"
        part, entries=write_part(store,group,path)
        parts.append(part)
        objects.extend({**e,"part":path.name} for e in entries)
        print(f"Verified ZIP part {i}: {part['objects']} objects, {part['bytes']} bytes",flush=True)
    if inventory(store)!=rows:
        raise RuntimeError("Media inventory changed during export")
    manifest=dict(schemaVersion=1,bucket=store.bucket,prefix="media/",createdAt=datetime.now(timezone.utc).isoformat(),githubRunId=os.environ.get("GITHUB_RUN_ID"),objectCount=len(rows),objectBytes=sum(r["size"] for r in rows),parts=parts,objects=objects,verified=True,r2Deleted=0)
    path=directory/"media-backup-manifest.json"
    path.write_text(json.dumps(manifest,indent=2)+"\n",encoding="utf-8")
    checks=[f"{p['sha256']}  {p['file']}" for p in parts]
    checks.append(f"{digest_file(path)}  {path.name}")
    (directory/"SHA256SUMS").write_text("\n".join(checks)+"\n",encoding="utf-8")
    print(f"Verified {len(rows)} media objects in {len(parts)} ZIP parts; no R2 deletions",flush=True)
    return manifest

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--quota",type=Path,required=True)
    args=p.parse_args()
    from archive import load_config
    from storage_r2 import R2ArchiveStore
    config=load_config()
    storage=config["storage"]
    if config["crawler"]["image_archive_enabled"] is not False or storage["r2"]["media_limit_bytes"]!=0:
        raise RuntimeError("Links-only policy must be active before media export")
    quota=json.loads(args.quota.read_text())
    if quota.get("selectedMode")!="r2" or quota.get("r2ReadAllowed") is not True:
        raise RuntimeError("Fresh R2 quota guard did not permit reads")
    usage=quota.get("usage") or {}
    b=usage.get("classB")
    a=usage.get("classA")
    guard=storage["quota_guard"]
    if type(b) is not int or b<0 or b+MAX_OBJECTS*4+50_000>=int(guard["class_b_pause"]) or type(a) is not int or a<0 or a+1000>=int(guard["class_a_pause"]):
        raise RuntimeError("Insufficient R2 operation headroom")
    store=R2ArchiveStore(config)
    export(store,args.output)

if __name__=="__main__":
    main()
