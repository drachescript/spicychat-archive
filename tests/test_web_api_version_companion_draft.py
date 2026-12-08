import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import web_api_version_companion_draft as draft

AT="2026-12-07T16:00:00.000Z"
def timing(n):
    return dict(zip(draft.TIMING_COUNTS,[n,0,0])) | {k:123.125 if n else None for k in draft.STATS}
def cohort(n):
    return {"responseCount":n,"firstObservedAt":AT if n else None,"lastObservedAt":AT if n else None,
        "httpStatusCounts":{"200":n} if n else {},"responseDurationMs":timing(n),
        "durationByTransport":{"fetch":{"responseCount":n,**timing(n)}} if n else {}}
def fixture(n=1):
    quality={k:n if k=="valid" else 0 for k in draft.QUALITY}
    return copy.deepcopy(draft.CONSTANTS)|{"reportDate":"2026-12-08","producerVersion":None,"exporterVersion":"0.1.28",
        "observedFrom":AT if n else None,"observedTo":AT if n else None,
        "coverage":dict.fromkeys(draft.COVERAGE,0)|{"scannedNetworkRows":n,"routeResponseRows":n,"eligibleResponses":n,
            "unknownProducerResponses":n,"producerVersionCounts":{}},
        "headerQuality":{"responseApiVersion":quality.copy(),"requestAppVersion":quality.copy()},
        "pairCoverage":{"pairedResponses":n,"unpairedResponses":0,"equalVersionResponses":0,"differentVersionResponses":n},
        "versionPairs":[{"requestAppVersion":"4.13.8","responseApiVersion":"4.13.10","responseCount":n}] if n else [],
        "overall":cohort(n),"apiVersions":[{"apiVersion":"4.13.10",**cohort(n)}] if n else []}

