import gzip
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import qol_mirror as m

AT = "2026-12-20T00:00:00Z"
ID = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
def meta(**overrides):
    return {"status": "public", "lastKnown": {"name": "PRIVATE"},
            "recommendationPublic": {"schemaVersion": 1, "observedAt": AT,
              "source": "typesense", "createdAt": "2026-01-01T00:00:00Z",
              "updatedAt": AT, "tags": ["fantasy", "private tag"],
              "themes": ["dragon", "unreviewed"], "messages": 0,
              "creator": "unreviewed", "keywords": ["unreviewed"], **overrides}}

class MirrorTests(unittest.TestCase):
    def test_projection_is_allowlisted_and_preserves_zero(self):
        row = m.project(ID, meta(), AT)
        self.assertEqual(row["tags"], ["fantasy"])
        self.assertEqual(row["themes"], ["dragon"])
        self.assertIsNone(row["nativeUpdatedAt"])
        self.assertEqual(row["messages"], 0)
        self.assertEqual(row["createdAt"], "2026-01-01T00:00:00Z")
        self.assertNotIn("unreviewed", str(row))
        self.assertNotIn("PRIVATE", str(row))
    def test_invalid_stale_hidden_and_suppressed(self):
        for row in (meta(source="qol-import"), meta(observedAt="2026-10-01T00:00:00Z"),
                    meta(observedAt="2026-12-21T00:00:00Z"), meta() | {"status": "deleted"},
                    {"status":"public","lastKnown":{"name":"not evidence"}}):
            self.assertIsNone(m.project(ID,row,AT))
        with patch.object(m, "suppressed", return_value=True):
            self.assertIsNone(m.project(ID,meta(),AT))
    def test_manifest_and_shards(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)/"out"
            stage=m.MirrorStage(root, AT)
            stage.add(ID,meta())
            stage.add("bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",meta(source="qol-import"))
            report=stage.finish()
            self.assertEqual(report["coverage"]["eligibleRows"], 1)
            self.assertEqual(report["coverage"]["indexedRows"], 2)
            self.assertEqual(report["additionalR2Writes"], 0)
            self.assertEqual(report["additionalR2Reads"], 0)
            self.assertEqual(json.loads((root/"manifest.json").read_bytes()), report)
            for path, info in report["files"].items():
                payload=(root/path).read_bytes()
                self.assertEqual(hashlib.sha256(payload).hexdigest(), info["sha256"])
                self.assertEqual(len(gzip.decompress(payload)), info["rawBytes"])
            row=json.loads(gzip.decompress((root/"data"/(m.shard_for(ID)+".jsonl.gz")).read_bytes()))
            self.assertEqual(row["id"],ID)
            manifest=json.loads(gzip.decompress((root/"intelligence"/"candidates.json.gz").read_bytes()))
            self.assertEqual(manifest["kinds"],["all","tag","theme"])
    def test_empty_or_oversized_never_publishes(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)/"out"
            stage=m.MirrorStage(root, AT)
            self.assertIsNone(stage.finish())
            self.assertFalse(root.exists())
            stage=m.MirrorStage(root, AT)
            stage.add(ID,meta())
            with patch.object(m,"MAX_SHARD_BYTES",1):
                self.assertIsNone(stage.finish())
            self.assertFalse(root.exists())
    def test_duplicate_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)/"out"
            stage=m.MirrorStage(root,AT)
            stage.add(ID,meta())
            stage.add(ID,meta())
            self.assertIsNone(stage.finish())
            self.assertFalse(root.exists())
