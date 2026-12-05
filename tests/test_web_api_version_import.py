import sys,json,copy
from pathlib import Path
from unittest import TestCase
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
import web_api_version_import as imp

class ApiVersionTests(TestCase):
    def fixture(self):
        return json.loads((ROOT/"data/web-api-version-fixture.json").read_text())
    def test_independent_and_idempotent(self):
        d=self.fixture()
        catalog={"schemaVersion":1,"versions":{"1.2.5":{"version":"1.2.5"}},"currentObservedVersion":"1.2.5","lastCheckAt":"test"}
        original=copy.deepcopy(catalog)
        imp.add_reviewed_observations(catalog,d)
        imp.add_reviewed_observations(catalog,d)
        self.assertEqual(len(catalog.pop("apiVersionObservations")),1)
        self.assertEqual(catalog,original)
    def test_reported_evidence_unknowns(self):
        d=self.fixture()|{"classification":"owner-reported-aggregate","observedFrom":None,"observedTo":None,"headerName":None,"method":None,"routeTemplate":None,"eligibleResponses":None}
        self.assertEqual(imp.validate(d),d)
        with self.assertRaises(ValueError):imp.validate(d|{"classification":"observed-passive-aggregate"})
    def test_strict_validation(self):
        d=self.fixture()
        for bad in ({"rawHeaders":{}},{"messageUuid":"private"},{"versionCounts":{"1.2.3":4}},{"headerBearingResponses":True},{"eligibleResponses":4},{"observedTo":"2025-01-01T10:00:00Z"},{"headerName":"authorization"},{"routeTemplate":"/chat/private"},{"versionCounts":{"private":5}},{"observedTo":None},{"producerVersion":"private"}):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):imp.validate(d|bad)
