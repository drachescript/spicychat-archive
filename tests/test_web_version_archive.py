import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import web_version_archive as w
import web_capture_import as imp

HTML=b'<html><head><meta name="app-version" content="4.13.6"><script src="/assets/index-abc.js"></script></head><body><input type="password" value="private"><div id="private-id" class="private-class">private message</div><script>private token</script></body></html>'
class VersionTests(unittest.TestCase):
    def test_structure_and_version(self):
        p=w.inspect_html(HTML)
        self.assertEqual(p["version"],"4.13.6")
        self.assertEqual(p["assets"],[w.ORIGIN+"/assets/index-abc.js"])
        self.assertNotIn(b"private",p["html"])
        self.assertEqual(p["counts"]["input:password"],1)
        self.assertIsNone(w.inspect_html(HTML+b'<meta name="app-version" content="4.13.7">')["version"])
        self.assertIsNone(w.asset_url("https://evil.example/assets/test.js"))
        self.assertIsNone(w.asset_url("/assets/test.js?token=123"))
    def test_new_complete_known_detection_only(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);(root/"catalog.json").write_text('{"schemaVersion":1,"versions":{}}')
            calls=[]
            def get(url,limit,kind):
                calls.append(url);return HTML if kind=="html" else b"synthetic-js"
            self.assertTrue(w.run(root,get,"2026-12-04T00:00:00Z"))
            data=json.loads((root/"catalog.json").read_text())
            self.assertEqual(data["versions"]["4.13.6"]["completeness"],"complete")
            self.assertEqual(len(list((root/"objects").iterdir())),1)
            self.assertEqual(len(calls),3)
            calls.clear()
            self.assertTrue(w.run(root,get,"2026-12-04T01:00:00Z"))
            self.assertEqual(calls,[w.ORIGIN+"/"])
    def test_incomplete_retry_and_no_version(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);(root/"catalog.json").write_text('{"schemaVersion":1,"versions":{}}')
            calls=[]
            def get(url,limit,kind):
                calls.append(url)
                return HTML if url==w.ORIGIN+"/" else b"<html></html>" if kind=="html" else b"synthetic"
            w.run(root,get,"2026-12-04T00:00:00Z");calls.clear()
            w.run(root,get,"2026-12-04T01:00:00Z")
            self.assertEqual(calls,[w.ORIGIN+"/"])
            self.assertFalse(w.run(root,lambda *a:b"<html/>","2026-12-04T02:00:00Z"))
            d=json.loads((root/"catalog.json").read_text())
            self.assertEqual(d["currentObservedVersion"],"4.13.6")
            self.assertEqual(d["lastCheckStatus"],"app-version-missing-or-conflicting")
    def test_import_projection_and_strict_rejection(self):
        d=imp.project(HTML,"4.13.6","2026-12-04T00:00:00Z","inspector","chat","modal")
        self.assertNotIn("private",json.dumps(d))
        with self.assertRaises(ValueError):imp.validate({**d,"rawHtml":"private"})
        with self.assertRaises(ValueError):imp.validate({**d,"route":"chat/123"})
        with self.assertRaises(ValueError):imp.validate({**d,"apiEvidence":[{"method":"GET","routeTemplate":"/chat/private","status":200,"classification":"observed-passive"}]})
        with self.assertRaises(ValueError):imp.project(HTML,"4.13.7","2026-12-04T00:00:00Z","inspector","chat","modal")
    def test_reviewed_coverage_is_idempotent_and_omits_fingerprint(self):
        d=imp.project(HTML,"4.13.6","2026-12-04T00:00:00Z","inspector","chat","modal")
        d["apiEvidence"]=[{"method":"GET","routeTemplate":"/characters/:botId","status":200,"classification":"observed-passive"}]
        c={"schemaVersion":1,"versions":{}}
        imp.add_reviewed_coverage(c,d);imp.add_reviewed_coverage(c,d)
        row=c["versions"]["4.13.6"]
        self.assertEqual(len(row["authenticatedCoverage"]),1)
        self.assertEqual(len(row["apiEvidence"]),1)
        self.assertIsNone(row["firstObservedAt"])
        self.assertNotIn("structureSha256",json.dumps(c))
        self.assertNotIn("counts",json.dumps(c))
    def test_diff_does_not_infer_missing_pages(self):
        a={"version":"4.13.5","pages":{"home":{"status":"captured","structureSha256":"a","counts":{"div":1}}},"assets":{}}
        b={"version":"4.13.6","pages":{"home":{"status":"captured","structureSha256":"b","counts":{"div":2}},"recommendations":{"status":"http-403"}},"assets":{}}
        self.assertEqual(w.compare(a,b)["pages"],{"home":{"structureChanged":True,"countChanges":{"div":1}}})
