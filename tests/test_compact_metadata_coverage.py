import sys
from pathlib import Path
from unittest import TestCase
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from compact_metadata_coverage import summary,measure_for_publish,manifest_coverage
from sample_compact_metadata import run,BUCKETS
class CoverageTests(TestCase):
    def test_partial_coverage(self):
        payload={"schemaVersion":3,"bots":{"a":[0,1,2,3,4,5],"b":[0,1,2,3,4,5,{"contract":"archive-compact-public-metadata-v1","historical":True,"currentVerified":"unknown","fields":{"name":{"observedAt":"a","nativeSource":"typesense","value":"secret"}}}]},"generatedAt":"test"}
        m=measure_for_publish(payload)
        self.assertEqual(m["rows"],2);self.assertEqual(m["compactRows"],1);self.assertEqual(m["nameRows"],1)
        self.assertNotIn("secret",str(m))
        result=manifest_coverage({},{"00":m},{"00":2,"01":100})
        self.assertEqual(result["measuredRows"],2);self.assertEqual(result["shardsMeasured"],1)
        self.assertEqual(result["shardsTotal"],2)
        self.assertEqual(manifest_coverage(result["byShard"],{},{"00":3,"01":100})["shardsMeasured"],0)
    def test_sample_bounded_and_missing_not_zero(self):
        calls=[]
        def fetch(bucket):
            calls.append(bucket)
            if bucket=="00":raise ValueError("error")
            return {"rows":5,"compactRows":1}
        r=run(fetch)
        self.assertEqual(calls,list(BUCKETS));self.assertEqual(r["shards"]["00"]["status"],"unavailable")
        self.assertNotIn("rows",r["shards"]["00"])
        self.assertEqual(r["sampleTotals"],{"shardsMeasured":3,"shardsRequested":4,"rows":15,"compactRows":3})
