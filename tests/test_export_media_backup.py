import hashlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import export_media_backup as m

class Store:
    bucket="spicychat-archiv"
    media_prefix="media"
    def __init__(self):
        self.s3=self
        self.data={"media/aa/a.png":b"abc","media/bb/b.jpg":b"xyz"}
    def list_objects_v2(self,**kw):
        return {"Contents":[{"Key":k,"Size":len(v),"ETag":'"test"'} for k,v in self.data.items()],"IsTruncated":False}
    def get_object(self,**kw):
        assert kw["IfMatch"]=='"test"'
        v=self.data[kw["Key"]]
        return {"Body":io.BytesIO(v),"ETag":'"test"',"ContentLength":len(v)}

class MediaExportTests(unittest.TestCase):
    def test_exact_readback(self):
        s=Store()
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"output"
            with patch.object(m,"PART_LIMIT",4):
                r=m.export(s,p)
            self.assertEqual(r["objectCount"],2)
            self.assertEqual(len(r["parts"]),2)
            self.assertEqual(r["r2Deleted"],0)
            for e in r["objects"]:
                with ZipFile(p/e["part"]) as z:
                    self.assertEqual(z.read(e["key"]),s.data[e["key"]])
                self.assertEqual(e["sha256"],hashlib.sha256(s.data[e["key"]]).hexdigest())
            self.assertTrue((p/"SHA256SUMS").exists())
    def test_unsafe_key(self):
        for key in ("bots/abc.json","media/../bots/file","media/a\\b","media/"):
            with self.assertRaises(ValueError):
                m.validate_key(key,"media/")
    def test_changed_size_fails(self):
        s=Store()
        row=m.inventory(s)[0]
        s.data[row["key"]]=b"changed"
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(RuntimeError):
                m.write_part(s,[row],Path(d)/"test.zip")
