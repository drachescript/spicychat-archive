import sys
import unittest
from copy import deepcopy
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from lorebook_snapshot_codec import encode,decode,candidate,canonical,gzip_size,TABLE,REF,MARKER
class CodecTests(unittest.TestCase):
    def record(self):
        snapshot={"entries":[{"id":"a","content":"Synthetic 世界","keywords":["gate","road"],"sortPriority":0}],"archiveEntryOrder":{"positions":[0]}}
        return {"id":"synthetic","schemaVersion":1,"detail":{"entries":[]},
                "versions":[{"at":"one","source":"x","snapshot":snapshot},{"at":"two","source":"y","snapshot":deepcopy(snapshot)},{"at":"three","source":"x","snapshot":{"entries":[]}}],
                "history":[{"orderOnly":True,"entriesHash":"test"}],"unknownField":{"a":None,"b":False}}
    def test_lossless_and_independent_snapshots(self):
        r=self.record();p=encode(r);self.assertEqual(len(p[TABLE]),2)
        d=decode(p);self.assertEqual(canonical(r),canonical(d))
        self.assertIs(decode(r),r)
        d["versions"][0]["snapshot"]["entries"].clear()
        self.assertEqual(len(d["versions"][1]["snapshot"]["entries"]),1)
        self.assertEqual(len(p[TABLE][0]["entries"]),1)
        self.assertLessEqual(gzip_size(candidate(r)),gzip_size(r))
    def test_reject_corruption(self):
        for bad in (True,-1,99,1.5):
            p=encode(self.record());p["versions"][0][REF]=bad
            with self.assertRaises(ValueError):decode(p)
        p=encode(self.record());p[MARKER]="future"
        with self.assertRaises(ValueError):decode(p)
        p=encode(self.record());p[TABLE].append({})
        with self.assertRaises(ValueError):decode(p)
        with self.assertRaises(ValueError):encode({**self.record(),TABLE:[]})
