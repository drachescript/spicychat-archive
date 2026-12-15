import unittest
from unittest.mock import patch
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import sc_collaboration_probe as p
import sc_observation_draft as d

ID="12345678-1234-1234-1234-123456789abc"
class CollaborationTests(unittest.TestCase):
    def test_public_aggregate_only(self):
        row={"character_id":ID,"type":"META","visibility":"public","greeting":"private fixture text","creator_username":"fixture","rating_score":1.1,"avatar_url":"x.webp"}
        s,rows=p.page_result({"found":1,"hits":[{"document":row}]})
        self.assertEqual(s["unique"],1)
        a=p.describe(rows)
        self.assertEqual(a["greeting"]["nonempty"],1)
        self.assertEqual(a["rating"]["above-one-through-five"],1)
        self.assertEqual(a["avatar"]["bare-filename"],1)
        self.assertNotIn(ID,str(a));self.assertNotIn("private fixture text",str(a))
        with patch.object(p,"suppressed",return_value=True):self.assertEqual(p.page_result({"found":1,"hits":[{"document":row}]})[0]["eligible"],0)
        self.assertEqual(p.page_result({"code":429,"error":"anything"})[0]["status"],"search-error")
    def test_interop_no_persistence(self):
        row={"schemaVersion":1,"contract":d.CONTRACT,"characterId":ID,"characterType":"STANDARD","observedAt":"2026-12-01T00:00:00Z","receivedAt":"2026-12-15T00:00:00Z","source":{"project":"sc-creators","upstream":"spicychat-typesense","collection":"public_characters_alias"},"metrics":{"num_messages":0,"rating_score":1},"visibilityEvidence":"public-index"}
        now="2026-12-16T00:00:00Z"
        result=d.preview([row,row|{"receivedAt":"2026-12-15T12:00:00Z"},row|{"metrics":{"num_messages":1}},row|{"private":True},row|{"metrics":{"num_messages":None}}],now)
        self.assertEqual(result,{"received":5,"uniqueObservations":2,"duplicates":1,"conflicts":1,"rejected":2,"persisted":0})
        with patch.object(d,"suppressed",return_value=True):self.assertEqual(d.preview([row],now)["rejected"],1)
        self.assertEqual(d.preview([row|{"observedAt":"2026-12-16T00:00:00Z"}],now)["rejected"],1)
