#!/usr/bin/env python3
"""Unauthenticated web version evidence. No browser profile, cookies, R2 or native API."""
import argparse
from collections import Counter
from datetime import datetime, timezone, timedelta
import hashlib
from html import escape
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from urllib.parse import urljoin, urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError, URLError
import time

ORIGIN = "https://spicychat.ai"
PAGES = {"home": "/", "recommendations": "/recommended-bots"}
VERSION = re.compile(r"^[0-9]{1,5}\.[0-9]{1,5}\.[0-9]{1,5}(?:-[a-zA-Z0-9.-]{1,30})?$")
ASSET = re.compile(r"^/assets/[A-Za-z0-9_.-]{1,180}\.(?:js|css)$")
HTML_LIMIT = 2 * 1024 * 1024
ASSET_LIMIT = 4 * 1024 * 1024
TOTAL_ASSET_BYTES = 32 * 1024 * 1024
MAX_ASSET_GETS = 64
MAX_ASSET_REFS = 256
MAX_NODES = 20000
TAGS = set("html head body main header footer nav section article aside div span p h1 h2 h3 h4 h5 h6 ul ol li dl dt dd table thead tbody tr th td form label input textarea select option button a img picture figure figcaption dialog details summary fieldset legend progress meter svg".split())
VOID = {"input","img"}
ROLES = set("button link dialog alert alertdialog tab tablist tabpanel menu menubar menuitem list listbox option combobox checkbox radio switch slider textbox searchbox navigation main banner contentinfo region status progressbar presentation none".split())
INPUT_TYPES = set("text search email password number checkbox radio range hidden file submit button reset date time url tel color".split())
SKIP = {"script","style","template","noscript","iframe","object","embed","svg"}
BOOLEAN = {"disabled","required","multiple","readonly","hidden","checked","selected","open"}
ARIA = {"aria-expanded","aria-selected","aria-checked","aria-hidden","aria-disabled","aria-pressed"}
def utc():
    return datetime.now(timezone.utc).isoformat().replace("+00:00","Z")
def parse_time(s):
    try:
        d=datetime.fromisoformat(s.replace("Z","+00:00"))
        return d if d.tzinfo else None
    except (ValueError,TypeError,AttributeError):
        return None
def sha(data):
    return hashlib.sha256(data).hexdigest()
def asset_url(value):
    if not isinstance(value,str):return None
    u=urlsplit(urljoin(ORIGIN+"/",value))
    if u.scheme=="https" and u.netloc=="spicychat.ai" and not u.query and not u.fragment and ASSET.fullmatch(u.path):
        return ORIGIN+u.path
    return None

