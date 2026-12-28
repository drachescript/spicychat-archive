import sys
from pathlib import Path
import unittest
from unittest.mock import Mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from bounded_archive_verification import allowed,audit
class BoundedVerificationTests(unittest.TestCase):
    def test_reserve_and_billing_hold(self):
        status={"selectedMode":"r2","r2ReadAllowed":True,"reasonCodes":[],
            "usage":{"classA":983000,"classB":500000},"limits":{"classAPause":995000,"classBReadDisable":6000000}}
        self.assertTrue(allowed(status))
        status["usage"]["classA"]=985000
        self.assertFalse(allowed(status))
        status["usage"]["classA"]=983000
        status["reasonCodes"]=["billing-reset-unverified"]
        self.assertFalse(allowed(status))
    def test_fixed_page_bound_and_no_raw_fields(self):
        store=Mock()
        store.bot_prefix="bots";store.bucket="test"
        store.key.side_effect=lambda *args:"/".join(args)
        store.s3.list_objects_v2.return_value={"Contents":[{"Key":"00/00000000-0000-0000-0000-000000000000.json"}]}
        def get_json(key,default):
            if key=="indexes/lorebooks.json":
                return {"lorebooks":[{"id":"abc123456789012345678901","status":"public"},{"id":"00000000-0000-0000-0000-000000000000","status":"not-public"}]}
            return {"detail":{"entries":[{"content":"x"*101}]},"lastKnown":{"name":"not exported"}}
        store.get_json.side_effect=get_json
        report=audit(store)
        self.assertEqual(store.s3.list_objects_v2.call_count,8)
        self.assertEqual(store.get_json.call_count,11)
        self.assertEqual(report["bots"]["isNsfwUnknown"],8)
        self.assertEqual(report["lorebooks"]["entriesOver100Chars"],2)
        self.assertNotIn("not exported",str(report))
        store.put_json.assert_not_called()

    def test_repair_requires_matching_identity_and_explicit_opt_in(self):
        store=Mock()
        store.bot_prefix="bots";store.bucket="test"
        store.key.side_effect=lambda *args:"/".join(args)
        ident="00000000-0000-0000-0000-000000000000"
        key="bots/00/"+ident+".json"
        store.bot_key.return_value=key
        store.s3.list_objects_v2.side_effect=[{"Contents":[{"Key":key}]}]+[{"Contents":[]}]*7
        legacy={"id":ident,"current":{"qol-bot-status-import":{"personality":"not verified"}},"lastKnown":{"personality":"not verified"}}
        store.get_json.side_effect=lambda k,d: {"lorebooks":[]} if k=="indexes/lorebooks.json" else legacy
        result=audit(store,repair_legacy=True)
        self.assertEqual(result["bots"]["legacyRecordsRepaired"],1)
        self.assertEqual(store.put_json.call_count,1)
        self.assertNotIn("not verified",str(store.put_json.call_args))
        store.flush_usage.assert_called_once_with(force=True)
