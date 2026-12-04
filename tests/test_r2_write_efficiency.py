import sys
from pathlib import Path
from unittest import TestCase
from unittest.mock import MagicMock, patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
from storage_r2 import R2ArchiveStore, BloomFilter
import r2_archive_sharded as sharded

class WriteEfficiencyTests(TestCase):
    def store(self):
        s=R2ArchiveStore.__new__(R2ArchiveStore)
        s.meta_prefix="_meta"
        s.avoided_class_a={k:0 for k in ("usage","state","bloom","deletedIndex","locators")}
        s.put_bytes=MagicMock()
        s.put_json=MagicMock()
        s.public_url=MagicMock(return_value=None)
        return s
    def test_bloom_missing_and_failure_do_not_claim_persistence(self):
        s=self.store()
        s.get_bytes=MagicMock(return_value=None)
        b=s.load_bloom(size_bytes=1024)
        s.put_bytes.side_effect=RuntimeError("failed")
        with self.assertRaises(RuntimeError):s.save_bloom(b)
        s.put_bytes.side_effect=None
        s.save_bloom(b);s.save_bloom(b)
        self.assertEqual(s.put_bytes.call_count,2)
        self.assertEqual(s.avoided_class_a["bloom"],1)
        b.add("new");s.save_bloom(b)
        self.assertEqual(s.put_bytes.call_count,3)
    def test_saved_bloom_and_clean_state(self):
        s=self.store()
        s.get_bytes=MagicMock(return_value=bytes(1024))
        s.save_bloom(s.load_bloom(size_bytes=1024))
        s.put_bytes.assert_not_called()
        state={"schemaVersion":2,"priorityEnrichment":[],"priorityImages":[],"enrichmentCursor":0,"imageCursor":0,"exploration":{}}
        s.get_json=MagicMock(return_value=state)
        s.save_state(s.load_state())
        s.put_json.assert_not_called()
        state["enrichmentCursor"]=1
        s.save_state(state);s.save_state(state)
        self.assertEqual(s.put_json.call_count,1)
    def test_deleted_index_repair_and_force(self):
        s=self.store();s.deleted_index={"a":{"statusSince":"2026-01-01"}};s.deleted_dirty=True
        s.get_json=MagicMock(return_value={"bots":list(s.deleted_index.values())})
        s.publish_deleted_index();s.put_json.assert_not_called()
        s.publish_deleted_index(force=True);self.assertEqual(s.put_json.call_count,1)
        s.get_json.return_value=None;s.publish_deleted_index();self.assertEqual(s.put_json.call_count,2)
    def test_locator_replay_preserves_durability(self):
        s=self.store();s.config={"storage":{"r2":{}}};s._delete_keys=MagicMock()
        ident="aa111111-1111-4111-8111-111111111111"
        target="discovery/shards/test.json"
        sharded._remember_locator(s,ident,target)
        s._shard_locator_journal_keys=["journal"]
        prior={"schemaVersion":sharded.INDEX_SCHEMA,"prefix":"aa","count":1,"bots":{ident:target}}
        with patch.object(sharded,"_BASE_GET_JSON",return_value=prior):
            self.assertEqual(sharded._flush_locator_indexes(s),0)
        s.put_json.assert_not_called();s._delete_keys.assert_called_once_with(["journal"])
        sharded._remember_locator(s,ident,target);s._shard_locator_journal_keys=["next"]
        with patch.object(sharded,"_BASE_GET_JSON",return_value={**prior,"count":0}):
            self.assertEqual(sharded._flush_locator_indexes(s),1)
        s.put_json.assert_called_once()
