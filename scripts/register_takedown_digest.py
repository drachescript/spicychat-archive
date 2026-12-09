"""Register a hash-only takedown without accepting raw IDs or sensitive notes."""
import json
import os
from pathlib import Path
import re

CATEGORIES={"safety takedown","privacy request","rights request","other removal"}
def register(doc,digest,prefix,reason="safety takedown"):
    if not isinstance(digest,str) or not re.fullmatch(r"[0-9a-f]{64}",digest):
        raise ValueError("invalid digest")
    if not isinstance(prefix,str) or not re.fullmatch(r"[0-9a-f]{2}",prefix):
        raise ValueError("invalid prefix")
    if reason not in CATEGORIES: raise ValueError("invalid reason category")
    if not isinstance(doc,dict) or doc.get("schemaVersion")!=1 or not isinstance(doc.get("entries"),list):
        raise ValueError("invalid registry")
    for row in doc["entries"]:
        if row["sha256"]==digest:
            if row["prefix"]!=prefix: raise ValueError("existing digest prefix mismatch")
            return False
    doc["entries"].append({"sha256":digest,"prefix":prefix,"reason":reason})
    return True

def main():
    path=Path(__file__).resolve().parents[1]/".github/archive-takedowns.json"
    doc=json.loads(path.read_text(encoding="utf-8"))
    if register(doc,os.environ.get("DIGEST"),os.environ.get("PREFIX"),os.environ.get("REASON") or "safety takedown"):
        temp=path.with_suffix(".tmp")
        temp.write_text(json.dumps(doc,indent=2)+"\n",encoding="utf-8")
        temp.replace(path)
    print("Registry entry validated; no raw identifier recorded.")
if __name__=="__main__":main()
