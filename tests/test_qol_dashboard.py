import sys,json,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from expanded_candidates import ExpandedCatalog
from qol_dashboard import write_snapshot
from recommendation_candidates import candidate_public

class DashboardTest(unittest.TestCase):
    def test_snapshot_aggregate_privacy_and_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"stats.json"
            for at in ("2026-12-21T00:00:00Z","2026-12-22T01:00:00Z","2026-12-22T02:00:00Z"):
                c=ExpandedCatalog([],at)
                id="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
                doc={"name":"Example","title":"Mystery detective","greeting":"First meeting","scenario":"PRIVATE scenario","definition_visible":False,"token_count":42,"definition_size_category":"small","num_messages":0}
                record={"id":id,"status":{"current":"public"},"availabilityHistory":[{"status":"public","source":"typesense","from":at}],"current":{"typesense":doc},"sources":{"typesense":{"lastSeenAt":at}}}
                c.add(id,{"status":"public","recommendationPublic":candidate_public(record)})
                m,shards=c.build()
                write_snapshot(path,c,m,shards)
            raw=path.read_text()
            self.assertNotIn(id,raw);self.assertNotIn("PRIVATE",raw)
            j=json.loads(raw)
            self.assertEqual(j["fields"]["scenario"]["hidden"],1)
            self.assertEqual(j["fields"]["greeting"]["observed"],1)
            self.assertEqual(j["tokenCountEvidenceRows"],1)
            self.assertEqual(j["definitionSizes"],{"small":1})
            self.assertEqual(len(j["history"]),2)
            self.assertEqual(j["history"][-1]["at"],"2026-12-22T02:00:00Z")
            self.assertEqual(j["pools"][0]["eligible"],1)
