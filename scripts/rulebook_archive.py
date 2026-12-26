#!/usr/bin/env python3
"""Save public SpicyChat Rulebook listings without accessing private rules.

The public Rulebooks catalog uses a separate Typesense collection and scoped
public key. This crawler only stores fields exposed in that public listing.
No authenticated Rulebook API, private rule bodies, hidden values or account
credentials are read or published. Missing from a *complete* catalog scan means
'no longer public', not 'deleted'.
"""
from __future__ import annotations

from nsfw_classification import projection as nsfw_projection, capture as capture_nsfw, valid as valid_nsfw

import hashlib
import json
import re
import time
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import archive
from storage_r2 import R2ArchiveStore

SCHEMA_VERSION = 1
RULEBOOK_ID = re.compile(r"^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$")
PUBLIC_FIELDS = (
    "name", "description", "title", "tags", "creator_username",
    "avatar_url", "image_url", "avatar", "image", "thumbnail_url",
    "cover", "cover_url", "coverUrl", "cover_image", "cover_image_url",
    "coverImage", "coverImageUrl", "cover_path", "coverPath",
    "is_nsfw", "isNsfw", "createdAt", "updatedAt",
    "num_rules", "numRules", "rule_count", "numAttachedCharacters",
    "numAttachedPersonas", "numAttachedBots", "show_rules",
    "rules_visible", "language",
    "definition_visibility", "profile_visibility_at_capture",
    "profile_captured_at", "num_visible_meters", "profile_meter_preview",
)
MAX_TEXT = 6000
PUBLIC_COVER_SEED_PATH = Path(__file__).resolve().parents[1] / "data" / "rulebook-cover-seeds.json"
PUBLIC_PROFILE_SEED_PATH = Path(__file__).resolve().parents[1] / "data" / "rulebook-profile-seeds.json"
COVER_FILENAME = re.compile(r"^[a-f0-9-]{36}\.(?:webp|png|jpg|jpeg)$", re.I)

def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")

def rulebook_id(doc: Any) -> str | None:
    if not isinstance(doc, dict):
        return None
    for field in ("rulebook_id", "rulebookId", "id"):
        value = doc.get(field)
        if isinstance(value, str) and RULEBOOK_ID.fullmatch(value.strip().lower()):
            return value.strip().lower()
    return None

def public_metadata(doc: dict[str, Any]) -> dict[str, Any]:
    """Whitelist public listing fields. Do not accidentally archive rules."""
    result: dict[str, Any] = {}
    for field in PUBLIC_FIELDS:
        value = doc.get(field)
        if isinstance(value, str):
            result[field] = value[:MAX_TEXT]
        elif type(value) in (int, float, bool):
            result[field] = value
        elif field == "tags" and isinstance(value, list):
            result[field] = [str(x)[:120] for x in value[:80] if isinstance(x, str)]
        elif field == "profile_meter_preview" and isinstance(value, list):
            # Public-facing meter names and level names only. Never copy API
            # meter objects wholesale (they can contain private instructions).
            result[field] = []
            for item in value[:32]:
                if not isinstance(item, dict):
                    continue
                meter = {key: item[key][:120] for key in ("label", "kind")
                         if isinstance(item.get(key), str)}
                if not meter.get("label"):
                    continue
                if isinstance(item.get("levels"), list):
                    meter["levels"] = [x[:100] for x in item["levels"][:32]
                                       if isinstance(x, str)]
                result[field].append(meter)
    return result

IMAGE_FIELDS = (
    "cover_image_url", "coverImageUrl", "cover_url", "coverUrl",
    "cover_image", "coverImage", "cover_path", "coverPath",
    "avatar_url", "image_url", "thumbnail_url", "avatar", "image", "cover",
)

def cover_from_metadata(doc: dict[str, Any]) -> str:
    """Retain only a public image reference, never an unrelated private object."""
    for key in IMAGE_FIELDS:
        value = doc.get(key)
        if isinstance(value, str):
            value = value.strip()
            if value and len(value) <= 2048 and not value.lower().startswith(
                    ("javascript:", "data:", "file:", "blob:")):
                return value
    return ""