class Structure(HTMLParser):
    """Retain fixed structural tokens only. No text, IDs, classes, values or URLs."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.versions=[];self.assets=set();self.counts=Counter();self.parts=[]
        self.stack=[];self.skip=[];self.nodes=0;self.truncated=False;self.asset_truncated=False
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if self.skip:
            if tag in SKIP:self.skip.append(tag)
            return
        if tag=="meta" and str(a.get("name") or "").lower()=="app-version":
            self.versions.append(a.get("content"))
        if tag in ("script","link"):
            url=asset_url(a.get("src") if tag=="script" else a.get("href"))
            if url:
                if len(self.assets)<MAX_ASSET_REFS:self.assets.add(url)
                elif url not in self.assets:self.asset_truncated=True
        if tag in SKIP:
            self.skip.append(tag)
            return
        if tag not in TAGS:return
        if self.nodes>=MAX_NODES:
            self.truncated=True;return
        self.nodes+=1;self.counts[tag]+=1
        kept={}
        if a.get("role") in ROLES:kept["role"]=a["role"];self.counts["role:"+a["role"]]+=1
        if tag=="input" and a.get("type") in INPUT_TYPES:kept["type"]=a["type"];self.counts["input:"+a["type"]]+=1
        for k in sorted(BOOLEAN & a.keys()):kept[k]=""
        for k in sorted(ARIA & a.keys()):
            if a[k] in ("true","false","mixed"):kept[k]=a[k]
        self.parts.append("<"+tag+"".join(" "+k+'="'+escape(v,quote=True)+'"' for k,v in sorted(kept.items()))+">")
        if tag not in VOID:self.stack.append(tag)
    def handle_startendtag(self,tag,attrs):
        self.handle_starttag(tag,attrs)
        if tag not in VOID:self.handle_endtag(tag)
    def handle_endtag(self,tag):
        if self.skip:
            if tag==self.skip[-1]:self.skip.pop()
            return
        if tag in self.stack:
            while self.stack:
                t=self.stack.pop();self.parts.append("</"+t+">")
                if t==tag:break
    def finish(self):
        self.close()
        while self.stack:self.parts.append("</"+self.stack.pop()+">")
        versions=set(self.versions)
        version=next(iter(versions)) if len(versions)==1 else None
        if not isinstance(version,str) or not VERSION.fullmatch(version):version=None
        return {"version":version,"assets":sorted(self.assets),"counts":dict(sorted(self.counts.items())),
                "html":("<!doctype html>\n<!-- inert structural snapshot; all text and dynamic attributes omitted -->\n"+"\n".join(self.parts)+"\n").encode(),
                "structureTruncated":self.truncated,"assetRefsTruncated":self.asset_truncated}

def inspect_html(raw):
    p=Structure();p.feed(raw.decode("utf-8","replace"));return p.finish()

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None

def fetch(url,limit,kind):
    # Only fixed public routes or constrained public asset paths. Never follow redirects.
    if url not in [ORIGIN+p for p in PAGES.values()] and not asset_url(url)==url:
        raise ValueError("unexpected-url")
    opener=build_opener(NoRedirect())
    req=Request(url,headers={"User-Agent":"SpicyChat-Archive-VersionWatch/1.0","Accept":"text/html" if kind=="html" else "*/*","Accept-Encoding":"identity","Cache-Control":"no-cache"})
    with opener.open(req,timeout=15) as response:
        if response.status!=200:raise ValueError("unexpected-status")
        typ=response.headers.get_content_type()
        if kind=="html" and typ!="text/html":raise ValueError("not-html")
        if kind=="asset":
            if url.endswith(".css") and typ!="text/css":raise ValueError("not-css")
            if url.endswith(".js") and typ not in ("application/javascript","text/javascript","application/x-javascript","application/ecmascript","text/ecmascript"):raise ValueError("not-javascript")
        raw=response.read(limit+1)
        if len(raw)>limit:raise ValueError("size-limit")
        return raw

def error_code(exc):
    if isinstance(exc,HTTPError):return "http-"+str(exc.code)
    if isinstance(exc,URLError):return "network-error"
    if isinstance(exc,ValueError):return str(exc) if str(exc) in {"unexpected-url","unexpected-status","not-html","not-css","not-javascript","size-limit"} else "invalid-response"
    return "capture-error"

def atomic_json(path,obj):
    tmp=path.with_suffix(".tmp");tmp.write_text(json.dumps(obj,indent=2,sort_keys=True,ensure_ascii=True)+"\n",encoding="utf-8");tmp.replace(path)

def save_object(root,body):
    digest=sha(body);path=root/"objects"/(digest+".html.txt")
    path.parent.mkdir(exist_ok=True)
    if path.exists():
        if sha(path.read_bytes())!=digest:raise RuntimeError("content-addressed object mismatch")
    else:path.write_bytes(body)
    return digest

def compare(old,new):
    pages={}
    for key in sorted(set(old.get("pages",{})) & set(new.get("pages",{}))):
        a=old["pages"][key];b=new["pages"][key]
        if a.get("status")!="captured" or b.get("status")!="captured":continue
        if a.get("structureTruncated") or b.get("structureTruncated"):continue
        ac=a.get("counts",{});bc=b.get("counts",{})
        delta={k:bc.get(k,0)-ac.get(k,0) for k in sorted(set(ac)|set(bc)) if ac.get(k,0)!=bc.get(k,0)}
        pages[key]={"structureChanged":a.get("structureSha256")!=b.get("structureSha256"),"countChanges":delta}
    a=set(old.get("assets",{}));b=set(new.get("assets",{}))
    changed=sorted(k for k in a&b if old["assets"][k].get("sha256") and new["assets"][k].get("sha256") and old["assets"][k]["sha256"]!=new["assets"][k]["sha256"])
    return {"previousVersion":old["version"],"classification":"observed-structural-difference","pages":pages,
            "assetRefsAdded":sorted(b-a),"assetRefsRemoved":sorted(a-b),
            "assetHashesChanged":changed,"assetInventoryPartial":old.get("completeness")!="complete" or new.get("completeness")!="complete"}

def run(root,fetcher=fetch,now=None):
    now=now or utc();path=root/"catalog.json";catalog=json.loads(path.read_text())
    if catalog.get("schemaVersion")!=1 or not isinstance(catalog.get("versions"),dict):raise RuntimeError("invalid catalog")
    catalog["lastCheckAt"]=now
    try:
        raw=fetcher(ORIGIN+"/",HTML_LIMIT,"html");home=inspect_html(raw)
    except (HTTPError,URLError,ValueError,OSError,TimeoutError) as exc:
        catalog["lastCheckStatus"]=error_code(exc);atomic_json(path,catalog);print("Version detection unavailable:",catalog["lastCheckStatus"]);return False
    version=home["version"]
    if not version:
        catalog["lastCheckStatus"]="app-version-missing-or-conflicting";atomic_json(path,catalog)
        print("No valid native app-version meta in unauthenticated HTTP HTML");return False
    catalog["lastCheckStatus"]="http-meta-confirmed";catalog["currentObservedVersion"]=version
    versions=catalog["versions"]
    row=versions.setdefault(version,{"version":version,"firstObservedAt":None,"lastObservedAt":None,"pages":{},"assets":{},"completeness":"incomplete","releaseNotes":[],"apiEvidence":[]})
    if not row.get("firstObservedAt"):row["firstObservedAt"]=now
    row["lastObservedAt"]=now
    if row.get("completeness")=="complete":
        atomic_json(path,catalog);print("Known complete version:",version,"(detection only)");return True
    last=parse_time(row.get("lastCaptureAttemptAt"))
    current=parse_time(now)
    # A bounded batch may leave untouched asset refs; finish them on the next check.
    # Retry failed page/asset requests only after the six-hour failure backoff.
    pending=any(x.get("status")=="pending" for x in row["assets"].values())
    backoff=bool(last and current and current-last<timedelta(hours=6))
    if backoff and not pending:
        atomic_json(path,catalog);print("Known incomplete version:",version,"(capture retry backoff)");return True
    if not backoff:row["lastCaptureAttemptAt"]=now
    for key,route in PAGES.items():
        prev=row["pages"].get(key,{})
        if backoff and prev:continue
        if prev.get("status")=="captured" and not prev.get("structureTruncated") and not prev.get("assetRefsTruncated"):continue
        try:
            body=raw if key=="home" else fetcher(ORIGIN+route,HTML_LIMIT,"html")
            evidence=home if key=="home" else inspect_html(body)
            if evidence["version"]!=version:
                row["pages"][key]={"status":"version-mismatch-or-missing","attemptedAt":now};continue
            digest=save_object(root,evidence["html"])
            row["pages"][key]={"status":"captured","method":"unauthenticated-http","route":route,"observedAt":now,
                "rawSha256":sha(body),"rawBytes":len(body),"structureSha256":digest,"counts":evidence["counts"],
                "assetRefs":evidence["assets"],"structureTruncated":evidence["structureTruncated"],"assetRefsTruncated":evidence["assetRefsTruncated"]}
            for url in evidence["assets"]:row["assets"].setdefault(url,{"status":"pending"})
        except (HTTPError,URLError,ValueError,OSError,TimeoutError) as exc:
            row["pages"][key]={"status":error_code(exc),"attemptedAt":now}
    # Asset references can overlap across pages. Store only hashes and sizes, never bodies.
    total=0;attempts=0;deadline=time.monotonic()+240
    for url,entry in sorted(row["assets"].items(),key=lambda item:(item[1].get("status")!="pending",item[0])):
        if entry.get("status")=="hashed" or (backoff and entry.get("status")!="pending"):continue
        if attempts>=MAX_ASSET_GETS or total+ASSET_LIMIT>TOTAL_ASSET_BYTES or time.monotonic()>=deadline:break
        attempts+=1
        try:
            body=fetcher(url,ASSET_LIMIT,"asset");total+=len(body)
            row["assets"][url]={"status":"hashed","sha256":sha(body),"bytes":len(body),"observedAt":now}
        except (HTTPError,URLError,ValueError,OSError,TimeoutError) as exc:
            row["assets"][url]={"status":error_code(exc),"attemptedAt":now}
        time.sleep(0.05)
    row["completeness"]="complete" if all(row["pages"].get(k,{}).get("status")=="captured" and not row["pages"][k].get("structureTruncated") and not row["pages"][k].get("assetRefsTruncated") for k in PAGES) and all(x.get("status")=="hashed" for x in row["assets"].values()) else "incomplete"
    prior=[v for v in versions.values() if v["version"]!=version and v.get("firstObservedAt") and v["firstObservedAt"]<=row["firstObservedAt"]]
    if prior:row["comparison"]=compare(max(prior,key=lambda v:v["firstObservedAt"]),row)
    atomic_json(path,catalog)
    print("Observed version:",version,"public HTTP capture:",row["completeness"],"pages:",sum(p["status"]=="captured" for p in row["pages"].values()),"/",len(PAGES),"assets hashed:",sum(a["status"]=="hashed" for a in row["assets"].values()),"/",len(row["assets"]))
    return True

if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("--state-dir",required=True,type=Path);args=ap.parse_args()
    raise SystemExit(0 if run(args.state_dir) else 2)
