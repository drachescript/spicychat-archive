import json
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from copy import deepcopy
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from quota_maintenance import maxout_window,maxout_extra,active,paced_room,apply

class MonthlyMaxoutTests(unittest.TestCase):
    def setUp(self):
        self.c=json.loads((ROOT/'config.json').read_text())
    def time(self,day,hour=0,month=1):
        return datetime(2027,month,day,hour,tzinfo=timezone.utc)
    def test_recurring_across_month_and_year(self):
        for month in (1,2,12):
            self.assertFalse(active(self.c,self.time(24,23,month)))
            self.assertTrue(maxout_extra(self.c,self.time(25,0,month)))
            self.assertTrue(maxout_extra(self.c,self.time(27,18,month)))
            self.assertFalse(maxout_extra(self.c,self.time(27,19,month)))
            self.assertTrue(active(self.c,self.time(27,23,month)))
            self.assertFalse(active(self.c,self.time(28,0,month)))
        self.assertEqual(maxout_window(self.c,self.time(25))['class_a_pacing']['month_start'],'2026-12-28T00:00:00Z')
    def test_guard_and_write_envelope(self):
        now=self.time(26)
        status={'checkedAt':'2027-01-25T23:59:00Z','monthStart':'2026-12-28T00:00:00Z','selectedMode':'r2','r2ReadAllowed':True,'reasonCodes':[], 'usage':{'classA':950000,'classB':2000000,'storageBytes':5500000000}}
        self.assertEqual(paced_room(self.c,status,now),34000)
        c=deepcopy(self.c);c['crawler']['scheduled_latest_only']=True
        self.assertEqual(apply(c,now,status)['crawler']['maintenance_verification_budget'],16000)
        self.assertEqual(paced_room(self.c,status|{'usage':status['usage']|{'classA':984000}},now),1000)
        self.assertEqual(paced_room(self.c,status|{'usage':status['usage']|{'classA':985000}},now),0)
        self.assertEqual(paced_room(self.c,status|{'monthStart':'2027-01-28T00:00:00Z'},now),0)
        self.assertEqual(paced_room(self.c,status|{'checkedAt':'2027-01-25T20:00:00Z'},now),0)
        self.assertEqual(paced_room(self.c,status|{'usage':status['usage']|{'classB':5990000}},now),0)
        self.assertEqual(paced_room(self.c,status|{'usage':status['usage']|{'storageBytes':9350000000}},now),0)

    def test_early_cycle_opt_in_expires(self):
        c=deepcopy(self.c)
        now=datetime(2026,12,22,6,tzinfo=timezone.utc)
        self.assertTrue(maxout_extra(c,now))
        c["storage"]["maintenance_window"]["extra_rolling_enabled"]=False
        self.assertFalse(maxout_extra(c,now))
        self.assertTrue(maxout_extra(self.c,datetime(2026,12,27,18,tzinfo=timezone.utc)))
        self.assertFalse(maxout_extra(self.c,datetime(2026,12,27,19,tzinfo=timezone.utc)))
        self.assertFalse(maxout_extra(self.c,datetime(2026,12,28,1,tzinfo=timezone.utc)))

    def test_bounded_discovery_guard_and_expiry(self):
        from quota_maintenance import bounded_discovery_pages
        now=datetime(2026,12,23,12,tzinfo=timezone.utc)
        status={'checkedAt':'2026-12-23T11:59:00Z','monthStart':'2026-11-28T00:00:00Z','selectedMode':'r2','r2ReadAllowed':True,'reasonCodes':[],
                'usage':{'classA':820326,'classB':4202225,'storageBytes':5714303366},
                'limits':{'classAPause':995000,'classBPause':6000000,'storagePauseBytes':9400000000}}
        self.assertEqual(bounded_discovery_pages(self.c,status,now),34)
        c=deepcopy(self.c);c['crawler']['quota_bounded_discovery']=True
        result=apply(c,now,status)['crawler']
        self.assertEqual(result['explore_pages_per_run'],34)
        self.assertFalse(result['maintenance_verification_enabled'])
        self.assertFalse(result['image_archive_enabled'])
        near=status|{'usage':status['usage']|{'classA':980000}}
        self.assertEqual(bounded_discovery_pages(self.c,near,now),0)
        self.assertEqual(bounded_discovery_pages(self.c,status,datetime(2026,12,27,19,tzinfo=timezone.utc)),0)
        with self.assertRaises(RuntimeError):apply(deepcopy(c),now,near)

    def test_full_catalog_cleanup_fresh_and_bounded(self):
        now=datetime(2026,12,24,2,tzinfo=timezone.utc)
        status={'checkedAt':'2026-12-24T01:59:00Z','monthStart':'2026-11-28T00:00:00Z','selectedMode':'r2','r2ReadAllowed':True,'reasonCodes':[],
                'usage':{'classA':830443,'classB':4418301,'storageBytes':5770462148}}
        c=deepcopy(self.c);c['crawler'].update(quota_full_catalog_verification=True,scheduled_latest_only=True)
        result=apply(deepcopy(c),now,status)['crawler']
        self.assertEqual(result['maintenance_verification_budget'],16000)
        self.assertTrue(result['maintenance_verification_enabled'])
        self.assertFalse(result['image_archive_enabled'])
        with self.assertRaises(RuntimeError):apply(deepcopy(c),now,None)
        with self.assertRaises(RuntimeError):apply(deepcopy(c),now,status|{'usage':status['usage']|{'classA':980000}})
        with self.assertRaises(RuntimeError):apply(deepcopy(c),datetime(2026,12,27,19,tzinfo=timezone.utc),status)
