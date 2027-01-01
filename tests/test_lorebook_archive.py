import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import lorebook_archive as lorebooks


class LorebookArchiveTests(unittest.TestCase):
    def test_preview_refresh_is_not_a_meaningful_change(self):
        meta={"summary":{"entryContentCoverage":"suspected-preview"},"coverageCheckedAt":"2026-12-20T00:00:00Z"}
        self.assertFalse(lorebooks.coverage_recheck_due(meta,"2026-12-26T00:00:00Z"))
        self.assertTrue(lorebooks.coverage_recheck_due(meta,"2026-12-27T00:00:00Z"))
        rec={"versions":[{"source":"typesense:lorebooks_public","at":"2026-12-20T00:00:00Z","snapshot":{"entries":[{"id":"a","content":"x"*100}]}},{"source":"typesense:lorebooks_public","at":"2026-12-21T00:00:00Z","snapshot":{"entries":[{"id":"a","content":"x"*100+"more"}]}}]}
        self.assertIsNone(lorebooks.latest_public_book_content_change(rec))
        rec["versions"][-1]["snapshot"]["entries"][0]["content"]="y"*104
        self.assertIsNotNone(lorebooks.latest_public_book_content_change(rec))

    def test_public_snapshot_rejects_hidden_entries(self):
        detail={"entries":[{"id":"public","content":"visible"},{"id":"hidden","content":"hidden","hidden":True},{"id":"private","content":"private","visibility":"private"}]}
        self.assertEqual(lorebooks.public_snapshot({},detail)["entries"],[{"id":"public","content":"visible"}])

    def test_configure_lorebook_typesense_uses_scoped_public_key(self):
        class Response:
            ok = True
            content = b"{}"

            def json(self):
                return {
                    "typesenseConfig": {
                        "collectionNameLorebook": "lorebooks_public",
                        "apiKeyLorebook": "lorebook-key",
                        "collectionNameLorebookEntries": "lorebook_entries_public",
                        "apiKeyLorebookEntries": "entry-key",
                    }
                }

        class Session:
            def get(self, *args, **kwargs):
                return Response()

        class Client:
            typesense_key = "character-key"
            guest_user_id = "guest"
            timeout = 20
            session = Session()

            def _sleep(self):
                return None

        config = {
            "lorebooks": {},
            "character_api": {"country": "US"},
        }
        client = Client()
        key, collection, entry_key, entry_collection = (
            lorebooks.configure_lorebook_typesense(client, config)
        )

        self.assertEqual(key, "lorebook-key")
        self.assertEqual(collection, "lorebooks_public")
        self.assertEqual(entry_key, "entry-key")
        self.assertEqual(entry_collection, "lorebook_entries_public")
        self.assertEqual(client.typesense_key, "lorebook-key")
        self.assertEqual(config["lorebooks"]["typesense_collection"], "lorebooks_public")
        self.assertEqual(
            config["lorebooks"]["typesense_entries_collection"],
            "lorebook_entries_public",
        )
        self.assertEqual(config["lorebooks"]["typesense_entries_key"], "entry-key")

    def test_lorebook_search_uses_observed_public_fields(self):
        request = lorebooks.lorebook_search(
            {"lorebooks": {}},
            page=1,
            per_page=250,
        )
        self.assertEqual(request["collection"], "lorebooks_public")
        self.assertEqual(request["query_by"], "name,tags,lorebook_id")


    def test_lorebook_entry_search_uses_public_entry_collection(self):
        request = lorebooks.lorebook_entry_search(
            {
                "lorebooks": {
                    "typesense_entries_collection": "lorebook_entries_public",
                }
            },
            lorebook_id="book-1",
            page=1,
            per_page=250,
        )
        self.assertEqual(request["collection"], "lorebook_entries_public")
        self.assertEqual(request["query_by"], "name,keywords")
        self.assertEqual(request["filter_by"], "lorebook_id:=book-1")

    def test_fetch_public_detail_uses_entry_key_and_restores_lorebook_key(self):
        class Client:
            typesense_key = "lorebook-key"

            def __init__(self):
                self.keys = []

            def multi_search(self, searches):
                self.keys.append(self.typesense_key)
                return lorebooks.archive.HTTPResult(
                    True,
                    200,
                    data={
                        "results": [
                            {
                                "found": 1,
                                "hits": [
                                    {
                                        "document": {
                                            "id": "entry-1",
                                            "lorebook_id": "book-1",
                                            "name": "Dragon",
                                            "keywords": ["dragon"],
                                            "content": "Public lore",
                                            "sortPriority": 10,
                                        }
                                    }
                                ],
                            }
                        ]
                    },
                    url="https://ts-lb.nd-api.com/multi_search",
                )

        client = Client()
        result = lorebooks.fetch_public_detail(
            client,
            {
                "lorebooks": {
                    "typesense_entries_key": "entry-key",
                    "typesense_entries_collection": "lorebook_entries_public",
                }
            },
            {"id": "book-1", "name": "Book One", "num_entries": 1},
        )
        self.assertTrue(result.ok)
        self.assertEqual(client.keys, ["entry-key"])
        self.assertEqual(client.typesense_key, "lorebook-key")
        self.assertEqual(result.data["entries"][0]["content"], "Public lore")

    def test_preview_coverage_and_preservation(self):
        entries=[{"id":"1","content":"a"*100},{"id":"2","content":"b"*100}]
        self.assertEqual(lorebooks.entry_content_coverage(entries),"suspected-preview")
        self.assertEqual(lorebooks.entry_content_coverage(entries[:1]),"suspected-preview")
        previous={"entries":[{"id":"1","content":"a"*150}]}
        self.assertTrue(lorebooks.retain_longer_capture(previous,{"entries":entries}))
        self.assertFalse(lorebooks.retain_longer_capture(previous,{"entries":[{"id":"1","content":"x"*100}]}))

    def test_observed_entry_order_separate_from_archive_sort(self):
        entries = [{"id":"later","sortPriority":0,"createdAt":"2026-01-02"}, {"id":"earlier","sortPriority":9,"createdAt":"2026-01-01","updated_at":"2026-01-03","activationDuration":5}]
        rows, positions = lorebooks._stable_entry_sort(entries, include_positions=True)
        self.assertEqual([r["id"] for r in rows], ["earlier","later"])
        self.assertEqual(positions, [1,0])
        detail = {"id":"book-1","entries":rows,"archiveEntryOrder":{"source":"public-entry-search-returned-hits","positions":positions}}
        snapshot = lorebooks.public_snapshot({"id":"book-1"},detail)
        self.assertEqual(snapshot["archiveEntryOrder"]["positions"], [1,0])
        self.assertEqual(snapshot["entries"][0]["updated_at"], "2026-01-03")
        self.assertEqual(snapshot["entries"][0]["activationDuration"], 5)
        self.assertNotIn("archiveEntryOrder",lorebooks.public_snapshot({"id":"book-1"},{"entries":rows}))

    def test_order_only_changes_do_not_duplicate_definition_snapshots(self):
        listing={"id":"book-1","name":"Book"}
        entries=[{"id":"a","content":"first"},{"id":"b","content":"second"}]
        detail={**listing,"entries":entries,"archiveEntryOrder":{"source":"public-entry-search-returned-hits","positions":[0,1]}}
        old,_=lorebooks.build_or_update_record(None,listing=listing,detail=detail,at="2026-12-01T00:00:00Z")
        new,changed=lorebooks.build_or_update_record(old,listing=listing,detail={**detail,"archiveEntryOrder":{"source":"public-entry-search-returned-hits","positions":[1,0]}},at="2026-12-02T00:00:00Z")
        self.assertTrue(changed)
        self.assertEqual(len(new["versions"]),1)
        self.assertTrue(new["history"][-1]["orderOnly"])
        self.assertEqual(new["history"][-1]["to"]["positions"],[1,0])
        self.assertEqual(new["detail"]["archiveEntryOrder"]["positions"],[1,0])

    def test_order_delta_requires_saved_metadata_baseline(self):
        listing={"id":"book-1","name":"Book"}
        detail={**listing,"entries":[{"id":"a","created_at":"2026-01-01"},{"id":"b"}]}
        old,_=lorebooks.build_or_update_record(None,listing=listing,detail=detail,at="2026-12-01T00:00:00Z")
        del old["versions"][0]["snapshot"]["entries"][0]["created_at"]
        new,changed=lorebooks.build_or_update_record(old,listing=listing,detail={**detail,"archiveEntryOrder":{"source":"public-entry-search-returned-hits","positions":[1,0]}},at="2026-12-02T00:00:00Z")
        self.assertTrue(changed)
        self.assertEqual(len(new["versions"]),2)
        self.assertEqual(new["versions"][-1]["snapshot"]["entries"][0]["created_at"],"2026-01-01")
        self.assertFalse(new["history"][-1].get("orderOnly",False))

    def test_fetch_public_detail_retries_typesense_result_error(self):
        class Client:
            typesense_key = "lorebook-key"

            def __init__(self):
                self.requests = []

            def multi_search(self, searches):
                self.requests.append((self.typesense_key, searches[0]))
                if searches[0]["query_by"] == "name,keywords":
                    return lorebooks.archive.HTTPResult(
                        True,
                        200,
                        data={
                            "results": [
                                {
                                    "code": 400,
                                    "error": "Could not find a field named keywords",
                                }
                            ]
                        },
                        url="https://ts-lb.nd-api.com/multi_search",
                    )
                return lorebooks.archive.HTTPResult(
                    True,
                    200,
                    data={
                        "results": [
                            {
                                "found": 1,
                                "hits": [
                                    {
                                        "document": {
                                            "id": "entry-1",
                                            "lorebook_id": "book-1",
                                            "name": "Dragon",
                                            "content": "Public lore",
                                        }
                                    }
                                ],
                            }
                        ]
                    },
                    url="https://ts-lb.nd-api.com/multi_search",
                )

        client = Client()
        result = lorebooks.fetch_public_detail(
            client,
            {
                "lorebooks": {
                    "typesense_entries_key": "entry-key",
                    "typesense_entries_collection": "lorebook_entries_public",
                }
            },
            {"id": "book-1", "name": "Book One"},
        )
        self.assertTrue(result.ok)
        self.assertEqual(
            [request["query_by"] for _key, request in client.requests],
            ["name,keywords", "name"],
        )
        self.assertTrue(all(key == "entry-key" for key, _request in client.requests))
        self.assertEqual(client.typesense_key, "lorebook-key")
        self.assertEqual(result.data["entries"][0]["content"], "Public lore")


    def test_normalize_lorebook_id_accepts_known_shapes(self):
        self.assertEqual(lorebooks.normalize_lorebook_id({"id": "ABC-123"}), "abc-123")
        self.assertEqual(lorebooks.normalize_lorebook_id({"lorebookId": "ABC-456"}), "abc-456")
        self.assertIsNone(lorebooks.normalize_lorebook_id({}))

    def test_record_tracks_meaningful_versions_and_entry_changes(self):
        at1 = "2026-10-03T00:00:00Z"
        at2 = "2026-10-03T03:00:00Z"
        listing = {
            "id": "book-1",
            "name": "Book One",
            "description": "First",
            "creator_username": "alice",
            "tags": ["Fantasy"],
            "num_entries": 1,
            "visibility": "public",
            "status": "active",
        }
        detail1 = {
            **listing,
            "entries": [
                {
                    "id": "entry-1",
                    "name": "Dragon",
                    "keywords": ["dragon"],
                    "content": "Old lore",
                    "version": 1,
                }
            ],
        }
        record, changed = lorebooks.build_or_update_record(
            None,
            listing=listing,
            detail=detail1,
            at=at1,
        )
        self.assertTrue(changed)
        self.assertEqual(record["status"]["current"], "public")
        self.assertEqual(len(record["versions"]), 1)

        detail2 = {
            **detail1,
            "description": "Second",
            "entries": [
                {
                    "id": "entry-1",
                    "name": "Dragon",
                    "keywords": ["dragon"],
                    "content": "New lore",
                    "version": 2,
                }
            ],
        }
        record2, changed2 = lorebooks.build_or_update_record(
            record,
            listing={**listing, "description": "Second"},
            detail=detail2,
            at=at2,
        )
        self.assertTrue(changed2)
        self.assertEqual(len(record2["versions"]), 2)
        fields = [row["field"] for row in record2["history"]]
        self.assertIn("description", fields)
        self.assertIn("Entries", fields)

    def test_mark_not_public_is_idempotent_and_reappearance_restores_public(self):
        listing = {"id": "book-1", "name": "Book One", "visibility": "public"}
        record, _ = lorebooks.build_or_update_record(
            None,
            listing=listing,
            detail=listing,
            at="2026-10-03T00:00:00Z",
        )

        missing, changed = lorebooks.mark_not_public(
            record,
            at="2026-10-03T03:00:00Z",
        )
        self.assertTrue(changed)
        self.assertEqual(missing["status"]["current"], "not-public")

        missing2, changed2 = lorebooks.mark_not_public(
            missing,
            at="2026-10-03T06:00:00Z",
        )
        self.assertFalse(changed2)

        restored, restored_changed = lorebooks.build_or_update_record(
            missing2,
            listing=listing,
            detail=listing,
            at="2026-10-03T09:00:00Z",
        )
        self.assertTrue(restored_changed)
        self.assertEqual(restored["status"]["current"], "public")
        self.assertEqual(restored["statusHistory"][-1]["status"], "public")

    def test_summary_prefers_fresh_listing_metadata(self):
        listing = {
            "id": "book-1",
            "name": "Listing name",
            "creator_username": "alice",
            "num_entries": 1,
        }
        detail = {
            **listing,
            "name": "Detail name",
            "description": "Lore description",
            "tags": ["Fantasy", "Dragon"],
            "entries": [{"id": "e1"}, {"id": "e2"}],
            "is_nsfw": True,
        }
        record, _ = lorebooks.build_or_update_record(
            None,
            listing=listing,
            detail=detail,
            at="2026-10-03T00:00:00Z",
        )
        summary = lorebooks.summary_from_record(record)
        self.assertEqual(summary["name"], "Listing name")
        self.assertEqual(summary["creator"], "alice")
        self.assertEqual(summary["numEntries"], 1)
        self.assertTrue(summary["isNsfw"])

    def test_result_cap_detection(self):
        self.assertTrue(lorebooks._typesense_has_more(100000, page=169, per_page=250, received=188))
        self.assertFalse(lorebooks._typesense_has_more(42188, page=169, per_page=250, received=188))


if __name__ == "__main__":
    unittest.main()

