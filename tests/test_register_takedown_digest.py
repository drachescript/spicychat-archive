import unittest
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from register_takedown_digest import register
class TakedownRegistration(unittest.TestCase):
    def test_idempotent(self):
        d={"schemaVersion":1,"entries":[]}
        self.assertTrue(register(d,"a"*64,"aa"))
        self.assertFalse(register(d,"a"*64,"aa"))
        self.assertEqual(len(d["entries"]),1)
        with self.assertRaises(ValueError):register(d,"a"*64,"bb")
    def test_invalid_inputs(self):
        for digest,prefix,reason in [("not-a-hash","aa","safety takedown"),("a"*64,"../","safety takedown"),("a"*64,"aa","private text")]:
            d={"schemaVersion":1,"entries":[]}
            with self.assertRaises(ValueError):register(d,digest,prefix,reason)
            self.assertEqual(d["entries"],[])
