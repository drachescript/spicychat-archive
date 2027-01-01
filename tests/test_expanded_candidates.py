import unittest
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from entity_timestamps import note_change, detected_change
from recommendation_candidates import candidate_public
from expanded_candidates import ExpandedCatalog,bucket,bound_payloads
AT="2026-12-21T00:00:00Z"
OLD="2026-12-20T00:00:00Z"
ID="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
class ExpandedTests(unittest.TestCase):
    def test_size_bound_adapts_below_old_floors_without_losing_facets(self):
        import json
        rows=[[f"{i:08x}-aaaa-4aaa-8aaa-aaaaaaaaaaaa",AT] for i in range(60)]
        meta={i:[["fantasy"],"medium",False] for i,_ in rows}
        payloads={"00":{"facets":{"all:all":{"pools":{"recently-created":rows[:]}},
                                  "keyword:example":{"pools":{"recently-created":rows[:]}},
                                  "topic:12345678":{"pools":{"recently-created":rows[:]}}}}}
        report=bound_payloads(payloads,meta,max_bytes=2200,total_bytes=2200)
        self.assertTrue(report["trimmed"])
        self.assertLessEqual(report["largestShardBytes"],2200)
        data=payloads["00"]
        for entry in data["facets"].values():
            retained=entry["pools"]["recently-created"]
            self.assertTrue(retained)
            self.assertEqual(retained,rows[:len(retained)])
        used={i for entry in data["facets"].values() for i,_ in entry["pools"]["recently-created"]}
        self.assertEqual(set(data["filterMeta"]),used)
        self.assertEqual(report["totalBytes"],len(json.dumps(data,ensure_ascii=False,separators=(",",":")).encode()))

    def test_native_definition_size_categories(self):
        from qol_content import content_projection
        for size in ("low","mid","high","small","medium","large"):
            self.assertEqual(content_projection({"definition_size_category":size})["filterEvidence"]["definitionSize"],size)
        self.assertIsNone(content_projection({"definition_size_category":"unobserved"})["filterEvidence"]["definitionSize"])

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

    def test_native_milliseconds_and_source_date_selection(self):
        doc={"name":"Ichigo Kurosaki","createdAt":1767225600000,"updatedAt":1767225600000}
        record={"id":ID,"status":{"current":"public"},"availabilityHistory":[{"status":"public","source":"typesense","from":OLD}],
          "current":{"typesense":doc,"character-api":{"visibility":"public","name":"Ichigo Kurosaki"}},"sources":{"typesense":{"lastSeenAt":OLD},"character-api":{"lastSeenAt":AT}}}
        p=candidate_public(record)
        self.assertEqual(p["createdAt"],"2026-01-01T00:00:00Z")
        self.assertEqual(p["nativeUpdatedAt"],"2026-01-01T00:00:00Z")
        self.assertNotIn("publishedAt",p)
        from hashlib import sha256
        c=ExpandedCatalog([],AT);c.add(ID,{"status":"public","recommendationPublic":p})
        m,shards=c.build()
        facet="topic:"+sha256(b"ichigo kurosaki").hexdigest()[:16]
        self.assertEqual(shards[bucket(facet)]["facets"][facet]["pools"]["recently-created"],[[ID,"2026-01-01T00:00:00Z"]])
        self.assertIn("topic",m["kinds"])
    def test_explicit_text_clear_is_content_change_but_missing_is_not(self):
        r={"id":ID,"sources":{"character-api":{"lastSeenAt":OLD}}}
        before={"visibility":"public","greeting":"Hello"}
        self.assertFalse(note_change(r,before,{"visibility":"public"},"character-api",AT))
        self.assertTrue(note_change(r,before,{"visibility":"public","greeting":""},"character-api",AT))
        self.assertEqual(r["publicContentChange"]["fields"],["greeting"])

    def test_source_date_evidence_survives_partial_replacement(self):
        from entity_timestamps import capture_native_dates
        doc={"name":"A","createdAt":1767225600000}
        r={"id":ID,"status":{"current":"public"},"availabilityHistory":[{"status":"public","source":"typesense","from":OLD}],
           "current":{"typesense":{"name":"A"}},"sources":{"typesense":{"lastSeenAt":OLD}}}
        capture_native_dates(r,doc,{"name":"A"},"typesense",AT)
        r["sources"]["typesense"]["lastSeenAt"]=AT
        self.assertEqual(candidate_public(r)["createdAt"],"2026-01-01T00:00:00Z")
        self.assertEqual(r["publicNativeDates"]["createdAt"]["observedAt"],OLD)
        capture_native_dates(r,{"name":"A"},{"name":"A","createdAt":1,"created_at":1767225600000},"typesense","2026-12-22T00:00:00Z")
        self.assertNotIn("createdAt",candidate_public(r))

    def test_content_field_facets_and_unknown_filters(self):
        from hashlib import sha256
        doc={"name":"A","title":"The Crimson Detective","greeting":"A childhood friend arrives","scenario":"Arranged marriage",
             "personality":"Shy and loyal","definition_visible":True,"tags":["Fantasy","Drama"],"definition_size_category":"medium","token_count":450}
        r={"id":ID,"status":{"current":"public"},"availabilityHistory":[{"status":"public","source":"typesense","from":OLD}],
           "current":{"typesense":doc},"sources":{"typesense":{"lastSeenAt":AT}}}
        p=candidate_public(r)
        self.assertEqual(p["filterEvidence"],{"tags":["drama","fantasy"],"definitionSize":"medium"})
        self.assertIn("shy",p["fieldThemes"]["personality"])
        self.assertNotIn("shy and loyal",str(p))
        c=ExpandedCatalog([],AT);c.add(ID,{"status":"public","recommendationPublic":p})
        m,shards=c.build()
        for facet in ("greeting-theme:childhood-friends","scenario-theme:arranged-marriage","personality-theme:loyal","title-topic:"+sha256(b"crimson detective").hexdigest()[:16]):
            self.assertEqual(shards[bucket(facet)]["facets"][facet]["pools"]["relevant"],[[ID,None]])
            self.assertEqual(shards[bucket(facet)]["filterMeta"][ID],[["drama","fantasy"],"medium"])
        self.assertEqual(m["contentMatching"]["filterEvidenceRows"],1)
        self.assertNotIn(sha256(b"the").hexdigest()[:16],p["titleTopicHashes"])
        doc["definition_visible"]=False;doc.pop("tags");doc.pop("definition_size_category")
        p=candidate_public(r)
        self.assertNotIn("personality",p["fieldThemes"]);self.assertNotIn("scenario",p["fieldThemes"])
        self.assertEqual(p["filterEvidence"],{"tags":None,"definitionSize":None})

    def test_description_only_from_independent_public_source(self):
        doc={"name":"A","visibility":"public"}
        r={"id":ID,"status":{"current":"public"},"availabilityHistory":[{"status":"public","source":"typesense","from":OLD}],"current":{"typesense":{"description":"Hogwarts adventure"},"character-api":doc,"qol-bot-status-import":{"description":"private"}},"sources":{"typesense":{"lastSeenAt":OLD},"character-api":{"lastSeenAt":AT}}}
        p=candidate_public(r)
        self.assertEqual(p["descriptionEvidence"],{"source":"typesense","observedAt":OLD,"historical":True})
        self.assertIn("harry-potter",p["fandoms"])
        doc["description"]=None
        self.assertNotIn("descriptionEvidence",candidate_public(r))
