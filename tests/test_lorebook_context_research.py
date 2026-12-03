import json
import re
import sys
import unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"scripts"))
from lorebook_context_research import combined_estimate, exact_keyword_candidates, metadata_sample, evidence

FIXTURES = json.loads((ROOT/"data/lorebook-context-fixtures.json").read_text(encoding="utf-8"))

def entry(id, n, day, content="same"):
    return {"id":id,"estimatedTokens":n,"createdAt":f"2026-01-{day:02d}T00:00:00Z","content":content}

class CombinedLorebookTests(unittest.TestCase):
    def assert_subset(self, actual, expected):
        for key, value in expected.items():
            self.assertIn(key, actual)
            if isinstance(value, dict):
                self.assert_subset(actual[key], value)
            else:
                self.assertEqual(actual[key], value, key)

    def test_portable_fixture_contract(self):
        self.assertEqual(FIXTURES["schemaVersion"], 1)
        self.assertEqual(FIXTURES["contract"], "spicychat-lorebook-context-fixtures-v1")
        self.assertIs(FIXTURES["synthetic"], True)
        ids = [c["id"] for group in ("allocationCases", "errorCases", "lexicalCases", "placeholderCases") for c in FIXTURES[group]]
        self.assertEqual(len(set(ids)), len(ids))
        self.assertLess((ROOT/"data/lorebook-context-fixtures.json").stat().st_size, 65536)

    def test_portable_allocation_vectors(self):
        for case in FIXTURES["allocationCases"]:
            with self.subTest(case=case["id"]):
                actual = combined_estimate(case["attachments"], **case["options"])
                self.assert_subset(actual, FIXTURES["commonExpected"])
                self.assert_subset(actual, case["expected"])
                self.assertEqual(sum(actual["originPayloadTokens"].values()), actual["entryPayloadTokens"])
                if actual["selectedPayloadTokens"] is not None:
                    self.assertEqual(sum(actual["selectedOriginPayloadTokens"].values()), actual["selectedPayloadTokens"])
                self.assertIsNone(actual["nativeVerifiedTokens"])

    def test_portable_error_vectors(self):
        for case in FIXTURES["errorCases"]:
            with self.subTest(case=case["id"]):
                with self.assertRaises(ValueError) as raised:
                    combined_estimate(case["attachments"], **case["options"])
                message = str(raised.exception)
                category = "conflicting-observations" if message.startswith("Conflicting ") else "invalid-scenario"
                self.assertEqual(category, case["expectedError"])

    def test_portable_lexical_vectors(self):
        for case in FIXTURES["lexicalCases"]:
            with self.subTest(case=case["id"]):
                matched = exact_keyword_candidates(case["attachments"], case["triggers"], lambda t: len(t.split()))
                self.assert_subset(combined_estimate(matched), case["expected"])

    def test_portable_placeholder_stage(self):
        # A test-only literal substitution stub, NOT a new runtime matcher/resolver.
        for case in FIXTURES["placeholderCases"]:
            with self.subTest(case=case["id"]):
                rendered = re.sub(r"\{\{(char|user)\}\}", lambda m:case["substitutions"][m.group(1)], case["template"])
                self.assertEqual(rendered, case["expectedRendered"])
                self.assertEqual(len(case["template"].split()), case["expectedLiteralTokens"])
                self.assertEqual(len(rendered.split()), case["expectedRenderedTokens"])
                row = {"id":case["entryId"], "content":rendered, "estimatedTokens":len(rendered.split()),"createdAt":"2026-01-01T00:00:00Z"}
                actual = combined_estimate([{"origin":case["origin"],"lorebookId":case["lorebookId"],"entries":[row]}],**case["options"])
                self.assert_subset(actual, case["expected"])
                self.assert_subset(actual, FIXTURES["commonExpected"])

    def test_portable_evidence_assertions(self):
        self.assert_subset(evidence(), FIXTURES["evidenceAssertions"])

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