class DraftTests(unittest.TestCase):
    def test_independent_synthetic_valid_and_empty(self):
        for n in (0,1,10):
            self.assertEqual(draft.validate(fixture(n)),fixture(n))
    def test_ambiguity_and_duplicate_accounting(self):
        d=fixture()
        d["coverage"].update(scannedNetworkRows=4,routeResponseRows=4,duplicateRepresentations=2,
            ambiguousIdentityGroups=1,excludedAmbiguousRows=2)
        draft.validate(d)
        d["coverage"]["excludedAmbiguousRows"]=1
        with self.assertRaises(ValueError): draft.validate(d)
    def test_known_producer_must_reconcile(self):
        d=fixture()
        d["coverage"].update(knownProducerResponses=1,unknownProducerResponses=0,producerVersionCounts={"0.1.28":1})
        with self.assertRaises(ValueError): draft.validate(d)
        d["producerVersion"]="0.1.28"
        draft.validate(d)
    def test_reject_bad_fields_and_counts(self):
        for mutate in (
            lambda d:d.update(rawHeaders={}),
            lambda d:d["coverage"].update(eligibleResponses=True),
            lambda d:d["versionPairs"].append(d["versionPairs"][0]),
            lambda d:d["versionPairs"][0].update(responseCount=2),
            lambda d:d["apiVersions"][0].update(firstObservedAt="2026-12-06T00:00:00Z"),
            lambda d:d["overall"]["durationByTransport"]["fetch"].update(sampleCount=0),
            lambda d:d["headerQuality"]["requestAppVersion"].update(unavailable=1),
            lambda d:d.update(producerVersion="0.1.28"),
            lambda d:d["overall"]["httpStatusCounts"].update({"000":1}),
            lambda d:d["overall"]["responseDurationMs"].update(median=float("nan")),
        ):
            d=fixture();mutate(d)
            with self.assertRaises(ValueError):draft.validate(d)
    def test_reproduced_v028_median_rounding_bug(self):
        d=fixture()
        for c in (d["overall"],d["apiVersions"][0]):
            for t in (c["responseDurationMs"],c["durationByTransport"]["fetch"]):
                t.update({k:1.23456 for k in draft.STATS});t["median"]=1.235
        with self.assertRaisesRegex(ValueError,"monotonic"):draft.validate(d)
        for c in (d["overall"],d["apiVersions"][0]):
            for t in (c["responseDurationMs"],c["durationByTransport"]["fetch"]):
                t.update({k:1.235 for k in draft.STATS})
        draft.validate(d)
    def test_strict_json_boundary(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"draft.json";p.write_text(json.dumps(fixture()))
            draft.load(p)
            for raw in ('{"x":1,"x":2}', '{"x":NaN}'," "*(draft.MAX_BYTES+1)):
                p.write_text(raw)
                with self.assertRaises(ValueError):draft.load(p)

class InspectorSuppliedFixtureTests(unittest.TestCase):
    def test_all_nine_exact_inspector_aggregate_expectations(self):
        import base64, gzip, hashlib
        import web_api_version_import as v1
        p=Path(__file__).resolve().parent/"fixtures"/"inspector-v028-aggregate-expectations.json.gz.b64"
        raw=gzip.decompress(base64.b64decode(p.read_text().strip(),validate=True))
        self.assertEqual(hashlib.sha256(raw).hexdigest(),"c225637dd0e6d15636f70450079d4601b2654607658b66a2d7aded849cc7b4b3")
        rows=json.loads(raw)["cases"]
        self.assertEqual(len(rows),9)
        valid=0
        for row in rows:
            with self.subTest(case=row["name"]):
                d=row["expectedCompanion"]
                self.assertEqual(draft.validate(d),d)
                v=row["expectedV1"]
                if v is None:
                    self.assertEqual(d["headerQuality"]["responseApiVersion"]["valid"],0)
                    continue
                valid+=1
                self.assertEqual(v1.validate(v),v)
                self.assertEqual(v["eligibleResponses"],d["coverage"]["eligibleResponses"])
                self.assertEqual(v["headerBearingResponses"],d["headerQuality"]["responseApiVersion"]["valid"])
                self.assertEqual(v["versionCounts"],{x["apiVersion"]:x["responseCount"] for x in d["apiVersions"]})
                self.assertEqual((v["observedFrom"],v["observedTo"]),(d["observedFrom"],d["observedTo"]))
                catalog={"schemaVersion":1,"versions":{}}
                v1.add_reviewed_observations(catalog,v)
                v1.add_reviewed_observations(catalog,v)
                self.assertEqual(catalog["apiVersionObservations"],[v])
                self.assertEqual(catalog["versions"],{})
                with self.assertRaises(ValueError):v1.add_reviewed_observations(catalog,d)
                self.assertEqual(catalog["apiVersionObservations"],[v])
        self.assertEqual(valid,8)

    def test_v029_five_duration_fixtures(self):
        import base64, gzip, hashlib
        import web_api_version_import as v1
        p=Path(__file__).resolve().parent/"fixtures"/"inspector-v029-duration-expectations.json.gz.b64"
        raw=gzip.decompress(base64.b64decode(p.read_text().strip(),validate=True))
        self.assertEqual(hashlib.sha256(raw).hexdigest(),"e21d524b20f2bef80b5025b363ea5fea9186a73ae21d9939e16b1446ffa75a18")
        rows=json.loads(raw)["cases"]
        self.assertEqual(len(rows),5)
        for row in rows:
            with self.subTest(case=row["name"]):
                d=row["expectedCompanion"]
                self.assertEqual(d["exporterVersion"],"0.1.29")
                self.assertEqual(draft.validate(d),d)
                v=row["expectedV1"]
                self.assertEqual(v1.validate(v),v)
                self.assertEqual(v["eligibleResponses"],d["coverage"]["eligibleResponses"])
                self.assertEqual(v["headerBearingResponses"],d["headerQuality"]["responseApiVersion"]["valid"])
                self.assertEqual(v["versionCounts"],{x["apiVersion"]:x["responseCount"] for x in d["apiVersions"]})
                self.assertEqual((v["observedFrom"],v["observedTo"]),(d["observedFrom"],d["observedTo"]))
                catalog={"schemaVersion":1,"versions":{}}
                v1.add_reviewed_observations(catalog,v)
                v1.add_reviewed_observations(catalog,v)
                self.assertEqual(catalog["apiVersionObservations"],[v])
                with self.assertRaises(ValueError):v1.add_reviewed_observations(catalog,d)
                self.assertEqual(catalog["apiVersionObservations"],[v])
    def test_reject_excess_precision_even_when_monotonic(self):
        d=fixture()
        for c in (d["overall"],d["apiVersions"][0]):
            for timing in (c["responseDurationMs"],c["durationByTransport"]["fetch"]):
                timing.update({k:1.23456 for k in draft.STATS})
        with self.assertRaisesRegex(ValueError,"millisecond precision"):draft.validate(d)

    def test_v028_final_seven_header_fixtures(self):
        import base64, gzip, hashlib
        import web_api_version_import as v1
        p=Path(__file__).resolve().parent/"fixtures"/"inspector-v028-final-header-expectations.json.gz.b64"
        raw=gzip.decompress(base64.b64decode(p.read_text().strip(),validate=True))
        self.assertEqual(hashlib.sha256(raw).hexdigest(),"69c87a6624db330424ba1d5518cb3abb087e0e909d3d96c49877528f04de07d4")
        rows=json.loads(raw)["cases"]
        self.assertEqual(len(rows),7)
        categories=["malformed","malformed","malformed","conflicting","malformed","conflicting","conflicting"]
        for row,category in zip(rows,categories):
            with self.subTest(case=row["name"]):
                d=row["expectedCompanion"]
                self.assertEqual(d["exporterVersion"],"0.1.28")
                self.assertEqual(draft.validate(d),d)
                self.assertEqual(d["coverage"]["eligibleResponses"],1)
                for quality in d["headerQuality"].values():
                    self.assertEqual(quality,{k:int(k==category) for k in draft.QUALITY})
                self.assertIsNone(row["expectedV1"])
                self.assertEqual(d["versionPairs"],[])
                self.assertEqual(d["apiVersions"],[])
                catalog={"schemaVersion":1,"versions":{}}
                with self.assertRaises(ValueError):v1.add_reviewed_observations(catalog,d)
                self.assertEqual(catalog,{"schemaVersion":1,"versions":{}})
