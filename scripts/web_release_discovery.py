"""Bounded weekly discovery of official public blog links, not release attribution."""
import argparse
from datetime import timedelta
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from urllib.parse import urljoin,urlsplit
from urllib.request import Request,build_opener
import web_version_archive as web

BLOG=web.ORIGIN+"/pages/blog"
SLUG=re.compile(r"^/pages/blog/[a-zA-Z0-9-]{1,120}/?$")
MAX_CANDIDATES=2000
class Links(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True);self.links=set()
    def handle_starttag(self,tag,attrs):
        if tag!="a":return
        url=urlsplit(urljoin(BLOG,dict(attrs).get("href") or ""))
        if url.scheme=="https" and url.netloc=="spicychat.ai" and SLUG.fullmatch(url.path) and not url.query and not url.fragment:
            self.links.add(web.ORIGIN+url.path.rstrip("/"))
def extract(raw):
    parser=Links();parser.feed(raw.decode("utf-8","replace"));parser.close()
    return sorted(parser.links)
def fetch():
    req=Request(BLOG,headers={"User-Agent":"SpicyChat-Archive-VersionWatch/1.0","Accept":"text/html","Accept-Encoding":"identity"})
    with build_opener(web.NoRedirect()).open(req,timeout=15) as response:
        if response.status!=200 or response.headers.get_content_type()!="text/html":raise ValueError("unexpected response")
        raw=response.read(web.HTML_LIMIT+1)
        if len(raw)>web.HTML_LIMIT:raise ValueError("size limit")
        return raw
def run(root,now=None,fetcher=fetch):
    path=root/"catalog.json";catalog=json.loads(path.read_text())
    now=now or web.utc()
    previous=catalog.get("announcementDiscovery",{})
    last=web.parse_time(previous.get("lastAttemptAt"))
    if last and web.parse_time(now)-last<timedelta(days=7):return
    try:
        links=extract(fetcher())
        if not links:raise ValueError("no eligible links")
        candidates=dict(previous.get("candidates",{}))
        for url in links:
            if url not in candidates and len(candidates)>=MAX_CANDIDATES:continue
            row=candidates.setdefault(url,{"sourceUrl":url,"classification":"official-blog-link-candidate","firstObservedAt":now,"publishedAt":None,"version":None})
            row["lastObservedAt"]=now
        catalog["announcementDiscovery"]={"lastAttemptAt":now,"lastSuccessAt":now,"status":"observed","candidates":candidates}
    except Exception as exc:
        catalog["announcementDiscovery"]={**previous,"lastAttemptAt":now,"status":"unavailable","reason":type(exc).__name__}
    web.atomic_json(path,catalog)
    print("Official blog discovery:",catalog["announcementDiscovery"]["status"])
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--state-dir",required=True,type=Path);a=p.parse_args();run(a.state_dir)
