import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import publish_name_trends as trends


class NameTrendsTests(unittest.TestCase):
    def test_case_and_whitespace_normalization(self):
        self.assertEqual(trends.normal_name("  LUNA   "), "luna")
        self.assertEqual(trends.normal_name("Luna"), "luna")
        self.assertEqual(trends.normal_name("Ｌｕｎａ"), "luna")
        self.assertEqual(trends.normal_name(" Unknown Bot "), "")
        self.assertEqual(trends.normal_name(None), "")

    def test_aggregates_names_exact_titles_and_title_clues(self):
        text_shards = [
            {
                "a": ["Luna", "creator", False, 0, "", None],
                "b": ["luna ", "creator2", False, 0, "", None],
                "c": ["Dragon", "", False, 0, "", None],
                "d": ["Unknown bot", "", False, 0, "", None],
            }
        ]
        creator_shards = [
            {"creator": {
                "display": "creator",
                "bots": {
                    "a": {"name": "Luna", "title": "Your Werewolf Roommate", "tags": ["Fantasy", "fantasy"]},
                    "b": {"name": "luna", "title": "Your werewolf roommate", "tags": ["Fantasy"]},
                    "c": {"name": "Dragon", "title": "Arranged Marriage with a Vampire", "tags": ["Vampire"]},
                },
            }},
            {"someone": {"bots": {
                "a": {"title": "Old duplicate creator association"},
                "e": {"title": "Stranded on an Island", "tags": []},
            }}},
        ]
        stats, lookup = trends.aggregate(text_shards, creator_shards, "2026-10-16")
        self.assertEqual(stats["coverage"]["nameIndexedBots"], 4)
        self.assertEqual(stats["coverage"]["namedBots"], 3)
        self.assertEqual(stats["distinctNames"], 2)
        self.assertEqual(stats["oneUseNames"], 1)
        self.assertEqual(stats["topNames"][0]["count"], 2)
        self.assertEqual(lookup[trends.name_bucket("luna")]["luna"][1], 2)
        self.assertEqual(stats["coverage"]["titleIndexedBots"], 4)
        self.assertEqual(stats["topRepeatedTitles"][0]["count"], 2)
        self.assertEqual(stats["topRepeatedTitles"][0]["value"], "Your Werewolf Roommate")
        scenarios = {x["label"]: x["count"] for x in stats["titleSituations"]}
        self.assertEqual(scenarios["Roommates / living together"], 2)
        self.assertEqual(scenarios["Werewolves"], 2)
        self.assertEqual(scenarios["Arranged / forced marriage"], 1)
        self.assertEqual(scenarios["Vampires"], 1)
        self.assertEqual(scenarios["Stranded / trapped"], 1)

    def test_missing_shard_rejected_without_silent_partial_statistics(self):
        store = MagicMock()
        store.get_json.return_value = None
        with self.assertRaisesRegex(RuntimeError, "Missing/incompatible"):
            list(trends._read_shards(store, "text-search", 1))

    def test_publishing_writes_shards_before_summary(self):
        store = MagicMock()
        store.key.side_effect = lambda *parts: "/".join(parts)
        lookup = {f"{i:02x}": {} for i in range(trends.NAME_SHARDS)}
        overview = {"schemaVersion": 1}
        trends.publish(store, overview, lookup)
        self.assertEqual(store.put_json.call_count, 65)
        self.assertEqual(
            store.put_json.call_args_list[-1].args[0],
            "indexes/name-trends.json",
        )
        store.flush_usage.assert_called_once_with(force=True)


    def test_full_catalog_matches_all_counts_and_excludes_ids(self):
        stats, lookup = trends.aggregate(
            [{"a": ["Luna", "creator"], "b": ["Ｌｕｎａ", "other"], "c": ["Dragon"], "d": ["Unknown"]}],
            [], "2026-12-13T00:00:00Z")
        full = trends.full_catalog(stats, lookup)
        self.assertEqual(full["names"], [["dragon", "Dragon", 1], ["luna", "Luna", 2]])
        self.assertEqual(full["distinctNames"], 2)
        self.assertEqual(full["oneUseNames"], 1)
        self.assertEqual(full["generatedAt"], stats["generatedAt"])
        store = MagicMock()
        store.key.side_effect = lambda *parts: "/".join(parts)
        trends.publish(store, stats, lookup, include_full=True)
        self.assertEqual(store.put_json.call_count, 66)
        self.assertEqual(store.put_json.call_args.args[0], trends.FULL_CATALOG_KEY)
        store.get_json.assert_not_called()
        with self.assertRaises(ValueError):
            trends.full_catalog(stats, {})
        stats["distinctNames"] = 3
        with self.assertRaises(ValueError):
            trends.full_catalog(stats, lookup)

    def test_full_catalog_guard_and_suppression(self):
        from datetime import datetime, timezone
        from unittest.mock import patch
        now = datetime(2026, 12, 13, tzinfo=timezone.utc)
        status = {"checkedAt": "2026-12-13T00:00:00Z", "selectedMode": "r2",
                  "r2ReadAllowed": True, "usage": {"classA": 743959, "classB": 2497955,
                  "storageBytes": 5464287812}, "limits": {"classAPause": 950000,
                  "classBPause": 6000000, "storagePauseBytes": 9400000000}}
        self.assertTrue(trends.full_catalog_allowed(status, now))
        self.assertFalse(trends.full_catalog_allowed({}, now))
        self.assertFalse(trends.full_catalog_allowed({**status, "checkedAt": "2026-12-12T00:00:00Z"}, now))
        self.assertFalse(trends.full_catalog_allowed({**status, "usage": {**status["usage"], "classA": 890000}}, now))
        with patch.object(trends, "suppressed", side_effect=lambda v: v == "hidden"):
            stats, lookup = trends.aggregate([{"hidden": ["Hidden"], "ok": ["Visible"]}], [], "now")
            self.assertEqual(trends.full_catalog(stats, lookup)["names"], [["visible", "Visible", 1]])


if __name__ == "__main__":
    unittest.main()
