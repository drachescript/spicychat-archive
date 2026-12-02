import sys
import unittest
from pathlib import Path
from unittest.mock import Mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import rulebook_continuity_research as r

A="493221f1-5dac-500d-b705-fd3b4dd56643"
B="f747df21-144c-48a8-8aac-ca2ef8f58e43"
C="a21710ec-3a34-4e45-aa62-d291bbee5744"
def listing(id,visibility="shared",saved=True):
    return {"id":id,"status":"public","definitionVisibility":visibility,
            "contentSaved":saved,"name":"Story continuity","description":"Persistent scene state and NPC player agency"}

class RulebookResearchTests(unittest.TestCase):
    def test_private_never_lead_or_read_unknown_never_read(self):
        index={"lastScanComplete":True,"publicNow":3,"totalListingsObserved":3,
               "rulebooks":[listing(A),listing(B,"private"),listing(C,"unknown")]}
        store=Mock()
        store.key.side_effect=lambda *parts:"/".join(parts)
        store.get_json.return_value={"id":A,"status":{"current":"public"},
            "listing":{"definition_visibility":"shared"},
            "publicDefinition":{"visibility":"shared","meters":[{"type":"text","tellModel":True,"raises":["SECRET SAMPLE"]}]}}
        out=r.report(store,index,{})
        self.assertEqual(out["coverage"]["definitionsInspected"],1)
        self.assertEqual({c["id"] for c in out["candidates"]},{A,C})
        store.get_json.assert_called_once_with("rulebooks/49/"+A+".json",None)
        self.assertNotIn("SECRET SAMPLE",str(out))
        self.assertEqual(out["definitionObservations"][0]["reliability"]["nativePlaytest"]["status"],"unknown")
    def test_current_private_record_fails_closed(self):
        store=Mock()
        store.key.side_effect=lambda *p:"/".join(p)
        store.get_json.return_value={"id":A,"status":{"current":"public"},
            "listing":{"definition_visibility":"private"},
            "publicDefinition":{"visibility":"shared","meters":[{"raises":["old"]}]}}
        out=r.report(store,{"lastScanComplete":True,"publicNow":1,"totalListingsObserved":1,"rulebooks":[listing(A)]},{})
        self.assertEqual(out["coverage"]["definitionsInspected"],0)
    def test_evidence_is_independent_and_version_bound(self):
        d={"meters":[]}
        receipt={"definitionSha256":r.canonical_digest(d),"nativeImport":{
            "status":"passed","method":"native readback","source":"reviewed evidence","scope":"one import","observedAt":"2026-12-01"}}
        self.assertEqual(r.reliability(d,receipt)["nativeImport"]["status"],"passed")
        self.assertEqual(r.reliability(d,receipt)["schemaValidation"]["status"],"unknown")
        self.assertEqual(r.reliability({"meters":[{}]},receipt)["nativeImport"]["status"],"unknown")
    def test_structural_observation_not_runtime_proof(self):
        d={"meters":[{"type":"text","tellModel":True},{"type":"journal","rules":[{"instruction":"Keep state"},{"instruction":"Keep state"}]}],
           "combinedRules":[{"conditions":[{"meter":"m1"}],"instruction":"Keep state"}]}
        s=r.structural_summary(d)
        self.assertEqual(s["counts"]["textTellModelEnabled"],1)
        self.assertEqual(s["counts"]["repeatedExactInfluenceTexts"],2)
        self.assertEqual(s["alwaysActiveInstructionCoverage"],"not-evaluated")
    def test_partial_index_rejected(self):
        with self.assertRaises(ValueError):r.report(Mock(),{"lastScanComplete":False,"rulebooks":[]},{})

    def test_profile_review_prioritizes_portable_and_never_authorizes_fetch(self):
        a=r.candidate({**listing(A,"unknown",False),"name":"Universal Roleplay Engine"})
        b=r.candidate({**listing(B,"unknown",False),"name":"Character romance"})
        evidence={A:{"sourceUrl":a["sourceUrl"],"observedAt":"2026-12-02","outcome":"shared-export-available"}}
        plan=r.profile_review_plan([b,a],evidence)
        self.assertEqual(plan[0]["id"],A)
        self.assertEqual(plan[0]["nextAction"],"supply-authorized-export")
        self.assertEqual(plan[1]["reviewStatus"],"needs-native-profile-review")
        self.assertEqual(r.profile_review_plan([a],{A:{**evidence[A],"sourceUrl":"https://wrong.example"}})[0]["reviewStatus"],"needs-native-profile-review")

    def test_explicit_priority_candidates_precede_title_heuristic(self):
        first=r.PRIORITY_IDS[0]
        a=r.candidate({**listing(first,"unknown",False),"name":"Requested candidate","description":""})
        b=r.candidate({**listing(B,"unknown",False),"name":"Universal continuity"})
        self.assertEqual(r.profile_review_plan([b,a],{})[0]["id"],first)
        self.assertIsNone(r.candidate(listing(first,"private",False)))
    def test_efficiency_is_not_live_prompt_cost(self):
        d={"meters":[{"type":"journal","rules":[{"instruction":"Repeat"},{"instruction":"Repeat"}]},{"type":"text","tellModel":True}]}
        s=r.structural_summary(d)
        self.assertEqual(s["influenceTextCharacters"]["total"],12)
        self.assertEqual(s["influenceTextCharacters"]["unique"],6)
        self.assertEqual(s["influenceTextCharacters"]["exactDuplicateCharacters"],6)
        self.assertGreater(s["definitionCanonicalJsonBytes"],12)
        self.assertIsNone(s["nativeActivePromptTokens"])
