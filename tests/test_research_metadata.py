import copy
import sys
from pathlib import Path
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import research_metadata as r

ID="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
ID2="aabbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
AT="2026-12-01T00:00:00Z"
LATER="2026-12-02T00:00:00Z"
def fixture():
    return {"id":ID,"status":{"current":"public"},"availabilityHistory":[{"status":"public","source":"typesense","from":AT}],
        "current":{"character-api":{"visibility":"public","name":"Historical","greeting":"Hello","persona":"Public definition","tags":["Tag"],"scenario":""}},
        "sources":{"character-api":{"lastSeenAt":AT}},
        "lastKnown":{"title":"UNATTRIBUTED","scenario":"UNATTRIBUTED"},
        "fieldHistory":[{"path":"name","source":"typesense","at":AT,"from":"PRIVATE","to":"Historical"},
                         {"path":"title","source":"character-api","at":"2026-11-01T00:00:00Z","to":"PRIVATE"},
                         {"path":"title","source":"qol-bot-status-import","at":AT,"to":"PRIVATE"}]}
class Reader:
    def __init__(self,data):self.data=data;self.calls=[]
    def get(self,url):
        self.calls.append(url)
        return self.data.get(url,("not-found",None))
class Tests(unittest.TestCase):
    def test_projection_excludes_unattributed_values(self):
        x=r.project_record(ID,fixture())
        self.assertEqual(x["fields"]["name"]["historicalValue"]["value"],"Historical")
        self.assertEqual(x["fields"]["scenario"]["state"],"explicitly-empty")
        self.assertEqual(x["fields"]["title"]["state"],"not-exposed")
        self.assertNotIn("PRIVATE",str(x));self.assertNotIn("UNATTRIBUTED",str(x))
        self.assertEqual(x["availability"]["currentVerified"],"unknown")
    def test_visibility_and_source_gate(self):
        for status in ("private","unverified-import","unknown"):
            f=fixture();f["status"]["current"]=status
            self.assertIsNone(r.project_record(ID,f))
        f=fixture();del f["current"]["character-api"]["visibility"]
        self.assertIsNone(r.project_record(ID,f)["fields"]["personality"]["historicalValue"])
    def test_preserve_previous_public_value_only_on_loss(self):
        f=fixture();incoming={"visibility":"public","name":"Historical","scenario":""}
        self.assertTrue(r.preserve_disappearing_fields(f,incoming,"character-api"))
        f["current"]["character-api"]=incoming;f["sources"]["character-api"]["lastSeenAt"]=LATER
        x=r.project_record(ID,f)
        self.assertEqual(x["fields"]["personality"]["state"],"historical-fallback")
        self.assertEqual(x["fields"]["personality"]["historicalValue"]["observedAt"],"2026-12-01T00:00:00Z")
        self.assertEqual(x["fields"]["personality"]["historicalValue"]["value"],"Public definition")
        self.assertFalse(r.preserve_disappearing_fields(f,incoming,"character-api"))
        f=fixture();del f["current"]["character-api"]["visibility"]
        self.assertFalse(r.preserve_disappearing_fields(f,incoming,"character-api"))
        self.assertNotIn("publicRecovery",f)
    def test_conflicting_ties(self):
        f=fixture();f["current"]["typesense"]={"name":"Different"};f["sources"]["typesense"]={"lastSeenAt":AT}
        x=r.project_record(ID,f)["fields"]["name"]
        self.assertTrue(x["conflicting"]);self.assertIsNone(x["historicalValue"])
    def test_associations_not_current(self):
        x=r.project_record(ID,fixture())
        r.attach_relationships(x,{"schemaVersion":1,"observations":[{"bot":{"id":ID},"book":{"type":"lorebook","id":None,"name":"Book"},"observedAt":AT,"evidence":["bot-profile"]}]})
        self.assertEqual(x["associations"]["currentVerified"],"unknown")
        self.assertEqual(len(x["associations"]["historicalObservations"]),1)
    def test_dedup_and_locator_batch(self):
        f=fixture();g=copy.deepcopy(f);g["id"]=ID2
        key="discovery/shards/2026-12-01/010101-"+"a"*32+".json"
        rd=Reader({r.SITE+"data/runtime.json":("ok",{"storageMode":"r2","r2ReadAllowed":True,"publicDataBaseUrl":r.DATA.rstrip("/")}),
                   r.DATA+"indexes/discovery/aa.json":("ok",{"schemaVersion":1,"prefix":"aa","bots":{ID:key,ID2:key}}),
                   r.DATA+key:("ok",{"schemaVersion":1,"records":{ID:f,ID2:g}})})
        result=r.recover([ID,ID2,ID],rd,relationships=False)
        self.assertEqual(len(result),2);self.assertEqual(len(rd.calls),5)
        self.assertEqual(result[ID]["fields"]["greeting"]["historicalValue"]["origin"],"immutable-discovery-shard")
        summary=r.summarize({r.COHORTS[0]:[ID,ID2],r.COHORTS[1]:[ID]},result)
        self.assertEqual(summary["overlap"],1)
        self.assertEqual(summary["cohorts"][r.COHORTS[0]]["fields"]["name"]["recovered"],2)
    def test_failed_read_not_deletion_and_guard(self):
        rd=Reader({r.SITE+"data/runtime.json":("ok",{"storageMode":"r2","r2ReadAllowed":True,"publicDataBaseUrl":r.DATA.rstrip("/")}),r.DATA+"bots/aa/"+ID+".json":("fetch-failed",None)})
        x=r.recover([ID],rd,relationships=False)[ID]
        self.assertEqual(x["fields"]["name"]["state"],"fetch-failed")
        self.assertEqual(x["availability"]["currentVerified"],"unknown")
        self.assertEqual(len(rd.calls),2)
        with self.assertRaises(ValueError):r.recover([ID],Reader({}))
    def test_private_input_refused(self):
        for d in ({"failedCharacterIds":[ID],"unresolvedNameIds":[],"messages":[]},{"failedCharacterIds":["not-id"],"unresolvedNameIds":[]}):
            with self.assertRaises(ValueError):r.parse_input(d)
        self.assertEqual(r.parse_input({"failedCharacterIds":[ID,ID],"unresolvedNameIds":[ID]})["failedCharacterIds"],[ID])

    def test_suppressed_ids_never_read_or_project(self):
        from unittest.mock import patch
        rd=Reader({r.SITE+"data/runtime.json":("ok",{"storageMode":"r2","r2ReadAllowed":True,"publicDataBaseUrl":r.DATA.rstrip("/")})})
        with patch.object(r,"suppressed",side_effect=lambda v:v==ID):
            self.assertIsNone(r.project_record(ID,fixture()))
            self.assertFalse(r.preserve_disappearing_fields(fixture(),{},"character-api"))
            x=r.recover([ID],rd,relationships=False)[ID]
            self.assertEqual(x["result"],"suppressed")
            self.assertEqual(len(rd.calls),1)
