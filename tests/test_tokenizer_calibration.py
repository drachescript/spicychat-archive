import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from tokenizer_calibration import PROBES, report

class CalibrationTests(unittest.TestCase):
    def test_synthetic_probes_never_claim_native(self):
        class Tokenizer:
            def encode_ordinary(self,text):return text.split()
        r=report({"test-reference":Tokenizer()})
        self.assertEqual(r["nativeStatus"],"unconfirmed")
        self.assertEqual(len(r["probes"]),len(PROBES))
        self.assertTrue(any("{{user}}" in p["text"] for p in r["probes"]))
        self.assertTrue(all("test-reference" in p["referenceTokens"] for p in r["probes"]))
