import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from coverage_sweep import select_missing, safe_budget

def uid(n): return "11111111-1111-4111-8111-%012d" % n
class CoverageSweepTests(unittest.TestCase):
    def test_missing_only_rotates_and_excludes_suspects(self):
        a,b,c,d = [uid(i) for i in range(4)]
        rows, positions = select_missing([a,b,c,d], {a}, {c}, 2, 2)
        self.assertEqual(rows,[d,b])
        self.assertEqual(positions,[0,2])
    def test_quota_budget_fails_closed(self):
        self.assertEqual(safe_budget({},{}),0)
        status={"selectedMode":"r2","r2ReadAllowed":True,"usage":{"classA":500000,"classB":1000000,"storageBytes":6000000000}}
        self.assertEqual(safe_budget(status,{}),50000)
        status["usage"]["classA"]=940000
        self.assertEqual(safe_budget(status,{}),0)
    def test_profile_keeps_rolling_maintenance_enabled(self):
        from r2_accel_runner import _apply_coverage_sweep_profile
        p=_apply_coverage_sweep_profile({"crawler":{},"listings":{"latest":"createdAt:desc"}},50000)["crawler"]
        self.assertTrue(p["coverage_sweep_only"])
        self.assertTrue(p["scheduled_latest_only"])
        self.assertTrue(p["maintenance_verification_enabled"])
        self.assertFalse(p["image_archive_enabled"])
        self.assertEqual(p["maintenance_verification_budget"],50000)
        self.assertEqual(p["maintenance_priority_budget"],50000)
        small=_apply_coverage_sweep_profile({"crawler":{},"listings":{"latest":"createdAt:desc"}},1234)["crawler"]
        self.assertEqual(small["maintenance_priority_budget"],1234)

    def test_index_candidates_and_duplicate_order(self):
        a,b,c = [uid(i) for i in range(3)]
        rows, positions = select_missing([a,b,b,c], set(), set(), 0, 4, eligible={b,c})
        self.assertEqual(rows,[b,c])
        self.assertEqual(positions,[2,0])

    def test_automatic_coverage_gate(self):
        from coverage_sweep import automatic_coverage_decision
        from datetime import datetime, timezone
        now=datetime(2026,11,30,12,tzinfo=timezone.utc)
        row={"complete":True,"readOnly":True,"generatedAt":"2026-11-30T06:00:00Z",
             "observedWithoutStoredFile":6000,"indexedWithoutStoredFile":0,"storedBotFileIds":100,
             "availabilityBreakdown":{"source":"saved-authoritative-unavailable-index",
                "observedMissingConfirmedUnavailable":0,"observedMissingNotConfirmedUnavailable":6000,
                "indexedMissingConfirmedUnavailable":0,"indexedMissingNotConfirmedUnavailable":0,
                "observedStoredConfirmedUnavailable":0}}
        self.assertTrue(automatic_coverage_decision(row,"2026-11-29T12:00:00Z",now)[0])
        self.assertFalse(automatic_coverage_decision(row,"2026-11-30T06:00:00Z",now)[0])
        self.assertFalse(automatic_coverage_decision({**row,"generatedAt":"2026-11-26T00:00:00Z"},None,now)[0])
        self.assertFalse(automatic_coverage_decision({},None,now)[0])
        moderate={**row,"observedWithoutStoredFile":2339,"availabilityBreakdown":{**row["availabilityBreakdown"],"observedMissingNotConfirmedUnavailable":2339}}
        self.assertFalse(automatic_coverage_decision(moderate,None,now)[0])
        self.assertTrue(automatic_coverage_decision(moderate,None,now,min_candidates=101)[0])

    def test_small_gap_reuses_only_verified_fresh_audit_examples(self):
        from coverage_sweep import small_audit_candidates
        from datetime import datetime,timezone
        now=datetime(2026,12,4,12,tzinfo=timezone.utc)
        ids=[uid(i) for i in range(44)]
        report={"complete":True,"readOnly":True,"generatedAt":"2026-12-04T06:00:00Z",
                "observedWithoutStoredFile":44,"indexedWithoutStoredFile":44,"storedBotFileIds":100,
                "observedWithoutStoredFileExamples":ids[:30],
                "availabilityBreakdown":{"source":"saved-authoritative-unavailable-index",
                   "observedMissingConfirmedUnavailable":0,"observedMissingNotConfirmedUnavailable":44,
                   "indexedMissingConfirmedUnavailable":0,"indexedMissingNotConfirmedUnavailable":44,
                   "observedStoredConfirmedUnavailable":0}}
        self.assertEqual(small_audit_candidates(report,set(ids),{ids[0]},{ids[1]},now),ids[2:12])
        self.assertEqual(small_audit_candidates({**report,"complete":False},set(ids),set(),set(),now),[])
        self.assertEqual(small_audit_candidates({**report,"generatedAt":"2026-11-20T00:00:00Z"},set(ids),set(),set(),now),[])
