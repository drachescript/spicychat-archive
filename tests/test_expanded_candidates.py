import unittest
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from entity_timestamps import note_change, detected_change
from recommendation_candidates import candidate_public
from expanded_candidates import ExpandedCatalog,bucket
AT="2026-12-21T00:00:00Z"
OLD="2026-12-20T00:00:00Z"
ID="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
class ExpandedTests(unittest.TestCase):
    def test_source_content_change_ignores_metrics_and_hidden_fields(self):
        record={"id":ID,"sources":{"character-api":{"lastSeenAt":OLD}}}
        before={"visibility":"public","name":"A","num_messages":1,"personality":"hidden"}
        after={**before,"num_messages":2,"personality":"different"}
        self.assertFalse(note_change(record,before,after,"character-api",AT))
        self.assertTrue(note_change(record,before,{**after,"name":"B"},"character-api",AT))
        self.assertEqual(detected_change(record),AT)
        self.assertEqual(record["publicContentChange"]["fields"],["name"])
        self.assertNotIn("different",str(record["publicContentChange"]))
    def test_projection_and_exact_fandom(self):
        doc={"name":"Harry Potter","description":"Hogwarts adventure","tags":["Fantasy","Adventure"],"created_at":OLD,"updated_at":AT,"num_messages":0}
        record={"id":ID,"status":{"current":"public"},"availabilityHistory":[{"status":"public","source":"typesense","from":OLD}],"current":{"typesense":doc},"sources":{"typesense":{"lastSeenAt":AT}}}
        p=candidate_public(record)
        self.assertEqual(p["fandoms"],["harry-potter"])
        self.assertEqual(p["nativeUpdatedAt"],AT)
        self.assertNotIn("contentChangedAt",p)
        self.assertIn("hogwarts",p["discoveryKeywords"])
        c=ExpandedCatalog(["hogwarts"],AT)
        c.add(ID,{"status":"public","recommendationPublic":p})
        m,shards=c.build()
        for facet in ("fandom:harry-potter","tag-pair:adventure+fantasy","keyword:hogwarts"):
            row=shards[bucket(facet)]["facets"][facet]
            self.assertEqual(row["pools"]["recently-updated"],[[ID,AT]])
            self.assertEqual(row["pools"]["recently-changed"],[])
        self.assertEqual(m["coverage"]["eligiblePublicRows"],1)

    def test_effective_and_public_text_evidence(self):
        book="bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
        doc={"name":"A","greeting":"Welcome to Hogwarts","personality":"Naruto","definition_visible":False,
             "lorebooks":[{"id":book}],"has_lorebooks":True,"updated_at":OLD}
        record={"id":ID,"status":{"current":"public"},"availabilityHistory":[{"status":"public","source":"typesense","from":OLD}],"current":{"typesense":doc},"sources":{"typesense":{"lastSeenAt":AT}}}
        p=candidate_public(record,{book:(AT,AT)})
        self.assertNotIn(book,str(p))
        self.assertEqual(p["fandoms"],["harry-potter"])
        c=ExpandedCatalog(["hogwarts"],AT);c.add(ID,{"status":"public","recommendationPublic":p})
        m,shards=c.build();row=shards[bucket("keyword:hogwarts")]["facets"]["keyword:hogwarts"]
        self.assertEqual(row["pools"]["recently-effective-changed"],[])
        self.assertEqual(row["pools"]["recently-effective-changed-lower-bound"],[[ID,AT]])
        doc["lorebooks"]=[];doc["has_lorebooks"]=False
        c=ExpandedCatalog([],AT);c.add(ID,{"status":"public","recommendationPublic":candidate_public(record)})
        _,shards=c.build();row=shards[bucket("all:all")]["facets"]["all:all"]
        self.assertEqual(row["pools"]["recently-effective-updated"],[[ID,OLD]])
        self.assertEqual(row["pools"]["recently-effective-changed"],[])
    def test_attachment_metrics_and_order_not_meaningful(self):
        book="bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
        record={"id":ID,"sources":{"character-api":{"lastSeenAt":OLD}}}
        before={"visibility":"public","lorebooks":[{"id":book,"num_messages":1}]}
        after={"visibility":"public","lorebooks":[{"id":book,"num_messages":100}]}
        self.assertFalse(note_change(record,before,after,"character-api",AT))
