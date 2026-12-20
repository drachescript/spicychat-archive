from datetime import datetime
from pathlib import Path
import gzip
import hashlib
import json
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import qol_mirror as m
from prepare_qol_release import prepare

AT="2026-12-20T00:00:00Z"
ID="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
NOW=datetime.fromisoformat(AT)

class PrepareTests(unittest.TestCase):
    def stage(self, root):
        stage=m.MirrorStage(root,AT)
        stage.add(ID, {"status":"public","recommendationPublic":{"schemaVersion":1,"source":"typesense","observedAt":AT,"tags":["fantasy"],"themes":["dragon"],"messages":0}})
        self.assertIsNotNone(stage.finish())
    def rewrite(self, root, name, raw):
        p=root/name
        payload=gzip.compress(raw,mtime=0)
        manifest=json.loads((root/"manifest.json").read_bytes())
        info=manifest["files"][name]
        manifest["compressedBytes"]+=len(payload)-info["bytes"]
        manifest["rawBytes"]+=len(raw)-info["rawBytes"]
        info.update(bytes=len(payload), rawBytes=len(raw), sha256=hashlib.sha256(payload).hexdigest())
        p.write_bytes(payload)
        (root/"manifest.json").write_bytes(m.encode(manifest))
    def test_release_split_and_matching_manifest(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/"input"; self.stage(root)
            dest=Path(d)/"out"; prepare(root,dest,"123",NOW)
            a,b=(json.loads((dest/k/"manifest.json").read_bytes()) for k in ("data","intelligence"))
            self.assertEqual(a["snapshotId"],b["snapshotId"])
            self.assertEqual(a["sourceManifestSha256"],b["sourceManifestSha256"])
            self.assertEqual(len(a["files"]),1)
            self.assertEqual(len(b["files"]),65)
            self.assertEqual(a["additionalR2Writes"],0)
    def test_refuse_checksum_tampering(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/"input"; self.stage(root)
            p=next((root/"data").glob("*.gz")); p.write_bytes(p.read_bytes()+b"!")
            with self.assertRaises(ValueError): prepare(root,Path(d)/"out","123",NOW)
    def test_refuse_free_text_even_with_valid_checksum(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/"input"; self.stage(root)
            name=f"data/{m.shard_for(ID)}.jsonl.gz"
            row=json.loads(gzip.decompress((root/name).read_bytes()))
            self.rewrite(root,name,m.encode({**row,"description":"unreviewed text"})+b"\n")
            with self.assertRaises(ValueError): prepare(root,Path(d)/"out","123",NOW)
    def test_refuse_candidate_mismatch_and_suppression(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/"input"; self.stage(root)
            with patch.object(m,"suppressed",return_value=True):
                with self.assertRaises(ValueError): prepare(root,Path(d)/"out","123",NOW)
            name="intelligence/candidates.json.gz"
            row=json.loads(gzip.decompress((root/name).read_bytes()))
            row["kinds"].append("unreviewed")
            self.rewrite(root,name,m.encode(row))
            with self.assertRaises(ValueError): prepare(root,Path(d)/"out","123",NOW)
    def test_refuse_unlisted_file(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/"input"; self.stage(root)
            (root/"private.txt").write_text("not allowed")
            with self.assertRaises(ValueError): prepare(root,Path(d)/"out","123",NOW)
