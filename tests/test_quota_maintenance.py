import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from quota_maintenance import active, apply
from coverage_sweep import safe_budget
class QuotaMaintenanceTests(unittest.TestCase):
    def test_expiry_and_caps(self):
        c={"storage":{"maintenance_window":{"until":"2026-12-28T00:00:00Z"}},"crawler":{"maintenance_verification_budget":5000}}
        self.assertTrue(active(c,datetime(2026,12,27,tzinfo=timezone.utc)))
        self.assertFalse(active(c,datetime(2026,12,28,tzinfo=timezone.utc)))
        self.assertEqual(apply(c,datetime(2026,12,27,tzinfo=timezone.utc))["crawler"]["maintenance_verification_budget"],100)
        self.assertTrue(active({"storage":{"maintenance_window":{"until":"invalid"}}}))
    def test_coverage_suspended(self):
        self.assertEqual(safe_budget({"selectedMode":"r2","r2ReadAllowed":True,"usage":{"classA":1,"classB":1,"storageBytes":1}},{"storage":{"maintenance_window":{"until":"2099-12-28T00:00:00Z"}}}),0)
