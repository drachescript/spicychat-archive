import sys
from pathlib import Path
from datetime import datetime, timezone
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from r2_closed_window_review import closed_window

class ClosedWindowTests(unittest.TestCase):
    def test_december(self):
        self.assertEqual(closed_window(datetime(2026,12,28,9,tzinfo=timezone.utc),28),
                         ("2026-11-28T00:00:00Z","2026-12-27T23:59:59Z"))
    def test_year_boundary(self):
        self.assertEqual(closed_window(datetime(2027,1,28,1,tzinfo=timezone.utc),28),
                         ("2026-12-28T00:00:00Z","2027-01-27T23:59:59Z"))