def public_cover_field_names(doc: dict[str, Any]) -> list[str]:
    """Report image-like public listing field NAMES only; never log values.

    This helps identify renamed cover fields without dumping search responses
    or fetching private Rulebook contents.
    """
    return sorted(
        key for key in doc
        if isinstance(key, str)
        and len(key) <= 80
        and re.search(r"cover|image|avatar|thumbnail|picture|photo", key, re.I)
        and not re.search(r"secret|token|auth|credential|private|signed", key, re.I)
    )


def public_cover_seeds(path: Path = PUBLIC_COVER_SEED_PATH) -> dict[str, str]:
    """Use only public cover *filenames*, never save or download image bytes.

    Browser Save-As rewrites CDN image src into local paths. This tiny
    filename map comes from a captured public Rulebook Explore listing.
    """
    if not path.is_file():
        return {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or not isinstance(payload.get("covers"), dict):
        raise ValueError("Invalid public Rulebook cover filename map")
    found: dict[str, str] = {}
    for key, filename in payload["covers"].items():
        if (isinstance(key, str) and RULEBOOK_ID.fullmatch(key)
                and isinstance(filename, str) and COVER_FILENAME.fullmatch(filename)):
            found[key] = (
                f"https://cdn.nd-api.com/avatars/{filename}?class=image500x650"
            )
    return found


def load_public_profile_seeds(path: Path = PUBLIC_PROFILE_SEED_PATH) -> dict[str, dict[str, Any]]:
    """Trusted reviewed public profile snapshots, never raw HTML/private rules."""
    if not path.is_file():
        return {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload.get("schemaVersion") != 1 or not isinstance(payload.get("profiles"), dict):
        raise ValueError("Invalid public Rulebook profile snapshots")
    result = {}
    for id, item in payload["profiles"].items():
        if not RULEBOOK_ID.fullmatch(id) or not isinstance(item, dict):
            raise ValueError("Invalid public Rulebook profile seed")
        if item.get("visibility") not in {"shared", "private"}:
            raise ValueError("Missing observed public visibility")
        if item.get("visibility") == "private" and "publicDefinition" in item:
            raise ValueError("Never publish a private Rulebook definition")
        definition = item.get("publicDefinition")
        if definition is not None and (not isinstance(definition, dict)
                                      or definition.get("visibility") != "shared"
                                      or definition.get("format") != "rulebook/v1-draft"
                                      or not isinstance(definition.get("meters"), list)):
            raise ValueError("Unverified Rulebook definition")
        result[id] = item
    return result


def observed_definition_visibility(doc: dict[str, Any], seed: dict[str, Any] | None
                                   ) -> str:
    """The latest explicit listing visibility overrides older profile evidence."""
    for field in ("show_rules", "rules_visible"):
        if field in doc and doc[field] is not None:
            return "shared" if doc[field] is True or doc[field] == 1 else "private"
    return str((seed or {}).get("visibility") or "unknown")


def add_profile_seed(doc: dict[str, Any], id: str,
                     seeds: dict[str, dict[str, Any]]) -> dict[str, Any]:
    seed = seeds.get(id)
    if not seed:
        return doc
    return {
        **doc, "profile_meter_preview": seed.get("meterPreview") or [],
        "num_visible_meters": seed.get("numVisibleMeters", 0),
        "profile_visibility_at_capture": seed["visibility"],
        "profile_captured_at": seed.get("observedAt") or "",
        "definition_visibility": observed_definition_visibility(doc, seed),
    }


def add_seed_cover(doc: dict[str, Any], id: str, seeds: dict[str, str]) -> dict[str, Any]:
    """Only fill absent cover references; public API data always wins."""
    if cover_from_metadata(public_metadata(doc)) or id not in seeds:
        return doc
    return {**doc, "cover_image_url": seeds[id]}


def digest(value: Any) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:24]

def rulebook_key(store: R2ArchiveStore, id: str) -> str:
    return store.key("rulebooks", id.replace("-", "")[:2], id + ".json")

def state_key(store: R2ArchiveStore) -> str:
    return store.key(store.meta_prefix, "rulebooks-state.json")

def index_key(store: R2ArchiveStore) -> str:
    return store.key("indexes", "rulebooks.json")

def configure_public_key(client: archive.Client, config: dict[str, Any]) -> str | None:
    """Only use the application's dedicated PUBLIC Rulebook search scope."""
    settings = config.setdefault("rulebooks", {})
    collection = str(settings.get("typesense_collection") or "rulebooks_public")
    key = ""
    try:
        client._sleep()
        response = client.session.get(
            str(settings.get("application_config_url") or
                "https://prod.nd-api.com/v2/applications/spicychat"),
            headers={
                "Accept": "application/json", "X-App-Id": "spicychat",
                "X-Guest-UserId": client.guest_user_id,
                "X-Country": str((config.get("character_api") or {}).get("country") or "US"),
            },
            timeout=client.timeout,
        )
        if response.ok:
            payload = response.json() if response.content else {}
            ts = payload.get("typesenseConfig") if isinstance(payload, dict) else {}
            if isinstance(ts, dict):
                key = str(ts.get("apiKeyRulebook") or ts.get("apiKeyRulebooks") or "").strip()
                collection = str(
                    ts.get("collectionNameRulebook") or ts.get("collectionNameRulebooks") or collection
                ).strip()
    except Exception as exc:
        print(f"Rulebooks: public configuration unavailable: {exc}", flush=True)
    if not key:
        key = str(settings.get("typesense_key") or "").strip()
    # NEVER fall back to the bot or Lorebook key: their permissions differ.
    if not key or collection != "rulebooks_public":
        print("Rulebooks: dedicated public rulebook search scope unavailable; skipping safely.", flush=True)
        return None
    client.typesense_key = key
    settings["typesense_collection"] = collection
    return collection

def query(*, page: int, per_page: int, collection: str = "rulebooks_public") -> dict[str, Any]:
    return {
        "collection": collection,
        "q": "*",
        "query_by": "name",
        "filter_by": "application_ids:=spicychat",
        "sort_by": "createdAt:desc",
        "page": page,
        "per_page": per_page,
    }

def build_record(previous: dict[str, Any] | None, doc: dict[str, Any], at: str
                 ) -> tuple[dict[str, Any], bool]:
    id = rulebook_id(doc)
    if not id:
        raise ValueError("Rulebook has no valid public ID")
    snapshot = public_metadata(doc)
    previous_cover = cover_from_metadata((previous or {}).get("listing") or {})
    if not cover_from_metadata(snapshot) and previous_cover:
        snapshot["cover_image_url"] = previous_cover
    fp = digest(snapshot)
    record = deepcopy(previous) if isinstance(previous, dict) else {
        "schemaVersion": SCHEMA_VERSION, "id": id,
        "firstSeenAt": at, "versions": [], "statusHistory": [],
    }
    record.setdefault("firstSeenAt", at)
    old_status = (record.get("status") or {}).get("current")
    old_hash = record.get("fingerprint")
    changed = old_hash != fp or old_status != "public"
    if old_hash != fp:
        record.setdefault("versions", []).append({"at": at, "metadata": snapshot})
    if old_status != "public":
        record.setdefault("statusHistory", []).append({"at": at, "status": "public"})
    capture_nsfw(record,{**snapshot,"is_nsfw":snapshot.get("is_nsfw",snapshot.get("isNsfw"))},"rulebook-listing",at)
    record["listing"] = snapshot
    record["fingerprint"] = fp
    record["lastObservedAt"] = at
    record["status"] = {"current": "public"}
    return record, changed

def has_saved_public_rule_content(record: dict[str, Any] | None) -> bool:
    """Only a captured, explicitly shared public definition counts as an archive.

    Listing names, cover URLs, tags and even num_rules=173 are NOT rule data.
    Private or unverified definition objects must not be treated as saved.
    """
    if not isinstance(record, dict):
        return False
    detail = record.get("publicDefinition")
    if not isinstance(detail, dict) or detail.get("visibility") != "shared":
        return False
    meters = detail.get("meters")
    if not isinstance(meters, list):
        return False
    for meter in meters:
        if not isinstance(meter, dict):
            continue
        # SpicyChat rulebook/v1-draft stores instructions in raises/lowers and
        # AI rule "when" clauses, not only older rule/level instruction nodes.
        if any(isinstance(text, str) and text.strip()
               for key in ("raises", "lowers")
               for text in (meter.get(key) if isinstance(meter.get(key), list) else [])):
            return True
        ai = meter.get("ai")
        if isinstance(ai, dict) and isinstance(ai.get("rules"), list) and any(
                isinstance(item, dict) and isinstance(item.get("when"), str)
                and item["when"].strip() for item in ai["rules"]):
            return True
        for group in ("rules", "levels", "conditions"):
            values = meter.get(group)
            if not isinstance(values, list):
                continue
            for value in values:
                if not isinstance(value, dict):
                    continue
                if any(isinstance(value.get(field), str) and value[field].strip()
                       for field in ("instruction", "content", "prompt", "effect",
                                     "description", "condition", "text")):
                    return True
    return False


def listing_summary(doc: dict[str, Any], id: str, at: str,
                    first_seen: str) -> dict[str, Any]:
    """Public directory entry, NOT evidence that the Rulebook was archived."""
    return summary({
        "id": id, "listing": public_metadata(doc),
        "status": {"current": "public"},
        "firstSeenAt": first_seen, "lastObservedAt": at,
    })


def summary(record: dict[str, Any]) -> dict[str, Any]:
    data = record.get("listing") or {}
    id = record["id"]
    return {
        "id": id,
        "name": data.get("name") or data.get("title") or id,
        "description": data.get("description") or "",
        "cover": cover_from_metadata(data),
        "creator": data.get("creator_username") or "",
        "tags": data.get("tags") or [],
        **nsfw_projection(record),
        "numRules": (data.get("num_rules") or data.get("numRules") or
                     data.get("rule_count") or 0),
        "numBots": data.get("numAttachedBots") or data.get("numAttachedCharacters") or 0,
        "numPersonas": data.get("numAttachedPersonas") or 0,
        "definitionVisibility": data.get("definition_visibility") or
                                ("shared" if data.get("show_rules") is True else
                                 "private" if data.get("show_rules") is False else
                                 "shared" if data.get("rules_visible") is True else
                                 "private" if data.get("rules_visible") is False else
                                 data.get("profile_visibility_at_capture") or "unknown"),
        "visibilityEvidenceAt": data.get("profile_captured_at") or None,
        "numVisibleMeters": data.get("num_visible_meters") or
                            len(data.get("profile_meter_preview") or []),
        "meterPreview": data.get("profile_meter_preview") or [],
        "createdAt": data.get("createdAt"),
        "updatedAt": data.get("updatedAt"),
        "status": (record.get("status") or {}).get("current") or "unknown",
        "contentSaved": has_saved_public_rule_content(record),
        "firstSeenAt": record.get("firstSeenAt"),
        "lastSeenAt": record.get("lastObservedAt"),
    }

def apply_disappearance(record: dict[str, Any], at: str) -> bool:
    if (record.get("status") or {}).get("current") != "public":
        return False
    record["status"] = {"current": "not-public"}
    record.setdefault("statusHistory", []).append({"at": at, "status": "not-public"})
    return True

def run() -> int:
    config = archive.load_config()
    options = config.get("rulebooks") or {}
    if options.get("enabled") is False:
        print("Rulebooks: disabled in configuration.", flush=True)
        return 0
    if not R2ArchiveStore.credentials_present():
        print("Rulebooks: R2 credentials unavailable; skipped.", flush=True)
        return 0
    store = R2ArchiveStore(config)
    if not store.is_migrated():
        print("Rulebooks: R2 migration not completed; skipped.", flush=True)
        return 0
    client = archive.Client(config)
    collection = configure_public_key(client, config)
    if collection is None:
        return 0
    seed_covers = public_cover_seeds()
    profile_seeds = load_public_profile_seeds()

    at = now_iso()
    state = store.get_json(state_key(store), {"schemaVersion": SCHEMA_VERSION, "known": {}})
    if not isinstance(state, dict):
        raise RuntimeError("Rulebook state is invalid")
    known = state.setdefault("known", {})
    if not isinstance(known, dict):
        raise RuntimeError("Rulebook index state is invalid")
    # A complete catalog scan is required before confirming disappearance.
    # The old 20 x 48 cap could not cover the 1,500+ public Rulebooks.
    per_page = max(1, min(100, int(options.get("page_size") or 100)))
    max_pages = max(1, min(100, int(options.get("max_pages_per_run") or 100)))
    seen: set[str] = set()
    errors: list[str] = []
    complete = False
    found = None
    new_count = changed_count = 0
    public_cover_refs = 0
    seeded_cover_refs = 0
    public_image_fields: dict[str, int] = {}
    started = time.monotonic()

    for page in range(1, max_pages + 1):
        response = client.multi_search([query(page=page, per_page=per_page, collection=collection)])
        if not response.ok:
            errors.append(response.error or f"HTTP {response.status}")
            break
        result = (response.data.get("results") or [{}])[0]
        if result.get("error"):
            errors.append(str(result["error"])[:300])
            break
        docs, found_here = archive.extract_hits(result)
        if found is None and found_here is not None:
            found = found_here
        if not docs:
            complete = True
            break
        for doc in docs:
            id = rulebook_id(doc)
            if not id or id in seen:
                continue
            seen.add(id)
            original_metadata = public_metadata(doc)
            if cover_from_metadata(original_metadata):
                public_cover_refs += 1
            for field in public_cover_field_names(doc):
                public_image_fields[field] = public_image_fields.get(field, 0) + 1
            doc = add_profile_seed(add_seed_cover(doc, id, seed_covers),
                                   id, profile_seeds)
            metadata = public_metadata(doc)
            if not cover_from_metadata(original_metadata) and cover_from_metadata(metadata):
                seeded_cover_refs += 1
            fingerprint = digest(metadata)
            old = known.get(id) if isinstance(known.get(id), dict) else {}
            seed = profile_seeds.get(id) or {}
            public_export = seed.get("publicDefinition")
            # Explicit shared-profile evidence supplied with an actual
            # export is required. A private listing flag always vetoes it.
            if (not old.get("contentSaved") and isinstance(public_export, dict)
                    and observed_definition_visibility(doc, seed) == "shared"):
                record, _ = build_record(None, doc, at)
                record["publicDefinition"] = deepcopy(public_export)
                if has_saved_public_rule_content(record):
                    store.put_json(rulebook_key(store, id), record, public=True,
                                   category="data")
                    known[id] = {
                        "fingerprint": record["fingerprint"], "status": "public",
                        "contentSaved": True, "catalogOnly": False,
                        "summary": summary(record), "firstSeenAt": record["firstSeenAt"],
                        "lastSeenAt": at,
                    }
                    new_count += 1
                    continue
            if not old.get("contentSaved"):
                # Preserve publicly observed listing metadata, not rule bodies.
                # Listing-only Rulebooks never get individual definition files.
                first_seen = str(old.get("firstSeenAt") or at)
                listing = listing_summary(doc, id, at, first_seen)
                previous_listing = old.get("summary") or {}
                if not listing.get("meterPreview") and previous_listing.get("meterPreview"):
                    listing["meterPreview"] = previous_listing["meterPreview"]
                    listing["numVisibleMeters"] = previous_listing.get("numVisibleMeters")
                if (not listing.get("cover") and isinstance(previous_listing, dict)
                        and previous_listing.get("cover")):
                    listing["cover"] = previous_listing["cover"]
                known[id] = {
                    "fingerprint": fingerprint, "status": "public",
                    "contentSaved": False, "catalogOnly": True,
                    "summary": listing,
                    "firstSeenAt": first_seen, "lastSeenAt": at,
                }
                continue
            if (old.get("fingerprint") == fingerprint and
                    old.get("status") == "public"):
                old["lastSeenAt"] = at
                continue
            existing = store.get_json(rulebook_key(store, id), None)
            if not has_saved_public_rule_content(existing):
                # Fail closed if state claims a save but content is absent.
                first_seen = str(old.get("firstSeenAt") or at)
                known[id] = {
                    "fingerprint": fingerprint, "status": "public",
                    "contentSaved": False, "catalogOnly": True,
                    "summary": listing_summary(doc, id, at, first_seen),
                    "firstSeenAt": first_seen, "lastSeenAt": at,
                }
                continue
            record, changed = build_record(existing, doc, at)
            if changed:
                changed_count += 1
            store.put_json(rulebook_key(store, id), record, public=True,
                           category="data")
            known[id] = {
                "fingerprint": record["fingerprint"], "status": "public",
                "contentSaved": True, "catalogOnly": False,
                "summary": summary(record),
                "firstSeenAt": record["firstSeenAt"], "lastSeenAt": at,
            }
        print(f"Rulebooks: page {page}, {len(docs)} public listings.", flush=True)
        if len(docs) < per_page or (found is not None and page * per_page >= found):
            complete = True
            break
    # Never label entries gone based on incomplete/failed listings.
    if complete and not errors:
        for id, previous in list(known.items()):
            if id in seen or not isinstance(previous, dict):
                continue
            if not previous.get("contentSaved"):
                # Keep the last public listing as historical metadata. This
                # does not recover rule definitions or prove deletion.
                if previous.get("status") == "public":
                    previous["status"] = "not-public"
                    previous["unlistedSince"] = at
                    if isinstance(previous.get("summary"), dict):
                        previous["summary"]["status"] = "not-public"
                continue
            if previous.get("status") != "public":
                continue
            record = store.get_json(rulebook_key(store, id), None)
            if not isinstance(record, dict):
                continue
            if apply_disappearance(record, at):
                store.put_json(rulebook_key(store, id), record, public=True)
                previous["status"] = "not-public"
                previous["summary"] = summary(record)

    rows: list[dict[str, Any]] = []
    for id, item in known.items():
        if not isinstance(item, dict) or not isinstance(item.get("summary"), dict):
            continue
        row = dict(item["summary"])
        row["status"] = item.get("status") or "unknown"
        row["contentSaved"] = bool(item.get("contentSaved"))
        row["firstSeenAt"] = item.get("firstSeenAt") or row.get("firstSeenAt")
        row["lastSeenAt"] = item.get("lastSeenAt") or row.get("lastSeenAt")
        if item.get("unlistedSince"):
            row["unlistedSince"] = item["unlistedSince"]
        rows.append(row)
    rows.sort(key=lambda row: str(row.get("createdAt") or row.get("firstSeenAt") or ""), reverse=True)
    public_saved_covers = sum(
        1 for row in rows if row["status"] == "public" and bool(row.get("cover"))
    )
    print(
        f"Rulebooks: public listing covers {public_cover_refs}/{len(seen)}; "
        f"seeded public cover URLs {seeded_cover_refs}/{len(seen)}; "
        f"saved public covers {public_saved_covers}/{sum(x['status'] == 'public' for x in rows)}; "
        f"public image field names/counts: {', '.join(f'{key}={count}' for key, count in sorted(public_image_fields.items())) or 'none'}",
        flush=True,
    )
    store.put_json(index_key(store), {
        "schemaVersion": SCHEMA_VERSION, "generatedAt": at,
        "collection": collection,
        "totalArchived": sum(1 for x in rows if x["contentSaved"]),
        "catalogNow": sum(1 for x in rows if x["status"] == "public" and not x["contentSaved"]),
        "publicNow": sum(1 for x in rows if x["status"] == "public"),
        "notPublic": sum(1 for x in rows if x["status"] == "not-public" and x["contentSaved"]),
        "notPublicListings": sum(1 for x in rows if x["status"] == "not-public"),
        "totalListingsObserved": len(rows),
        "coverStats": {
            "publicListingWithCover": public_cover_refs,
            "seededPublicCoverUrls": seeded_cover_refs,
            "publicSavedWithCover": public_saved_covers,
            "publicSeen": len(seen),
        },
        "lastScanComplete": complete and not errors, "rulebooks": rows,
    }, public=True)
    state["lastRun"] = {
        "at": at, "found": found, "seen": len(seen),
        "complete": complete and not errors, "new": new_count,
        "changed": changed_count, "errors": errors,
        "durationSeconds": round(time.monotonic() - started, 1),
    }
    store.put_json(state_key(store), state)
    store.flush_usage(force=True)
    print(f"Rulebooks: {len(seen)} public listings, {new_count} new, {changed_count} changed; "
          f"full pass={complete and not errors}; {len(rows)} catalog rows, " 
          f"{sum(1 for x in rows if x['contentSaved'])} with saved public rules.", flush=True)
    if errors:
        print("Rulebooks: incomplete scan: " + "; ".join(errors), flush=True)
        return 1
    return 0

if __name__ == "__main__":
    raise SystemExit(run())
