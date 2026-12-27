import sys
import unittest
import tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from r2_request_budget import RequestBudget,BudgetExhausted
class BudgetTests(unittest.TestCase):
    def test_shared_attempt_cutoff(self):
        with tempfile.TemporaryDirectory() as d:
            kw=dict(query=lambda:{"classA":994998},clock=lambda:100,path=Path(d)/"budget")
            a=RequestBudget("acct","token",995000,**kw);b=RequestBudget("acct","token",995000,**kw)
            a.reserve("PutObject");b.reserve("ListObjectsV2")
            b.reserve("GetObject")
            with self.assertRaises(BudgetExhausted):a.reserve("PutObject")
    def test_accounting_unavailable(self):
        with tempfile.TemporaryDirectory() as d:
            a=RequestBudget("acct","",995000,path=Path(d)/"budget")
            with self.assertRaises(BudgetExhausted):a.reserve("PutObject")
