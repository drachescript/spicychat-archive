import base64
import copy
import gzip
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
import web_api_version_companion as final
import web_api_version_companion_draft as draft
import web_api_version_import as v1
from test_web_api_version_companion_draft import fixture

def finalized(doc):
    return dict(copy.deepcopy(doc), contract=final.CONTRACT, contractStatus=final.STATUS)

class FinalCompanionTests(unittest.TestCase):
    def test_all_21_approved_fixture_candidates(self):
        files = [
            ("inspector-v028-aggregate-expectations.json.gz.b64",9),
            ("inspector-v029-duration-expectations.json.gz.b64",5),
            ("inspector-v028-final-header-expectations.json.gz.b64",7),
        ]
        total = 0
        for filename, expected in files:
            raw = gzip.decompress(base64.b64decode((ROOT/"tests"/"fixtures"/filename).read_text().strip(),validate=True))
            rows = json.loads(raw)["cases"]
            self.assertEqual(len(rows),expected)
            for row in rows:
                with self.subTest(case=row["name"]):
                    original = row["expectedCompanion"]
                    doc = finalized(original)
                    self.assertEqual(final.validate(doc),doc)
                    self.assertEqual({k:v for k,v in doc.items() if k not in ("contract","contractStatus")},
                                     {k:v for k,v in original.items() if k not in ("contract","contractStatus")})
                    self.assertEqual(draft.validate(original),original)
                    with self.assertRaises(ValueError):final.validate(original)
                    with self.assertRaises(ValueError):draft.validate(doc)
                    with self.assertRaises(ValueError):v1.validate(doc)
                    if row["expectedV1"] is not None:
                        self.assertEqual(v1.validate(row["expectedV1"]),row["expectedV1"])
                    total += 1
        self.assertEqual(total,21)

    def test_review_is_explicit_idempotent_and_isolated(self):
        legacy = json.loads((ROOT/"data"/"web-api-version-fixture.json").read_text())
        catalog = {"schemaVersion":1,"versions":{"4.13.8":{"version":"4.13.8"}},
                   "currentObservedVersion":"4.13.8","lastCheckAt":"unchanged",
                   "apiVersionObservations":[legacy]}
        before = copy.deepcopy(catalog)
        doc = finalized(fixture())
        with self.assertRaises(ValueError):final.add_reviewed_companion(catalog,doc)
        self.assertEqual(catalog,before)
        with self.assertRaises(ValueError):final.add_reviewed_companion(catalog,fixture(),approve_public_metadata=True)
        self.assertEqual(catalog,before)
        for _ in range(2):
            self.assertIs(final.add_reviewed_companion(catalog,doc,approve_public_metadata=True),catalog)
        self.assertEqual(catalog[final.HISTORY_KEY],[doc])
        self.assertIsNone(catalog[final.HISTORY_KEY][0]["producerVersion"])
        second = dict(doc, reportDate="2026-12-09")
        final.add_reviewed_companion(catalog,second,approve_public_metadata=True)
        self.assertEqual(catalog.pop(final.HISTORY_KEY),[doc,second])
        self.assertEqual(catalog,before)

    def test_reject_invalid_markers_and_privacy_fields(self):
        for patch in ({"contract":draft.CONTRACT},{"contractStatus":"proposal-only"},{"contractStatus":"approved"},
                      {"schemaVersion":True},{"schemaVersion":2},{"rawHeaders":{}},{"recordingId":"fictional"},
                      {"producerVersion":"0.1.29"}):
            with self.subTest(patch=patch):
                with self.assertRaises(ValueError):final.validate(finalized(fixture())|patch)
        bad = {"schemaVersion":1,"versions":{},final.HISTORY_KEY:[fixture()]}
        before = copy.deepcopy(bad)
        with self.assertRaises(ValueError):final.add_reviewed_companion(bad,finalized(fixture()),approve_public_metadata=True)
        self.assertEqual(bad,before)

    def test_utf8_file_limits_duplicate_keys_and_nonfinite(self):
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)/"final.json"
            doc=finalized(fixture())
            raw=json.dumps(doc,ensure_ascii=False,separators=(",",":")).encode("utf-8")
            for n in (final.MAX_BYTES-1,final.MAX_BYTES):
                p.write_bytes(raw+b" "*(n-len(raw)))
                self.assertEqual(final.load(p),doc)
            for data in (raw+b" "*(final.MAX_BYTES+1-len(raw)),b'{"contract":"x","contract":"y"}',
                         b'{"sample":NaN}',b'\xff'):
                p.write_bytes(data)
                with self.assertRaises(ValueError):final.load(p)

    def test_catalog_history_cap(self):
        doc=finalized(fixture())
        catalog={"schemaVersion":1,"versions":{},final.HISTORY_KEY:[doc]*final.MAX_REPORTS}
        final.add_reviewed_companion(catalog,doc,approve_public_metadata=True)
        with self.assertRaises(ValueError):
            final.add_reviewed_companion(catalog,dict(doc,reportDate="2026-12-09"),approve_public_metadata=True)
        self.assertEqual(len(catalog[final.HISTORY_KEY]),final.MAX_REPORTS)
