import sys
import unittest
from copy import deepcopy
from unittest.mock import patch
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import import_bot_status as imp


class BotStatusImportTests(unittest.TestCase):
    def test_empty_inbox_returns_before_loading_or_flushing_archive_indexes(self):
        from unittest.mock import MagicMock
        store = MagicMock()
        store.is_migrated.return_value = True
        with patch.object(imp, "R2ArchiveStore") as store_class, \
             patch.object(imp.legacy, "load_config", return_value={"storage": {"mode": "r2"}}), \
             patch.object(imp, "list_inbox", return_value=[]) as list_pending, \
             patch.object(imp, "write_summary") as summary, \
             patch.object(sys, "argv", ["import_bot_status.py", "--inbox"]):
            store_class.credentials_present.return_value = True
            store_class.return_value = store
            self.assertEqual(imp.main(), 0)
            list_pending.assert_called_once_with(store, imp.MAX_BUNDLES_PER_RUN)
            store.load_state.assert_not_called()
            store.load_discovery_order.assert_not_called()
            store.save_state.assert_not_called()
            store.save_discovery_order.assert_not_called()
            summary.assert_called_once()

    def test_sanitizer_drops_chat_and_extension_private_fields(self):
        snapshot = {
            "id": "abc",
            "name": "Test Bot",
            "personality": "public-ish saved character data",
            "messages": [{"role": "user", "content": "private chat"}],
            "cookies": "secret",
            "extensionSettings": {"x": True},
        }
        clean = imp.sanitize_snapshot(snapshot, "abc")
        self.assertEqual(clean["name"], "Test Bot")
        self.assertIn("persona", clean)
        self.assertNotIn("messages", clean)
        self.assertNotIn("cookies", clean)
        self.assertNotIn("extensionSettings", clean)

    def test_sanitizer_flattens_qol_bot_status_fields(self):
        snapshot = {
            "id": "abc",
            "snapshotAt": 123,
            "fields": {
                "name": "QoL Bot",
                "description": "Saved description",
                "greeting": "Hello",
                "personality": "Saved personality",
                "scenario": "Saved scenario",
                "exampleDialogues": "Example",
                "creator": "creator_name",
                "image": "https://cdn.nd-api.com/avatars/example.webp",
                "messageCount": 12345,
                "rating": 4.8,
                "tokenCount": 987,
            },
            "statusObservation": {
                "status": "unavailable",
                "httpStatus": 404,
            },
            "messages": [{"role": "user", "content": "must never import"}],
        }
        clean = imp.sanitize_snapshot(snapshot, "abc")
        self.assertEqual(clean["character_id"], "abc")
        self.assertEqual(clean["name"], "QoL Bot")
        self.assertEqual(clean["description"], "Saved description")
        self.assertEqual(clean["greeting"], "Hello")
        self.assertEqual(clean["persona"], "Saved personality")
        self.assertEqual(clean["scenario"], "Saved scenario")
        self.assertEqual(clean["dialogue"], "Example")
        self.assertEqual(clean["creator_username"], "creator_name")
        self.assertEqual(clean["avatar_url"], "https://cdn.nd-api.com/avatars/example.webp")
        self.assertEqual(clean["num_messages"], 12345)
        self.assertEqual(clean["rating_score"], 4.8)
        self.assertEqual(clean["token_count"], 987)
        self.assertNotIn("statusObservation", clean)
        self.assertNotIn("messages", clean)

    def test_new_import_is_not_marked_public(self):
        snapshot = {"character_id": "abc", "name": "Saved Bot"}
        record, changed, duplicate = imp.merge_snapshot(
            None, bot_id="abc", saved_at="2026-09-01T00:00:00Z", snapshot=snapshot
        )
        self.assertTrue(changed)
        self.assertFalse(duplicate)
        self.assertEqual(record["status"]["current"], "unverified-import")
        self.assertIsNone(record["status"]["lastVerifiedAt"])

    def test_existing_status_is_never_changed_by_import(self):
        existing = {
            "schemaVersion": 1,
            "id": "abc",
            "firstSeenAt": "2026-09-20T00:00:00Z",
            "lastSeenAt": "2026-09-28T00:00:00Z",
            "status": {"current": "deleted", "since": "2026-09-27T00:00:00Z", "lastVerifiedAt": "2026-09-28T00:00:00Z"},
            "sources": {},
            "current": {},
            "lastKnown": {"character_id": "abc", "name": "Current Name"},
            "fieldHistory": [],
            "availabilityHistory": [],
            "listings": {},
            "metrics": {"latest": {}, "history": []},
            "avatarArchive": {},
        }
        snapshot = {"character_id": "abc", "name": "Old Name", "personality": "Recovered personality"}
        record, changed, duplicate = imp.merge_snapshot(
            existing, bot_id="abc", saved_at="2026-09-10T00:00:00Z", snapshot=snapshot
        )
        self.assertTrue(changed)
        self.assertFalse(duplicate)
        self.assertEqual(record["status"]["current"], "deleted")
        self.assertEqual(record["lastKnown"]["name"], "Current Name")
        self.assertNotIn("personality", record["lastKnown"])
        self.assertEqual(record["firstSeenAt"], "2026-09-20T00:00:00Z")

    def test_duplicate_snapshot_is_idempotent(self):
        snapshot = {"character_id": "abc", "name": "Saved Bot"}
        record, _, _ = imp.merge_snapshot(
            None, bot_id="abc", saved_at="2026-09-01T00:00:00Z", snapshot=snapshot
        )
        again, changed, duplicate = imp.merge_snapshot(
            record, bot_id="abc", saved_at="2026-09-01T00:00:00Z", snapshot=snapshot
        )
        self.assertFalse(changed)
        self.assertTrue(duplicate)
        self.assertEqual(
            len(again["imports"]["qolBotStatus"]["snapshots"]), 1
        )

    def test_extracts_expected_extension_contract(self):
        payload = {
            "schemaVersion": 1,
            "kind": "spicychat-qol-bot-status-export",
            "exportedAt": "2026-09-28T18:00:00Z",
            "savedCopies": [
                {
                    "botId": "AAAAAAAA-AAAA-4AAA-8AAA-AAAAAAAAAAAA",
                    "savedAt": "2026-09-20T12:00:00Z",
                    "snapshot": {"name": "Bot", "personality": "P"},
                }
            ],
        }
        rows = list(imp.extract_entries(payload))
        self.assertEqual(len(rows), 1)
        bot_id, saved_at, snapshot = rows[0]
        self.assertEqual(bot_id, "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
        self.assertEqual(saved_at, "2026-09-20T12:00:00Z")
        self.assertEqual(snapshot["character_id"], "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
        self.assertEqual(set(snapshot), {"character_id"})

    def test_preload_uses_one_r2_read_per_unique_uncached_bot(self):
        class FakeStore:
            known_ids = {"a", "b"}
            _records = {"a": {"id": "a", "status": {"current": "deleted"}}}

            def __init__(self):
                self.get_calls = []

            def load_bot(self, bot_id):
                return deepcopy(self._records[bot_id])

            def bot_key(self, bot_id):
                return f"bots/{bot_id}.json"

            def get_json(self, key, default):
                self.get_calls.append(key)
                return {"id": key.split("/")[-1][:-5]}

        store = FakeStore()
        rows = [
            ("a", "2026-10-01", {}),
            ("b", "2026-10-01", {}),
            ("b", "2026-10-02", {}),
            ("missing", "2026-10-01", {}),
        ]
        loaded = imp._preload_existing_records(store, rows)
        self.assertEqual(store.get_calls, ["bots/b.json"])
        self.assertEqual(loaded["a"]["status"]["current"], "deleted")
        self.assertEqual(loaded["b"]["id"], "b")
        self.assertNotIn("missing", loaded)

    def test_multiple_snapshots_for_one_bot_merge_in_original_order(self):
        earlier = {"character_id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa", "name": "First"}
        current, _, _ = imp.merge_snapshot(
            None, bot_id="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa", saved_at="2026-10-01T00:00:00Z", snapshot=earlier
        )
        current["status"]["current"] = "deleted"

        class FakeStore:
            known_ids = {"aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"}
            _records = {}

            def __init__(self, record):
                self.record = deepcopy(record)
                self.reads = 0
                self.writes = 0

            def bot_key(self, bot_id):
                return f"bots/{bot_id}.json"

            def get_json(self, key, default):
                self.reads += 1
                return deepcopy(self.record)

            def save_bot(self, record):
                self.record = deepcopy(record)
                self.writes += 1

        store = FakeStore(current)
        payload = {"savedCopies": [
            {"botId": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa", "savedAt": "2026-10-02T00:00:00Z", "snapshot": {"name": "Second"}},
            {"botId": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa", "savedAt": "2026-10-03T00:00:00Z", "snapshot": {"name": "Third"}},
        ]}
        state = {}
        with patch.object(imp, "note_rich_field_record"), patch.object(imp, "note_site_record"):
            result = imp.process_payload(
                store, state, payload, received_at="2026-10-04T00:00:00Z"
            )
        self.assertEqual(store.reads, 1)
        self.assertEqual(store.writes, 2)
        self.assertEqual(result["updatedRecords"], 2)
        self.assertEqual(result["duplicates"], 0)
        self.assertEqual(store.record["status"]["current"], "deleted")
        self.assertEqual(
            len(store.record["imports"]["qolBotStatus"]["snapshots"]), 3
        )
        self.assertEqual(
            store.record["current"][imp.SOURCE]["character_id"], "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
        )

    def test_import_normalizes_aliases_without_discarding_public_fields(self):
        snapshot = {
            "character_id": "test",
            "name": "Kept name",
            "title": "Kept title",
            "description": "Kept description",
            "creator": "dragon_bot",
            "image": "avatars/test.png",
            "personality": "Original definition",
            "example_dialogue": "Original dialogue",
            "scenario": "Original scenario",
            "messages": [{"role": "user", "content": "private data"}],
        }
        clean = imp.sanitize_snapshot(snapshot, "test")
        self.assertEqual(clean["creator_username"], "dragon_bot")
        self.assertEqual(clean["avatar_url"], "https://cdn.nd-api.com/avatars/test.png?class=avatar256x256")
        self.assertEqual(clean["persona"], "Original definition")
        self.assertEqual(clean["dialogue"], "Original dialogue")
        self.assertEqual(clean["scenario"], "Original scenario")
        self.assertEqual(clean["description"], "Kept description")
        self.assertEqual(clean["title"], "Kept title")
        for alias in ("creator", "image", "personality", "example_dialogue", "messages"):
            self.assertNotIn(alias, clean)

    def test_canonical_fields_prefer_native_keys_over_import_aliases(self):
        clean = imp.sanitize_snapshot({
            "id": "test",
            "creator_username": "canonical",
            "creator": "old_name",
            "avatar_url": "https://cdn.nd-api.com/avatars/new.png",
            "image": "https://cdn.nd-api.com/avatars/old.png",
            "persona": "Canonical persona",
            "personality": "Old persona",
            "dialogue": "Canonical dialogue",
            "example_dialogues": "Old dialogue",
        }, "test")
        self.assertEqual(clean["creator_username"], "canonical")
        self.assertEqual(clean["avatar_url"], "https://cdn.nd-api.com/avatars/new.png")
        self.assertEqual(clean["persona"], "Canonical persona")
        self.assertEqual(clean["dialogue"], "Canonical dialogue")


if __name__ == "__main__":
    unittest.main()

