"""Isolated guest rendering of fixed public routes.

All network requests are intercepted. Only existing public HTTP capture URLs
and same-origin JS/CSS assets are retrieved, via the bounded no-cookie HTTP
fetcher. No native API, auth, browser profile, form action or chat requests.
"""
import argparse
from datetime import timedelta
import json
from pathlib import Path
import time
import web_version_archive as web

MAX_REQUESTS=96
MAX_BYTES=64*1024*1024
RETRY_HOURS=24

def allowed(url, method, resource_type, target):
    if method!="GET":return None
    if resource_type=="document" and url==target:return "html"
    if resource_type in ("script","stylesheet") and web.asset_url(url)==url:return "asset"
    return None

def pending(catalog,now=None):
    if catalog.get("lastCheckStatus")!="http-meta-confirmed":return []
    row=catalog.get("versions",{}).get(catalog.get("currentObservedVersion"),{})
    if row.get("completeness")!="complete":return []
    now=web.parse_time(now or web.utc())
    out=[]
    for key in web.PAGES:
        guest=row.get("guestPages",{}).get(key,{})
        if guest.get("status") in ("observed","shell-only"):continue
        at=web.parse_time(guest.get("attemptedAt"))
        if at is None or now-at>=timedelta(hours=RETRY_HOURS):out.append(key)
    return out

def project(raw,row,key,blocked,at):
    if len(raw)>web.HTML_LIMIT:raise ValueError("size-limit")
    result=web.inspect_html(raw)
    if result["version"]!=row["version"]:raise ValueError("version mismatch")
    if result["structureTruncated"]:raise ValueError("truncated")
    original=row["pages"][key].get("structureSha256")
    digest=web.sha(result["html"])
    return {"status":"shell-only" if digest==original else "observed","observedAt":at,
            "attemptedAt":at,"method":"restricted-guest-browser","structureSha256":digest,
            "counts":result["counts"],"blockedRequests":blocked,
            "coverage":"restricted-public-structure-only"},result["html"]

def run(root):
    from playwright.sync_api import sync_playwright
    path=root/"catalog.json";catalog=json.loads(path.read_text())
    keys=pending(catalog)
    if not keys:return
    row=catalog["versions"][catalog["currentObservedVersion"]]
    cache={};attempts=0;total=0;deadline=time.monotonic()+180
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True)
        try:
            for key in keys:
                target=web.ORIGIN+web.PAGES[key]
                blocked=0
                context=browser.new_context(service_workers="block",accept_downloads=False)
                try:
                    def route_request(route):
                        nonlocal blocked,attempts,total
                        req=route.request
                        kind=allowed(req.url,req.method,req.resource_type,target)
                        if kind is None or time.monotonic()>=deadline:
                            blocked+=1;route.abort();return
                        try:
                            if req.url not in cache:
                                limit=web.HTML_LIMIT if kind=="html" else web.ASSET_LIMIT
                                if attempts>=MAX_REQUESTS or total+limit>MAX_BYTES:raise ValueError("budget")
                                attempts+=1
                                body=web.fetch(req.url,limit,kind)
                                cache[req.url]=body;total+=len(body)
                            body=cache[req.url]
                            typ="text/html; charset=utf-8" if kind=="html" else "text/css" if req.url.endswith(".css") else "application/javascript"
                            route.fulfill(status=200,body=body,content_type=typ)
                        except Exception:
                            blocked+=1;route.abort()
                    context.route("**/*",route_request)
                    context.route_web_socket("**/*",lambda ws: ws.close())
                    page=context.new_page()
                    page.goto(target,wait_until="domcontentloaded",timeout=30000)
                    page.wait_for_timeout(1800)
                    if page.url!=target:raise ValueError("navigation changed")
                    capture,body=project(page.content().encode("utf-8"),row,key,blocked,web.utc())
                    web.save_object(root,body)
                except Exception as exc:
                    capture={"status":"unavailable","attemptedAt":web.utc(),"method":"restricted-guest-browser","reason":type(exc).__name__,"blockedRequests":blocked}
                finally:
                    context.close()
                row.setdefault("guestPages",{})[key]=capture
                web.atomic_json(path,catalog)
                print("Guest structure:",key,capture["status"],"blocked requests:",blocked)
        finally:
            browser.close()

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--state-dir",required=True,type=Path);p.add_argument("--needed",action="store_true");a=p.parse_args()
    if a.needed:
        print("true" if pending(json.loads((a.state_dir/"catalog.json").read_text())) else "false")
    else:run(a.state_dir)
