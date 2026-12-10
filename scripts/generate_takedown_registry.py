import json
from pathlib import Path
root=Path(__file__).resolve().parents[1]
hashes=[e["sha256"] for e in json.loads((root/".github/archive-takedowns.json").read_text())["entries"]]
import re
for p in (root/"assets/takedowns.js",root/"worker/src/index.js"):
    s=p.read_text();s,n=re.subn(r"const TAKEDOWN_HASHES = new Set\(\[[^\n]*\]\);","const TAKEDOWN_HASHES = new Set("+json.dumps(hashes)+");",s,count=1)
    if n!=1:raise RuntimeError("missing takedown registry integration")
    p.write_text(s)
