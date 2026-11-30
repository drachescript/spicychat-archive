"""Complete per-ID inventory: audit actual storage, not the arithmetic public gap."""
import sys
import unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import audit_discovery_ids as audit


class FakeS3:
    def __init__(self, pages):
        self.pages = list(pages)
        self.calls = []

    def list_objects_v2(self, **kwargs):
        self.calls.append(kwargs)
        if not self.pages:
            raise AssertionError("Called beyond final inventory page")
        return self.pages.pop(0)


class FakeStore:
    bucket = "spicychat-archive"
    bot_prefix = "bots"
    def __init__(self, pages):
        self.s3 = FakeS3(pages)
    def bot_key(self, bot_id):
        compact = bot_id.replace("-", "").lower()
        return f"bots/{compact[:2] if len(compact) >= 2 else '__'}/{bot_id}.json"


def botkey(bot_id):
    return f"bots/{bot_id[:2]}/{bot_id}.json"


class CompleteIDInventoryTests(unittest.TestCase):
    def test_full_paginated_r2_inventory_requires_all_pages(self):
        store = FakeStore([
            {"Contents": [{"Key": botkey("aa00")}, {"Key": botkey("bb11")}],
             "IsTruncated": True, "NextContinuationToken": "NEXT"},
            {"Contents": [{"Key": botkey("cc22")}, {"Key": "bots/xx/not-a-bot.tmp"},
                          {"Key": "bots/xx/not-canonical.json"}], "IsTruncated": False},
        ])
        ids, summary = audit.inventory_bot_file_ids(store, max_pages=2)
        self.assertEqual(ids, {"aa00", "bb11", "cc22"})
        self.assertEqual(summary["r2ListPages"], 2)
        self.assertEqual(summary["r2KeysVisitedUnderBotPrefix"], 5)
        self.assertEqual(summary["ignoredNoncanonicalBotKeys"], 2)
        self.assertEqual(store.s3.calls[0]["Prefix"], "bots/")
        self.assertEqual(store.s3.calls[1]["ContinuationToken"], "NEXT")

    def test_fail_closed_when_listing_incomplete(self):
        store = FakeStore([{"Contents": [], "IsTruncated": True}])
        with self.assertRaisesRegex(RuntimeError, "continuation token"):
            audit.inventory_bot_file_ids(store)
        store = FakeStore([
            {"Contents": [], "IsTruncated": True, "NextContinuationToken": "stuck"},
            {"Contents": [], "IsTruncated": True, "NextContinuationToken": "stuck"},
        ])
        with self.assertRaisesRegex(RuntimeError, "progressing continuation token"):
            audit.inventory_bot_file_ids(store)
        store = FakeStore([
            {"Contents": [{"Key": botkey("aa00")}], "IsTruncated": True, "NextContinuationToken": "MORE"},
        ])
        with self.assertRaisesRegex(RuntimeError, "refusing to publish partial audit"):
            audit.inventory_bot_file_ids(store, max_pages=1)

    def test_three_source_classification_counts_membership_without_guessing_deletion(self):
        # "a" present everywhere; "b" observed+indexed but missing file;
        # "c" observed+file but not indexed; "d" observed only;
        # "e" indexed+stored but never discovered;
        # "f" stored only; "g" indexed only.
        report = audit.build_audit(
            ["a", "b", "c", "d"], ["a", "b", "e", "g"], ["a", "c", "e", "f"],
            at="2026-10-23T12:00:00Z",
            listing={"r2ListPages": 10},
            archive_snapshot_at="2026-10-23T09:00:00Z",
        )
        expected = {
            "observedDiscoveryIds": 4,
            "materializedIndexIds": 4,
            "storedBotFileIds": 4,
            "presentInAllThree": 1,
            "observedWithStoredFile": 2,
            "observedWithoutStoredFile": 2,
            "observedAndIndexedWithoutStoredFile": 1,
            "observedWithoutIndexButWithStoredFile": 1,
            "observedWithoutIndexAndWithoutStoredFile": 1,
            "indexedWithoutDiscovery": 2,
            "indexedWithoutStoredFile": 2,
            "indexedWithoutDiscoveryButStored": 1,
            "storedFileWithoutDiscovery": 2,
            "storedFileWithoutIndex": 2,
        }
        for key, value in expected.items():
            self.assertEqual(report[key], value, key)
        self.assertEqual(report["observedWithoutStoredFileExamples"], ["b", "d"])
        self.assertEqual(report["storedFileWithoutDiscoveryExamples"], ["e", "f"])
        self.assertEqual(report["indexedWithoutStoredFileExamples"], ["b", "g"])
        self.assertTrue(report["complete"])
        self.assertTrue(report["readOnly"])
        self.assertTrue(report["notLiveStatusVerification"])
        self.assertTrue(report["notAnExplanationOfPublicCountGap"])

    def test_empty_complete_inventory_is_valid_and_not_mislabeled(self):
        store = FakeStore([{"Contents": [], "IsTruncated": False}])
        ids, listing = audit.inventory_bot_file_ids(store)
        self.assertEqual(ids, set())
        self.assertEqual(listing["r2ListPages"], 1)
        report = audit.build_audit([], [], [], at="2026-10-23T12:00:00Z")
        self.assertEqual(report["storedBotFileIds"], 0)
        self.assertEqual(report["observedWithoutStoredFile"], 0)

    def test_case_deduplication_keeps_one_record_per_id(self):
        report = audit.build_audit(["ABC", "abc", "xyz"], ["ABC"], ["AbC", "XYZ"],
                                   at="2026-10-23T12:00:00Z")
        self.assertEqual(report["observedDiscoveryIds"], 2)
        self.assertEqual(report["storedBotFileIds"], 2)
        self.assertEqual(report["presentInAllThree"], 1)

    def test_no_character_writes_or_deletions(self):
        source = (ROOT / "scripts" / "audit_discovery_ids.py").read_text(encoding="utf-8")
        self.assertNotIn("save_bot(", source)
        self.assertNotIn("delete_objects(", source)
        self.assertNotIn("save_discovery_order(", source)
        self.assertNotIn("mark_deleted(", source)
        self.assertIn('store.key("indexes", "discovery-id-audit.json")', source)


