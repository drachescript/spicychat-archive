import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from audit_storage_layout import audit, inventory, prefixes, quota_allows, object_metadata, structurally_contains, read_locators

A="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
B="bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
C="cccccccc-cccc-4ccc-8ccc-cccccccccccc"
S1="discovery/shards/day/one.json"
S2="discovery/shards/day/two.json"
S3="discovery/shards/day/three.json"
class FakeS3:
    def __init__(self,pages):self.pages=list(pages)
    def list_objects_v2(self,**kwargs):return self.pages.pop(0)

class Store:
    bucket="test"
    def __init__(self,pages,rows=None):
        self.s3=FakeS3(pages);self.rows=rows or {}
    def bot_key(self,bid):return f"bots/{bid[:2]}/{bid}.json"
    def get_json(self,key,default):return self.rows.get(key,default)

class StorageLayoutTests(unittest.TestCase):
    def test_overlap_and_actual_members_are_separate(self):
        a={"id":A,"firstSeenAt":"old"};b={"id":B};c={"id":C}
        pairs=[(f"bots/aa/{A}.json",10),(S1,30),(S2,40),(S3,50),
               ("indexes/discovery/aa.json",5),("indexes/discovery/bb.json",6),
               ("media/aa/example.webp",100)]
        entries=[dict(Key=key,Size=size) for key,size in pairs]
        self.assertEqual(sum(object_metadata(row)[1] for row in entries),241)
        s=Store([{"Contents":entries,"IsTruncated":False}],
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
        self.assertEqual(group["structurallyContainedDifferentRecords"],1)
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

    def test_invalid_metadata_is_rejected_without_leaking_keys(self):
        for row in ({"Key":"secret","Size":True},{"Key":"secret","Size":-1},
                    {"Key":"secret","Size":"10"},{"Key":"secret"}, {"Size":10},None):
            with self.subTest(row=row):
                with self.assertRaises(RuntimeError) as e:object_metadata(row)
                self.assertNotIn("secret",str(e.exception))
    def test_structural_containment_is_conservative(self):
        self.assertTrue(structurally_contains({"a":{"b":1,"c":2}},{"a":{"b":1}}))
        self.assertFalse(structurally_contains({"a":[1,2]},{"a":[1]}))
        self.assertFalse(structurally_contains({"a":True},{"a":1}))
        self.assertFalse(structurally_contains({"a":2},{"a":1}))
    def test_locator_conflict_and_missing_target_are_not_consistent(self):
        loc="indexes/discovery/aa.json"
        journal="_meta/discovery-locator-journal/j.json"
        store=Store([], {loc:{"schemaVersion":1,"prefix":"aa","count":1,"bots":{A:S1}},
                         journal:{"schemaVersion":1,"ids":[A],"shard":S2}})
        _,_,r=read_locators(store,[loc],[journal],{S1:30},prefixes({}),{A})
        self.assertEqual(r["idsWithConflictingShardTargets"],1)
        self.assertEqual(r["referencesToAbsentShardsWithStandalone"],1)
        self.assertFalse(r["referenceConsistencyVerified"])

    def test_history_evidence_and_compression(self):
        from audit_storage_layout import historical_value_evidence, compression_evidence
        old={"lastKnown":{"name":"before","title":"same","missing":"lost"}}
        new={"lastKnown":{"name":"after","title":"same"},"fieldHistory":[{"path":"name","from":"before","to":"after"}]}
        c=historical_value_evidence(old,new)
        self.assertEqual(c["originalFieldsInLastKnown"],1)
        self.assertEqual(c["originalFieldsInSamePathHistory"],1)
        self.assertEqual(c["originalFieldsWithoutExactEvidence"],1)
        self.assertGreater(compression_evidence(old)["gzip6Bytes"],0)

    def test_snapshot_table_roundtrip_preserves_repeated_observations(self):
        from audit_storage_layout import snapshot_roundtrip_evidence
        row={"versions":[{"at":"one","source":"a","snapshot":{"entries":["same"]}},
                         {"at":"two","source":"b","snapshot":{"entries":["same"]}},
                         {"at":"three","source":"a","snapshot":{"entries":["different"]}}],"history":[{"at":"one"}]}
        import copy
        before=copy.deepcopy(row)
        result=snapshot_roundtrip_evidence(row)
        self.assertEqual(result["snapshotRoundtripVerified"],1)
        self.assertEqual(result["snapshotRoundtripVersions"],3)
        self.assertEqual(result["snapshotRoundtripUniqueSnapshots"],2)
        self.assertEqual(row,before)
        self.assertEqual(snapshot_roundtrip_evidence({"versions":[{}]}),{})
