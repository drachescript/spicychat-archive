import datetime as dt
import sys
from pathlib import Path
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from r2_billing_evidence import evaluate

class BillingEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.now=dt.datetime(2026,12,28,12,tzinfo=dt.timezone.utc)
        self.row={"rate_plan":{"id":"r2-standard"}, "state":"Paid", "frequency":"monthly",
                  "current_period_start":"2026-12-28T00:00:00Z","current_period_end":"2027-01-28T00:00:00Z"}
    def test_r2(self):
        self.assertEqual(evaluate([self.row],self.now)["status"],"subscription-period-observed")
    def test_other_product(self):
        self.row["rate_plan"]={"id":"workers"}
        self.assertEqual(evaluate([self.row],self.now)["status"],"no-explicit-current-r2-period")
    def test_expired(self):
        self.row["current_period_start"]="2026-11-28T00:00:00Z"
        self.row["current_period_end"]="2026-12-28T00:00:00Z"
        self.assertEqual(evaluate([self.row],self.now)["status"],"no-explicit-current-r2-period")
    def test_ambiguous(self):
        other={**self.row,"current_period_start":"2026-12-25T00:00:00Z","current_period_end":"2027-01-25T00:00:00Z"}
        self.assertEqual(evaluate([self.row,other],self.now)["status"],"ambiguous-r2-period")
