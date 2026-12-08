#!/usr/bin/env python3
"""Validate finalized companion evidence or explicitly prepare a reviewed local catalog update.

No network, upload, R2 writes, automatic publication or inference of deployment timing.
"""
import argparse
import json
from pathlib import Path

import web_api_version_companion_draft as draft
from web_version_archive import atomic_json

CONTRACT = "spicychat-api-version-research-companion-v1"
STATUS = "finalized"
HISTORY_KEY = "apiVersionResearchCompanions"
MAX_BYTES = draft.MAX_BYTES
MAX_REPORTS = 1000

def validate(doc):
    draft.need(isinstance(doc, dict), "root")
    draft.need(doc.get("contract") == CONTRACT and doc.get("contractStatus") == STATUS
               and type(doc.get("schemaVersion")) is int and doc["schemaVersion"] == 1,
               "final wire identifiers")
    # Keep precisely the already reviewed research validation, without accepting
    # drafts at the final entry point or mutating the submitted document.
    draft.validate(dict(doc, contract=draft.CONTRACT, contractStatus="proposal-only"))
    raw = json.dumps(doc, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
    draft.need(len(raw) <= MAX_BYTES, "byte limit")
    return doc

def load(path):
    with Path(path).open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    draft.need(len(raw) <= MAX_BYTES, "byte limit")
    def bad_constant(_):
        raise ValueError("Invalid companion: nonfinite JSON constant")
    return validate(json.loads(raw.decode("utf-8"), object_pairs_hook=draft.no_duplicate_keys,
                               parse_constant=bad_constant))

def add_reviewed_companion(catalog, doc, *, approve_public_metadata=False):
    """Preserve independent sample reports, v1 observations and frontend evidence."""
    if approve_public_metadata is not True:
        raise ValueError("Explicit reviewed public metadata approval required")
    validate(doc)
    if not isinstance(catalog, dict) or type(catalog.get("schemaVersion")) is not int or catalog["schemaVersion"] != 1 or not isinstance(catalog.get("versions"), dict):
        raise ValueError("Invalid public catalog")
    rows = catalog.get(HISTORY_KEY, [])
    if not isinstance(rows, list) or len(rows) > MAX_REPORTS:
        raise ValueError("Invalid companion history")
    # Revalidate previously stored entries; do not silently preserve malformed
    # companion data in a new reviewed publication.
    for row in rows:
        validate(row)
    if doc in rows:
        return catalog
    if len(rows) >= MAX_REPORTS:
        raise ValueError("Companion history limit; review before expanding")
    # Samples can overlap. Never sum distributions, average quantiles, replace
    # v1 reports, infer frontend versions or repair unknown provenance.
    catalog[HISTORY_KEY] = [*rows, json.loads(json.dumps(doc, allow_nan=False))]
    return catalog

def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    v = sub.add_parser("validate")
    v.add_argument("manifest", type=Path)
    m = sub.add_parser("reviewed-import")
    m.add_argument("manifest", type=Path)
    m.add_argument("catalog", type=Path)
    m.add_argument("--approve-public-metadata", action="store_true", required=True)
    a = p.parse_args()
    doc = load(a.manifest)
    if a.cmd == "reviewed-import":
        catalog = json.loads(a.catalog.read_text(encoding="utf-8"), object_pairs_hook=draft.no_duplicate_keys)
        existing = len(catalog.get(HISTORY_KEY, [])) if isinstance(catalog, dict) and isinstance(catalog.get(HISTORY_KEY, []), list) else -1
        add_reviewed_companion(catalog, doc, approve_public_metadata=a.approve_public_metadata)
        if len(catalog[HISTORY_KEY]) != existing:
            atomic_json(a.catalog, catalog)
        print("Reviewed local catalog prepared. No upload or publication performed.")
    else:
        print("Valid finalized aggregate. Contract finalization is not publication approval.")

if __name__ == "__main__":
    main()
