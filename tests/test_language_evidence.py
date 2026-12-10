import json
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from language_evidence import evidence
class LanguageEvidenceTests(unittest.TestCase):
    def test_shared_fixtures(self):
        for i,f in enumerate(json.loads((Path(__file__).resolve().parents[1]/"data/language-evidence-fixtures.json").read_text(encoding="utf-8"))):
            with self.subTest(i=i):
                d=evidence(f["row"])
                self.assertEqual(d["codes"],f["codes"])
                self.assertEqual(d["ambiguous"],f.get("ambiguous",[]))
                self.assertEqual(d["state"],f["state"])
