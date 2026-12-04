import sys,json,tempfile
from pathlib import Path
from unittest import TestCase
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import web_guest_capture as g
import web_release_discovery as r
import web_version_archive as w
class GuestTests(TestCase):
    def test_no_native_api_or_auth_or_external(self):
        target=w.ORIGIN+"/"
        self.assertEqual(g.allowed(target,"GET","document",target),"html")
        self.assertEqual(g.allowed(w.ORIGIN+"/assets/main.js","GET","script",target),"asset")
        for url,method,resource in [(target,"POST","document"),(w.ORIGIN+"/api/chat","GET","fetch"),(w.ORIGIN+"/chat","GET","document"),("https://other.example/assets/main.js","GET","script"),(w.ORIGIN+"/assets/main.js?x=1","GET","script")]:
            self.assertIsNone(g.allowed(url,method,resource,target))
    def test_projection_and_pending(self):
        raw=b'<html><head><meta name="app-version" content="4.13.6"></head><body><button data-id="secret">PRIVATE EXAMPLE</button></body></html>'
        row={"version":"4.13.6","completeness":"complete","pages":{"home":{"structureSha256":"different"}}}
        p,body=g.project(raw,row,"home",2,"2026-12-04T12:00:00Z")
        self.assertEqual(p["status"],"observed");self.assertNotIn(b"PRIVATE",body);self.assertNotIn(b"secret",body)
        c={"lastCheckStatus":"http-meta-confirmed","currentObservedVersion":"4.13.6","versions":{"4.13.6":row}}
        self.assertEqual(len(g.pending(c,"2026-12-04T12:00:00Z")),2)
        row["guestPages"]={"home":p}
        self.assertNotIn("home",g.pending(c,"2026-12-04T12:00:00Z"))
        with self.assertRaises(ValueError):g.project(raw,row|{"version":"4.13.7"},"home",0,"2026-12-04T12:00:00Z")
    def test_blog_bounds_and_no_version_attribution(self):
        raw=b'<a href="/pages/blog/feature">title</a><a href="https://evil.example/pages/blog/no">no</a><a href="/pages/blog/test?uid=123">no</a>'
        self.assertEqual(r.extract(raw),[w.ORIGIN+"/pages/blog/feature"])
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);(p/"catalog.json").write_text("{}")
            r.run(p,"2026-12-04T12:00:00Z",lambda:raw)
            c=json.loads((p/"catalog.json").read_text());entry=next(iter(c["announcementDiscovery"]["candidates"].values()))
            self.assertIsNone(entry["version"]);self.assertIsNone(entry["publishedAt"])
            r.run(p,"2026-12-05T12:00:00Z",lambda: self.fail("weekly gate failed"))
