import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import remove_verified_media as m

ROW={"key":"media/aa/a.png","size":3,"etag":'"a"'}
class RemovalTests(unittest.TestCase):
    def store(self):
        s=Mock()
        s.bucket="spicychat-archiv"
        s.recalculate_usage.return_value={"mediaBytes":0,"totalBytes":100,"objects":1}
        s.s3.delete_objects.return_value={"Deleted":[{"Key":ROW["key"]}]}
        return s
    def test_exact_inventory_and_success(self):
        s=self.store()
        with patch.object(m,"inventory",side_effect=[[ROW],[ROW],[]]):
            r=m.remove(s,{ROW["key"]:ROW})
        self.assertEqual(r["deletedPayloadBytes"],3)
        self.assertEqual(r["remainingMediaObjects"],0)
        s.s3.delete_objects.assert_called_once_with(Bucket=s.bucket,Delete={"Objects":[{"Key":ROW["key"]}],"Quiet":False})
        s.recalculate_usage.assert_called_once()
    def test_changed_inventory_no_delete(self):
        s=self.store()
        with patch.object(m,"inventory",return_value=[{**ROW,"etag":'"new"'}]):
            with self.assertRaises(RuntimeError):m.remove(s,{ROW["key"]:ROW})
        s.s3.delete_objects.assert_not_called()
    def test_missing_inventory_needs_resume(self):
        s=self.store()
        with patch.object(m,"inventory",return_value=[]):
            with self.assertRaises(RuntimeError):m.remove(s,{ROW["key"]:ROW})
            r=m.remove(s,{ROW["key"]:ROW},allow_resume=True)
        s.s3.delete_objects.assert_not_called()
        self.assertEqual(r["alreadyAbsent"],1)
    def test_failed_batch_reconciles_and_stops(self):
        s=self.store()
        s.s3.delete_objects.return_value={"Errors":[{"Key":ROW["key"],"Code":"Denied"}]}
        with patch.object(m,"inventory",side_effect=[[ROW],[ROW]]):
            with self.assertRaises(RuntimeError):m.remove(s,{ROW["key"]:ROW})
        s.recalculate_usage.assert_called_once()
