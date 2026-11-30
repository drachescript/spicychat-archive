import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from audit_storage_layout import audit, inventory, prefixes, quota_allows

A="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
B="bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
C="cccccccc-cccc-4ccc-8ccc-cccccccccccc"
S1="discovery/shards/day/one.json"
S2="discovery/shards/day/two.json"
S3="discovery/shards/day/three.json"
class S3:
    def __init__(self,pages):self.pages=list(pages)
    def list_objects_v2(self,**kwargs):return self.pages.pop(0)

class Store:
    bucket="test"
    def __init__(self,pages,rows=None):
        self.s3=S3(pages);self.rows=rows or {}
    def bot_key(self,bid):return f"bots/{bid[:2]}/{bid}.json"
    def get_json(self,key,default):return self.rows.get(key,default)

class StorageLayoutTests(unittest.TestCase):
    def test_overlap_and_actual_members_are_separate(self):
        a={"id":A,"firstSeenAt":"old"};b={"id":B};c={"id":C}
        s=Store([{"Contents":[{"Key":f"bots/aa/{A}.json","Size":10},
            {"Key":S1,"Size":30},{"Key":S2,"Size":40},{"Key":S3,"Size":50},
            {"Key":"indexes/discovery/aa.json","Size":5},
            {"Key":"indexes/discovery/bb.json","Size":6},
            {"Key":"media/aa/example.webp","Size":100}],"IsTruncated":False}],
            {"indexes/discovery/aa.json":{"schemaVersion":1,"prefix":"aa","count":1,"bots":{A:S1}},
             "indexes/discovery/bb.json":{"schemaVersion":1,"prefix":"bb","count":1,"bots":{B:S2}},
             S1:{"schemaVersion":1,"count":2,"records":{A:a,C:c}},
             S2:{"schemaVersion":1,"count":1,"records":{B:b}},
             S3:{"schemaVersion":1,"count":1,"records":{C:c}},
             f"bots/aa/{A}.json":{"id":A,"firstSeenAt":"old","extra":True}})
        r=audit(s,{})
        self.assertEqual(r["layout"]["bytes"],241)
        self.assertEqual(r["locatorOverlap"]["allReferencedMembersHaveStandalone"]["bytes"],30)
        group=r["actualShardSamples"]["allReferencedMembersHaveStandalone"]
        self.assertEqual(group["actualMembers"],2)
        self.assertEqual(group["actualMembersWithoutLocatorToThisShard"],1)
        self.assertEqual(group.get("allActualMembersHaveStandaloneShards",0),0)
        self.assertEqual(group["differentRecordsRequireHistoryReview"],1)
        self.assertNotIn(A,str(r))
        self.assertTrue(r["readOnly"])
    def test_incomplete_listing_fails(self):
        s=Store([{"Contents":[],"IsTruncated":True,"NextContinuationToken":"next"}])
        with self.assertRaises(RuntimeError):inventory(s,prefixes({}),max_pages=1)
    def test_quota_fails_closed(self):
        self.assertFalse(quota_allows({},{}))
        status={"selectedMode":"r2","r2ReadAllowed":True,"usage":{"classA":100,"classB":100,"storageBytes":100}}
        self.assertTrue(quota_allows(status,{}))
        status["usage"]["classA"]=940000
        self.assertFalse(quota_allows(status,{}))
