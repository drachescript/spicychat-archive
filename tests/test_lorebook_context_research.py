import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from lorebook_context_research import combined_estimate, exact_keyword_candidates, metadata_sample

def entry(id, n, day, content="same"):
    return {"id":id,"estimatedTokens":n,"createdAt":f"2026-01-{day:02d}T00:00:00Z","content":content}
def attachment(origin, book, *entries):
    return {"origin":origin,"lorebookId":book,"entries":list(entries)}

class CombinedLorebookTests(unittest.TestCase):
    def test_identity_not_content_and_origin_totals(self):
        x=entry("a",10,1)
        rows=[attachment("persona","book",x,entry("b",10,2)),
              attachment("chatbot","book",x),attachment("chatbot","other",x)]
        r=combined_estimate(rows,budget=25)
        self.assertEqual(r["entryPayloadTokens"],30)
        self.assertEqual(r["identityDuplicatesRemoved"],1)
        self.assertEqual(r["originPayloadTokens"],{"personaOnly":10,"chatbotOnly":10,"bothOrigins":10})
        self.assertEqual(r["selectionStatus"],"overflow-precedence-unknown")
        self.assertIsNone(r["nativeVerifiedTokens"])
        self.assertIsNone(r["estimatedTotalTokens"])
    def test_older_newer_scenarios_and_overhead(self):
        rows=[attachment("persona","a",entry("x",8,1)),attachment("chatbot","b",entry("y",8,2))]
        a=combined_estimate(rows,budget=10,separator_overhead=2,precedence="older-first")
        b=combined_estimate(rows,budget=10,separator_overhead=2,precedence="newer-first")
        self.assertEqual(a["selectedOriginPayloadTokens"]["personaOnly"],8)
        self.assertEqual(b["selectedOriginPayloadTokens"]["chatbotOnly"],8)
        self.assertEqual(a["estimatedTotalTokens"],18)
        self.assertEqual(a["selectedPayloadTokens"],8)
    def test_overhead_larger_than_budget_and_dedup_comparison(self):
        self.assertEqual(combined_estimate([],budget=1,separator_overhead=2)["selectionStatus"],"assumed-overhead-exceeds-budget")
        x=entry("x",8,1)
        rows=[attachment("persona","a",x),attachment("chatbot","a",x)]
        self.assertEqual(combined_estimate(rows,identity_dedup=False)["entryPayloadTokens"],16)
        self.assertEqual(combined_estimate(rows)["entryPayloadTokens"],8)
    def test_missing_identity_and_ties_not_inferred(self):
        x={"estimatedTokens":8,"content":"same"}
        rows=[attachment("persona","a",x),attachment("chatbot","a",x)]
        r=combined_estimate(rows,budget=8,precedence="older-first")
        self.assertEqual(r["matchedEntries"],2)
        self.assertIsNone(r["selectedEntries"])
        self.assertEqual(r["entriesWithoutIdentity"],2)
        tied=[attachment("persona","a",entry("x",8,1)),attachment("chatbot","b",entry("y",8,1))]
        self.assertIsNone(combined_estimate(tied,budget=8,precedence="newer-first")["selectedEntries"])
    def test_multiple_keyword_hits_match_once_and_overlap(self):
        rows=[attachment("persona","a",{"id":"x","content":"one two","keywords":["Gate","road"]}),
              attachment("chatbot","b",{"id":"y","content":"one two","keywords":["gate"]})]
        selected=exact_keyword_candidates(rows,["gate","road"],lambda t:len(t.split()))
        r=combined_estimate(selected)
        self.assertEqual(r["matchedEntries"],2)
        self.assertEqual(r["entryPayloadTokens"],4)
    def test_conflicting_identity_not_silently_merged(self):
        rows=[attachment("persona","a",entry("x",8,1,"one")),attachment("chatbot","a",entry("x",8,1,"two"))]
        with self.assertRaises(ValueError):combined_estimate(rows)
    def test_metadata_preserves_unknown_and_detects_observed_order_change(self):
        a=entry("a",2,1);b=entry("b",2,2)
        a["updatedAt"]="2026-01-01T00:00:00Z"
        first={"entries":[a,b],"archiveEntryOrder":{"source":"public-entry-search-returned-hits","positions":[0,1]}}
        second={"entries":[{**a,"updatedAt":"2026-01-03T00:00:00Z"},b],"archiveEntryOrder":{"source":"public-entry-search-returned-hits","positions":[1,0]}}
        r=metadata_sample({"detail":second,"versions":[{"source":"typesense:lorebooks_public","snapshot":s} for s in (first,second)]})
        self.assertEqual(r["entriesWithNativeCreationTime"],2)
        self.assertEqual(r["entriesWithNativeModificationTime"],1)
        self.assertEqual(r["historicalChangedObservedOrders"],1)
        self.assertEqual(r["historicalChangedModificationValues"],1)
        self.assertEqual(r["historicalChangedCreationValues"],0)
