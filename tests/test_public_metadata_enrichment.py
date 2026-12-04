import sys,json,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
from public_metadata_enrichment import classify, compact_metadata
class PublicMetadataTests(unittest.TestCase):
    def test_portable_cases(self):
        fixtures=json.loads((ROOT/"data/public-classification-fixtures.json").read_text())
        for c in fixtures["cases"]:
            with self.subTest(c=c["id"]):
                result=classify(c["fields"])
                self.assertEqual(sorted(result["categories"]),c["expected"])
                self.assertEqual(bool(result["potentialConflicts"]),c.get("conflict",False))
        result=classify({"tags":["WLW"],"title":"[GL]"})
        self.assertEqual({x["kind"] for x in result["categories"]["wlw"]},{"native-tag","explicit-text-label-candidate"})
    def test_public_projection_excludes_merged_and_private(self):
        t="2026-12-04T00:00:00Z"
        r={"id":"id","status":{"current":"public"},"availabilityHistory":[{"status":"public","source":"typesense:latest","from":t}],"sources":{"typesense:latest":{"lastSeenAt":t},"character-api":{"lastSeenAt":t}},"current":{"typesense:latest":{"name":"Synthetic","tags":["WLW"]},"character-api":{"title":"secret","visibility":"private"}},"lastKnown":{"title":"private fallback"},"fieldHistory":[{"source":"typesense:latest","at":t,"path":"title","from":"private old","to":"Public label"},{"source":"qol-bot-status-import","at":t,"path":"title","to":"private import"}]}
        m=compact_metadata(r)
        self.assertEqual(m["fields"]["name"]["value"],"Synthetic")
        self.assertNotIn("title",m["fields"])
        self.assertEqual(m["history"][0]["value"],"Public label")
        self.assertNotIn("private",json.dumps(m))
        r["status"]["current"]="private"
        self.assertIsNone(compact_metadata(r))
