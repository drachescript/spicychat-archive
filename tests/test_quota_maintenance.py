import sys
import json
from copy import deepcopy
import unittest
from datetime import datetime, timezone
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from quota_maintenance import active, apply, paced_caps, recovery_budget, inventory_due, research_caps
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

    def test_pacing_uses_fresh_matching_cycle_only(self):
        c=json.loads((Path(__file__).resolve().parents[1]/"config.json").read_text())
        now=datetime(2026,12,7,12,tzinfo=timezone.utc)
        status={"checkedAt":"2026-12-07T11:55:00Z","monthStart":"2026-11-28T00:00:00Z","selectedMode":"r2","r2ReadAllowed":True,"reasonCodes":[],
                "usage":{"classA":708000,"classB":2200000,"storageBytes":5400000000}}
        pages,verification,priority=paced_caps(c,status,now)
        self.assertTrue(4<pages<=20)
        self.assertTrue(100<verification<=16000)
        self.assertTrue(50<priority<=2000)
        c["crawler"]["scheduled_latest_only"]=True
        self.assertEqual(apply(deepcopy(c),now,status)["crawler"]["maintenance_verification_budget"],verification)
        for changes in ({"checkedAt":"2026-12-06T21:00:00Z"},{"monthStart":"2026-10-28T00:00:00Z"},{"selectedMode":"github"},{"r2ReadAllowed":False},{"reasonCodes":["blocked"]}):
            self.assertEqual(paced_caps(c,status|changes,now),(4,100,50))
        self.assertEqual(paced_caps(c,status|{"usage":status["usage"]|{"classA":985000}},now),(4,100,50))
        self.assertEqual(paced_caps(c,status|{"usage":status["usage"]|{"classB":5990000}},now),(4,100,50))
        self.assertEqual(paced_caps(c,None,now),(4,100,50))
        c["crawler"]["verify_missing_only"]=True
        self.assertEqual(apply(deepcopy(c),now,status)["crawler"]["maintenance_verification_budget"],100)
        self.assertEqual(apply(deepcopy(c),datetime(2026,12,28,tzinfo=timezone.utc),status)["crawler"]["maintenance_verification_budget"],5000)

    def test_recovery_requires_fresh_guard_and_automatic_profile(self):
        c=json.loads((Path(__file__).resolve().parents[1]/'config.json').read_text())
        now=datetime(2026,12,8,12,tzinfo=timezone.utc)
        status={'checkedAt':'2026-12-08T11:55:00Z','monthStart':'2026-11-28T00:00:00Z','selectedMode':'r2','r2ReadAllowed':True,'reasonCodes':[], 'usage':{'classA':711917,'classB':2190892,'storageBytes':5411665115}}
        self.assertEqual(recovery_budget(c,status,now),1200)
        self.assertEqual(safe_budget(status,c,now=now),0)
        self.assertEqual(safe_budget(status,c,automatic=True,now=now),1200)
        self.assertEqual(recovery_budget(c,status|{'checkedAt':'2026-12-07T12:00:00Z'},now),0)
        self.assertEqual(recovery_budget(c,status|{'usage':status['usage']|{'classA':985000}},now),0)
        c['crawler'].update(coverage_sweep_only=True,scheduled_latest_only=True,maintenance_verification_enabled=True,maintenance_verification_budget=1200,maintenance_priority_budget=1200)
        self.assertEqual(apply(deepcopy(c),now,status)['crawler']['maintenance_verification_budget'],1200)
        self.assertFalse(apply(deepcopy(c),now,None)['crawler']['maintenance_verification_enabled'])

    def test_december_headroom_expansion_is_guarded_and_expires(self):
        c=json.loads((Path(__file__).resolve().parents[1]/"config.json").read_text())
        now=datetime(2026,12,14,16,tzinfo=timezone.utc)
        status={"checkedAt":"2026-12-14T15:55:00Z","monthStart":"2026-11-28T00:00:00Z","selectedMode":"r2","r2ReadAllowed":True,"reasonCodes":[],
                "usage":{"classA":750951,"classB":2645613,"storageBytes":5502196559}}
        c["crawler"]["scheduled_latest_only"]=True
        result=apply(deepcopy(c),now,status)["crawler"]
        self.assertEqual(result["maintenance_verification_budget"],16000)
        self.assertEqual(result["maintenance_priority_budget"],2000)
        self.assertEqual(result["maintenance_verification_time_limit_seconds"],3600)
        self.assertEqual(result["maintenance_verification_workers"],16)
        self.assertFalse(result["image_archive_enabled"])
        self.assertEqual(research_caps(c,status,now,30000,1800),(45000,2400))
        self.assertTrue(inventory_due(c,status,{"complete":True,"readOnly":True,"generatedAt":"2026-12-10T05:01:00Z"},now))
        self.assertFalse(inventory_due(c,status,{"complete":True,"readOnly":True,"generatedAt":"2026-12-13T05:01:00Z"},now))
        stale=status|{"checkedAt":"2026-12-13T15:55:00Z"}
        self.assertFalse(inventory_due(c,stale,{},now))
        self.assertEqual(research_caps(c,stale,now,30000,1800),(30000,1800))
        self.assertEqual(research_caps(c,stale,now,45000,2400),(30000,1800))
        high=status|{"usage":status["usage"]|{"classA":985000}}
        self.assertFalse(inventory_due(c,high,{},now))
        self.assertEqual(research_caps(c,high,now,30000,1800),(30000,1800))
        end=datetime(2026,12,28,tzinfo=timezone.utc)
        self.assertEqual(research_caps(c,status,end,30000,1800),(30000,1800))
        self.assertEqual(apply(deepcopy(c),end,status)["crawler"]["maintenance_verification_budget"],5000)
