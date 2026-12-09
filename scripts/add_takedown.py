#!/usr/bin/env python3
"""Locally add a UUID and optional generic reason to the public hash registry."""
import argparse
import hashlib
import json
from archive_takedowns import ROOT,UUID
p=argparse.ArgumentParser(description=__doc__);p.add_argument("id");p.add_argument("--reason",default="safety takedown");a=p.parse_args()
id=a.id.strip().lower()
if not UUID.fullmatch(id):p.error("canonical bot UUID required")
if len(a.reason)>120 or any(c in a.reason for c in "\r\n"):p.error("brief non-sensitive reason only")
path=ROOT/".github/archive-takedowns.json";doc=json.loads(path.read_text());h=hashlib.sha256(id.encode()).hexdigest()
if not any(e["sha256"]==h for e in doc["entries"]):doc["entries"].append({"sha256":h,"prefix":id[:2],"reason":a.reason})
path.write_text(json.dumps(doc,indent=2)+"\n")
print("Registry updated. Commit and push the registry; never commit reported material.")
