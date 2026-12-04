import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from public_performance import performance_meta, PortfolioResearch, cohorts, ranking_samples
from character_optimization_research import Stats
from unittest.mock import MagicMock
A="2026-12-04T00:00:00Z"
B="2026-11-27T00:00:00Z"
def record():
    return {"id":"test","status":{"current":"public"},"availabilityHistory":[{"status":"public","source":"typesense","from":B}],"current":{"typesense":{"num_messages":10,"createdAt":"2026-11-01T00:00:00Z","definition_size_category":"small","definition_visible":True,"has_lorebooks":False,"greeting":"hello","tags":["Fantasy"]}},"lastKnown":{"tags":["Fantasy"]},"sources":{"typesense":{"lastSeenAt":A}},"metrics":{"history":[{"source":"typesense","at":B,"num_messages":12},{"source":"qol-bot-status-import","at":B,"num_messages":100}]}}
class PublicPerformanceTests(unittest.TestCase):
    def test_same_snapshot_age_and_signed_change(self):
        r=record();m=performance_meta(r)
        self.assertEqual(m["ageBand"],"31-90d")
        self.assertEqual(m["change7d"]["delta"],-2)
        self.assertTrue(m["tagsMatch"])
        del r["current"]["typesense"]["createdAt"]
        r["firstSeenAt"]=B
        self.assertIsNone(performance_meta(r)["ageDays"])
    def test_latest_listing_and_missing_history(self):
        r=record()
        r["current"]["typesense:latest"]=r["current"].pop("typesense")
        r["sources"]["typesense:latest"]=r["sources"].pop("typesense")
        r["availabilityHistory"][0]["source"]="typesense:latest"
        r["metrics"]=None
        self.assertEqual(performance_meta(r)["source"],"typesense:latest")
    def test_private_and_missing_source_excluded(self):
        r=record();r["current"]["typesense"]["visibility"]="private"
        self.assertIsNone(performance_meta(r))
        r=record();r["status"]["current"]="unverified-import"
        self.assertIsNone(performance_meta(r))
    def test_aggregate_and_freshness(self):
        r=record();m=performance_meta(r);p=PortfolioResearch(A)
        p.add("id",{"status":"public","performance":m},["fantasy"])
        self.assertEqual(p.report()["coverage"]["aged"],1)
        self.assertEqual(p.tags["fantasy|typesense|31-90d"]["sum"],10)
        self.assertEqual(p.leaders["typesense|31-90d|declining"][0]["delta"],-2)
        p.add("old",{"status":"public","performance":{**m,"at":"2026-01-01T00:00:00Z"}},["fantasy"])
        self.assertEqual(p.report()["coverage"]["freshWithin30d"],1)
        s=Stats();cohorts(r,s)
        self.assertEqual(s.c["performance/typesense/31-90d/size/small/messages/count"],1)
        self.assertEqual(s.c["performance/typesense/31-90d/lorebook/false/messages/sum"],10)
    def test_ranking_samples_skip_carried_forward_payloads(self):
        store=MagicMock();store.rankings_prefix="rankings";store.bucket="b";store.key.side_effect=lambda *p:"/".join(p)
        ident="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
        store.s3.list_objects_v2.return_value={"Contents":[{"Key":"snapshot.json","Size":100}]}
        store.get_json.side_effect=[{"schemaVersion":2,"capturedAt":at,"listings":{"popular":[ident]},"metrics":{"popular":{ident:{"num_messages":v}}}} for at,v in [("2026-12-02T00:00:00Z",1),("2026-12-03T00:00:00Z",1),(A,2)]]
        snaps=ranking_samples(store,A,3)
        self.assertEqual(len(snaps),2);self.assertEqual(store.get_json.call_count,3)
        p=PortfolioResearch(A,snaps);p.add(ident,{"status":"public"},["fantasy"])
        self.assertEqual(p.ranking_report({"fantasy"})[1]["tags"]["fantasy"]["sum"],2)
