import unittest
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from qol_projection_backfill import ProjectionBackfill, allowed, batch_limit
AT="2026-12-21T00:00:00Z"
ID="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
ID2="bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
class Store:
    meta_prefix="meta"
    def __init__(self):self.data={};self.reads=[];self.writes=[]
    def key(self,*parts):return "/".join(parts)
    def bot_key(self,id):return "bots/"+id
    def get_json(self,key,default=None):self.reads.append(key);return self.data.get(key,default)
    def put_json(self,key,data,public=False):self.writes.append((key,public));self.data[key]=data
    def flush_usage(self,force=False):pass
def record(id,state="public"):
    return {"id":id,"status":{"current":state},"availabilityHistory":[{"status":"public","source":"typesense","from":AT}],
            "current":{"typesense":{"name":"Hogwarts","creator_username":"x"}},"sources":{"typesense":{"lastSeenAt":AT}}}
class BackfillTests(unittest.TestCase):
    def test_checkpoint_and_public_only(self):
        s=Store();s.data[s.bot_key(ID)]=record(ID);s.data[s.bot_key(ID2)]=record(ID2,"private")
        shard={"schemaVersion":3,"generatedAt":AT,"creators":{"x":{"bots":{ID:{"status":"public"},ID2:{"status":"public"}}}}}
        b=ProjectionBackfill(s,AT,limit=1);b.transform(0,shard);b.finish()
        self.assertEqual(shard["creators"]["x"]["bots"][ID]["recommendationPublic"]["projectionVersion"],5)
        self.assertEqual(shard["creators"]["x"]["bots"][ID]["classificationVersion"],1)
        self.assertEqual(b.attempted,1);self.assertFalse(b.done)
        self.assertEqual(s.writes,[("indexes/creators/00.json",True),("meta/qol-projection-backfill-v1.json",False)])
        b=ProjectionBackfill(s,AT,limit=2);b.transform(0,shard);b.finish()
        self.assertTrue(b.done);self.assertEqual(b.attempted,1)
        self.assertNotIn("recommendationPublic",shard["creators"]["x"]["bots"][ID2])
        self.assertEqual(s.reads.count(s.bot_key(ID)),1)
        self.assertFalse(any(k.startswith("bots/") for k,_ in s.writes))
    def test_already_restricted_source_clears_stale_candidate(self):
        s=Store()
        s.data[s.bot_key(ID)]={"id":ID,"status":{"current":"public"},"importPrivacyVersion":2,
                              "current":{},"lastKnown":{}}
        meta={"status":"public","recommendationPublic":{"schemaVersion":1,"source":"typesense","projectionVersion":4}}
        shard={"schemaVersion":3,"generatedAt":AT,"creators":{"x":{"bots":{ID:meta}}}}
        b=ProjectionBackfill(s,AT,limit=1)
        b.transform(0,shard);b.finish()
        self.assertIsNone(meta["recommendationPublic"])
        self.assertFalse(any(k.startswith("bots/") for k,_ in s.writes))

    def test_quota_guard(self):
        status={"usage":{"classA":900000,"classB":1000000,"storageBytes":1},
                "limits":{"classAPause":995000,"classBPause":9900000,"storagePauseBytes":9000000000}}
        self.assertTrue(allowed(status))
        status["usage"]["classA"]=990000
        self.assertFalse(allowed(status))

    def test_adaptive_batch_keeps_small_batch_when_room_is_lower(self):
        s={"usage":{"classA":808895,"classB":3877526,"storageBytes":5646564421},
           "limits":{"classAPause":995000,"classBPause":6000000,"storagePauseBytes":9400000000}}
        self.assertEqual(batch_limit(s),30000)
        s["usage"]["classB"]=5700000
        self.assertEqual(batch_limit(s),10000)
        s["usage"]["classA"]=990000
        self.assertEqual(batch_limit(s),0)
