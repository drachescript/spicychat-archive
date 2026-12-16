import sys
from pathlib import Path
import unittest
from unittest.mock import patch
from datetime import datetime,timezone
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import typesense_bulk as bulk
from creator_identity_evidence import creator_evidence
from web_version_freshness import needed
import site_indexes

A="11111111-1111-4111-8111-111111111111"
B="22222222-2222-4222-8222-222222222222"
CONFIG={"typesense":{"collection":"public_characters_alias","query_by":"name","application_filter":"visibility:=public"}}
class PendingResearchTests(unittest.TestCase):
    def test_bulk(self):
        query=bulk.request(CONFIG,[A,B])
        self.assertEqual(query["per_page"],2)
        self.assertIn("visibility:=public",query["filter_by"])
        hit={"document":{"character_id":A,"type":"STANDARD","visibility":"public","num_messages":0,"rating_score":1.01,"name":"not projected"}}
        answer=bulk.lookup(CONFIG,[A,B],lambda q:{"found":1,"hits":[hit]})
        self.assertEqual(answer["matched"],{A:{"num_messages":0,"rating_score":1.01}})
        self.assertEqual(answer["unresolved"],[B])
        self.assertTrue(answer["complete"])
        for result in ({"found":2,"hits":[hit]},{"found":2,"hits":[hit,hit]},{"code":429,"error":"rate"}, {"found":1,"hits":[{"document":hit["document"]|{"visibility":"private"}}]}):
            self.assertFalse(bulk.lookup(CONFIG,[A,B],lambda q:result)["complete"])
        with self.assertRaises(ValueError):bulk.request(CONFIG,[A,A])
        with patch.object(bulk,"suppressed",return_value=True):
            with self.assertRaises(ValueError):bulk.request(CONFIG,[A])
    def test_creator_identity(self):
        at="2026-12-15T12:00:00Z"
        source="typesense:latest"
        doc={"character_id":A,"type":"STANDARD","visibility":"public","creator_user_id":"kp:"+"a"*32}
        row={"id":A,"status":{"current":"public"},"availabilityHistory":[{"status":"public","source":source,"from":at}],"sources":{source:{"lastSeenAt":at}},"current":{source:doc},"lastKnown":{"creator_id":"legacy"}}
        evidence=creator_evidence(row)
        self.assertEqual(evidence["value"],doc["creator_user_id"])
        self.assertEqual(site_indexes.creator_bot_meta(row)["creatorIdentityEvidence"],evidence)
        self.assertEqual(site_indexes.creator_id(row),"legacy")
        row["current"]["typesense:explore"]=doc|{"creator_user_id":"kp:"+"b"*32}
        row["sources"]["typesense:explore"]={"lastSeenAt":at}
        self.assertIsNone(creator_evidence(row))
        self.assertNotIn("creatorIdentityEvidence",site_indexes.creator_bot_meta(row))
    def test_recovery(self):
        now=datetime(2026,12,16,6,tzinfo=timezone.utc)
        self.assertTrue(needed({"lastCheckAt":"2026-12-16T02:00:00Z"},"workflow_run",now))
        self.assertFalse(needed({"lastCheckAt":"2026-12-16T04:00:00Z"},"workflow_run",now))
        self.assertFalse(needed({},"workflow_run",now))
        self.assertFalse(needed({"lastCheckAt":"2026-12-16T07:00:00Z"},"workflow_run",now))
        self.assertTrue(needed({},"workflow_dispatch",now))
