import json
import sys
import unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
from storage_r2 import R2ArchiveStore, StorageQuotaExceeded
from site_indexes import creator_bot_meta

class LinksOnlyPolicyTests(unittest.TestCase):
    def test_config_disables_media(self):
        config=json.loads((ROOT/"config.json").read_text())
        self.assertFalse(config["crawler"]["image_archive_enabled"])
        self.assertEqual(config["crawler"]["image_budget"],0)
        self.assertEqual(config["storage"]["r2"]["media_limit_bytes"],0)
    def test_write_boundary_rejects_binary_media_before_network(self):
        store=R2ArchiveStore.__new__(R2ArchiveStore)
        store.media_limit_bytes=0
        store.media_prefix="media"
        with self.assertRaises(StorageQuotaExceeded):store.save_image(b"test","image/png")
        with self.assertRaises(StorageQuotaExceeded):store.put_bytes("media/aa/test.png",b"test")
    def test_index_uses_original_link(self):
        record={"id":"test","lastKnown":{"name":"Example"},"avatarArchive":{"publicUrl":"https://data.example/media/file","originalUrl":"https://cdn.example/avatar.png"}}
        row=creator_bot_meta(record)
        self.assertEqual(row["avatar"],"https://cdn.example/avatar.png")
        self.assertFalse(row["avatarArchived"])
