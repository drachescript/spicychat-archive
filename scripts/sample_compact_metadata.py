"""Four fixed public shard GETs; no native access, UUID lists, R2 LIST or PUT."""
import argparse
import gzip
import io
import json
from pathlib import Path
from urllib.request import Request,build_opener
from web_version_archive import NoRedirect,utc
from compact_metadata_coverage import summary
BASE="https://data.spicychatarchive.drache.uk/indexes/text-search/"
BUCKETS=("00","15","2a","3f")
TRANSFER=8*1024*1024
DECODED=32*1024*1024
def fetch(bucket):
    if bucket not in BUCKETS:raise ValueError("Unexpected bucket")
    req=Request(BASE+bucket+".json",headers={"Accept":"application/json","Accept-Encoding":"gzip","User-Agent":"SpicyChat-Archive-Compact-Metadata-Sample/1.0"})
    with build_opener(NoRedirect()).open(req,timeout=30) as response:
        if response.status!=200 or response.headers.get_content_type()!="application/json":raise ValueError("Unexpected response")
        raw=response.read(TRANSFER+1)
        if len(raw)>TRANSFER:raise ValueError("Transfer limit")
        if raw.startswith(b"\x1f\x8b") or response.headers.get("Content-Encoding","").lower()=="gzip":
            with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:decoded=stream.read(DECODED+1)
        else:decoded=raw
        if len(decoded)>DECODED:raise ValueError("Decoded limit")
        return {**summary(json.loads(decoded)),"transferBytes":len(raw),"decodedBytes":len(decoded),"contentEncoding":response.headers.get("Content-Encoding") or "identity"}
def run(fetcher=fetch):
    rows={}
    for bucket in BUCKETS:
        try:rows[bucket]={"status":"measured",**fetcher(bucket)}
        except Exception as exc:rows[bucket]={"status":"unavailable","reason":type(exc).__name__}
    measured=[row for row in rows.values() if row["status"]=="measured"]
    # A failed shard is excluded from every denominator, never counted as empty.
    totals={key:sum(row[key] for row in measured) for key in ("rows","compactRows","nameRows","titleRows","tagsRows","historyRows","transferBytes","decodedBytes")
            if measured and all(type(row.get(key)) is int and row[key]>=0 for row in measured)}
    return {"contract":"archive-compact-metadata-sample-v1","observedAt":utc(),"sampleDesign":"four fixed distributed UUID hash buckets; not representative of catalog coverage","shards":rows,
            "sampleTotals":{"shardsMeasured":len(measured),"shardsRequested":len(BUCKETS),**totals}}
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--output",required=True,type=Path);a=p.parse_args()
    result=run();body=json.dumps(result,indent=2,sort_keys=True);a.output.write_text(body+"\n");print(body)