if __name__ == "__main__":
    unittest.main()


class AvailabilityBreakdownTests(unittest.TestCase):
    def test_exact_overlap_not_global_subtraction(self):
        report = audit.build_audit(["a","b","c","d"], ["a","b","x"], ["a","d"],
                                   at="2026-11-29T00:00:00Z", unavailable=["a","b","y"])
        self.assertEqual(report["availabilityBreakdown"], {
            "source":"saved-authoritative-unavailable-index",
            "observedMissingConfirmedUnavailable":1,
            "observedMissingNotConfirmedUnavailable":1,
            "indexedMissingConfirmedUnavailable":1,
            "indexedMissingNotConfirmedUnavailable":1,
            "observedStoredConfirmedUnavailable":1,
        })

    def test_storage_sizes_and_count_gap_are_evidence_only(self):
        store=FakeStore([{"Contents":[{"Key":botkey("aa00"),"Size":123},{"Key":botkey("bb11"),"Size":456}],"IsTruncated":False}])
        ids,listing=audit.inventory_bot_file_ids(store)
        self.assertEqual(listing["canonicalBotStoredBytes"],579)
        self.assertEqual(listing["canonicalBotObjectsWithSize"],2)
        r={"observedDiscoveryIds":100}
        m={"totalBots":100,"publicIndexBots":90,"deletedBots":8,"missingBots":1}
        d=audit.public_count_diagnostic(r,m)
        self.assertEqual(d["signedDifference"],2)
        self.assertFalse(d["isIdentifiedIDList"])
        self.assertIsNone(audit.public_count_diagnostic(r,{**m,"totalBots":101})["signedDifference"])
