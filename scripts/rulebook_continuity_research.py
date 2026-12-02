"""Public Rulebook continuity research: discovery leads and bounded structural evidence.

Never imports, publishes, plays, retrieves private definitions, or sends chat messages.
Only reads the existing public Archive index and explicitly shared saved records.
"""
from collections import Counter
from datetime import datetime, timezone
import argparse
import hashlib
import json
from pathlib import Path
import re
from uuid import UUID

MAX_DEFINITIONS = 100
MAX_CANDIDATES = 60
MAX_PROFILE_REVIEWS = 12
PRIORITY_IDS = ["4719254d-079e-5912-b9ca-0265fb398f76","52b55972-47ff-5215-92fc-12beb0ab27f1","0bbbe559-ce37-5de0-9412-7432a1c7dab2","a2855afd-f890-5d5a-bb55-b5fbcf73306c","1b626c0c-5c19-50d1-99f8-778eed592723"]
TOPICS = {
    "persistent-state": (5, r"\b(continuity|persistent|scene state|story state|current location|character presence|story memory|story journal|story tracking|scene tracking)\b"),
    "npc-and-agency": (5, r"\b(npc|npcs|player agency|user agency|independent characters|character autonomy|narrator|game master)\b"),
    "text-meter": (4, r"\b(text meters?|location tracker|character tracker|scene tracker)\b"),
    "knowledge-and-identity": (4, r"\b(metagaming|hidden identit(?:y|ies)|secret identity|character knowledge|knowledge boundaries|hidden knowledge)\b"),
    "dialogue-progression": (4, r"\b(circular dialogue|repetitive dialogue|repetition|anti.loop|story progression|scene progression)\b"),
    "instruction-architecture": (3, r"\b(always.active|always.on|combined rules?|journal|conditional instructions?|influence rules?)\b"),
    "relationship-progression": (1, r"\b(affection|relationship|romance|trust|progression system)\b"),
}
KNOWN_TYPES = {"bar","pips","number","dice","clock","select","collection","journal","text"}
RESEARCH_TYPES = ("schemaValidation","nativeImport","nativePlaytest")
BASE = Path(__file__).resolve().parents[1]

def valid_id(value):
    try:
        return isinstance(value,str) and str(UUID(value)) == value
    except (ValueError,TypeError,AttributeError):
        return False

def canonical_digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(",",":")).encode()).hexdigest()

def rows(value):
    return [x for x in value if isinstance(x,dict)] if isinstance(value,list) else []

def visibility(row):
    value=row.get("definitionVisibility")
    return value if value in ("shared","private") else "unknown"

def matches(text):
    return [name for name,(_,pattern) in TOPICS.items() if re.search(pattern,text,re.I)]

def candidate(row):
    if row.get("status")!="public" or not valid_id(row.get("id")) or visibility(row)=="private":
        return None
    text=" ".join(str(row.get(k) or "")[:8000] for k in ("name","description","tags"))
    topics=matches(text)
    for meter in rows(row.get("meterPreview")):
        if meter.get("kind")=="text" and "text-meter" not in topics:
            topics.append("text-meter")
    score=sum(TOPICS[t][0] for t in topics)
    if score<3 and row["id"] not in PRIORITY_IDS:
        return None
    return {"id":row["id"],"name":str(row.get("name") or "")[:200],
            "sourceUrl":"https://spicychat.ai/rulebook/"+row["id"],
            "definitionVisibility":visibility(row),"contentSaved":row.get("contentSaved") is True,
            "topics":sorted(topics),"relevanceScore":score,
            "evidence":"public-listing-lexical-lead"}

def profile_review_plan(leads, observations):
    """Public metadata only; no receipt grants access to a private definition."""
    portable = re.compile(r"\b(universal|general.purpose|core roleplay|continuity|world kernel|story framework|roleplay engine)\b",re.I)
    priority_order={id:i for i,id in enumerate(PRIORITY_IDS)}
    priority=sorted(leads,key=lambda c:(
        priority_order.get(c["id"],len(PRIORITY_IDS)),
        not bool(portable.search(c["name"])),
        -c["relevanceScore"],c["id"]))
    out=[]
    for c in priority:
        if c["contentSaved"] or c["definitionVisibility"]=="private":
            continue
        receipt=observations.get(c["id"])
        state="needs-native-profile-review"
        if isinstance(receipt,dict) and receipt.get("sourceUrl")==c["sourceUrl"] and isinstance(receipt.get("observedAt"),str) and receipt["observedAt"]:
            value=receipt.get("outcome")
            if value in ("shared-export-available","shared-preview-only","private-definition","profile-unavailable"):
                state=value
        # A newer explicit private catalog state always excludes the candidate.
        # Observations are review leads only, never permission to fetch content.
        out.append({"id":c["id"],"name":c["name"],"sourceUrl":c["sourceUrl"],
                    "portableTitleHint":bool(portable.search(c["name"])),
                    "reviewStatus":state,"catalogVisibility":c["definitionVisibility"],
                    "nextAction":"supply-authorized-export" if state=="shared-export-available" else
                                 "record-public-profile-evidence" if state=="needs-native-profile-review" else "no-automatic-acquisition"})
    return out[:MAX_PROFILE_REVIEWS]


def structural_summary(definition):
    # This is descriptive inspection, not native schema validation.
    meters=rows(definition.get("meters"))
    types=Counter(m.get("type") if m.get("type") in KNOWN_TYPES else "other" for m in meters)
    counts=Counter()
    lengths=[]
    influence=[]
    hints=[]
    def add_text(text, target):
        if isinstance(text,str) and text.strip():
            target.append(text.strip())
    for meter in meters:
        kind=meter.get("type")
        counts["tellModelEnabled"]+=int(meter.get("tellModel") is True)
        if kind=="text":
            counts["textTellModelEnabled"]+=int(meter.get("tellModel") is True)
            counts["textMetersWithDetectionHint"]+=int(isinstance(meter.get("detectHint"),str) and bool(meter["detectHint"].strip()))
            counts["textMetersExplicitlyPlayerEditable"]+=int(meter.get("userEditable") is True)
            counts["textMetersWithExplicitAiFlag"]+=int(isinstance(meter.get("ai"),dict) and type(meter["ai"].get("on")) is bool)
        for key in ("raises","lowers"):
            for value in meter.get(key,[]) if isinstance(meter.get(key),list) else []:
                add_text(value,hints)
        add_text(meter.get("detectHint"),hints)
        ai=meter.get("ai")
        if isinstance(ai,dict):
            for rule in rows(ai.get("rules")):
                counts["aiRuleNodes"]+=1
                add_text(rule.get("when"),hints)
        for group in ("rules","levels","bands","todBands","dayBands","items","conditions"):
            for rule in rows(meter.get(group)):
                counts["meterRuleOrLevelNodes"]+=1
                if kind=="journal" and group=="rules":
                    counts["journalRuleNodes"]+=1
                for field in ("instruction","prompt","effect"):
                    add_text(rule.get(field),influence)
        for trigger in rows(meter.get("triggers")):
            counts["meterTriggerNodes"]+=1
    combined=rows(definition.get("combinedRules"))
    for rule in combined:
        counts["combinedRuleNodes"]+=1
        conditions=rows(rule.get("conditions"))
        counts["combinedConditionNodes"]+=len(conditions)
        for field in ("instruction","prompt","effect"):
            add_text(rule.get(field),influence)
    counts["topLevelTriggerNodes"]=len(rows(definition.get("triggers")))
    counts["influenceTextFields"]=len(influence)
    counts["repeatedExactInfluenceTexts"]=len(influence)-len(set(influence))
    counts["movementOrHintTextFields"]=len(hints)
    lengths=[len(t) for t in influence]
    unique_chars=sum(len(t) for t in set(influence))
    return {"meters":len(meters),"meterTypes":dict(sorted(types.items())),
            "counts":dict(sorted(counts.items())),
            "definitionCanonicalJsonBytes":len(json.dumps(definition,sort_keys=True,ensure_ascii=False,separators=(",",":")).encode()),
            "influenceTextCharacters":{"total":sum(lengths),"max":max(lengths,default=0),"unique":unique_chars,"exactDuplicateCharacters":sum(lengths)-unique_chars},
            "movementOrHintCharacters":sum(len(t) for t in hints),
            "nativeActivePromptTokens":None,
            "nativeActivePromptMeasurementStatus":"not-observed",
            "topicsFromDefinitionText":sorted(matches(" ".join(influence+hints))),
            "alwaysActiveInstructionCoverage":"not-evaluated"}

def reliability(definition, receipt):
    # No self-asserted fields in exported definitions count as evidence.
    # Receipts must be separately reviewed, pinned to the exact captured bytes
    # (canonical JSON), and document the method, result and source.
    result={key:{"status":"unknown"} for key in RESEARCH_TYPES}
    if not isinstance(receipt,dict) or receipt.get("definitionSha256")!=canonical_digest(definition):
        return result
    for key in RESEARCH_TYPES:
        item=receipt.get(key)
        if (isinstance(item,dict) and item.get("status") in ("passed","failed")
                and all(isinstance(item.get(k),str) and item[k].strip() for k in ("method","source","observedAt","scope"))):
            # Output status only; never publish chat transcripts or receipt text.
            result[key]={"status":item["status"],"basis":"curated-version-matched-receipt"}
    return result

def report(store, index, receipts, *, max_definitions=MAX_DEFINITIONS, profile_observations=None):
    from rulebook_archive import rulebook_key, has_saved_public_rule_content
    if not isinstance(index,dict) or index.get("lastScanComplete") is not True or not isinstance(index.get("rulebooks"),list):
        raise ValueError("Complete public Rulebook catalog required")
    catalog=rows(index["rulebooks"])
    if len(catalog)!=len(index["rulebooks"]) or any(not valid_id(r.get("id")) for r in catalog) or len({r["id"] for r in catalog})!=len(catalog):
        raise ValueError("Malformed or duplicate catalog rows")
    public=[r for r in catalog if r.get("status")=="public"]
    if index.get("publicNow")!=len(public) or index.get("totalListingsObserved")!=len(catalog):
        raise ValueError("Catalog counts do not reconcile")
    leads=[c for r in public if (c:=candidate(r)) is not None]
    priority_order={id:i for i,id in enumerate(PRIORITY_IDS)}
    leads.sort(key=lambda c:(priority_order.get(c["id"],len(PRIORITY_IDS)),-c["relevanceScore"],c["definitionVisibility"]!="shared",c["id"]))
    eligible=[r for r in public if visibility(r)=="shared" and r.get("contentSaved") is True]
    eligible.sort(key=lambda r:r["id"])
    samples=[]
    failures=0
    for row in eligible[:max_definitions]:
        record=store.get_json(rulebook_key(store,row["id"]),None)
        listing=record.get("listing") or {} if isinstance(record,dict) else {}
        if (not isinstance(record,dict) or record.get("id")!=row["id"]
                or (record.get("status") or {}).get("current")!="public"
                or listing.get("definition_visibility")=="private"
                or listing.get("show_rules") is False or listing.get("rules_visible") is False
                or not has_saved_public_rule_content(record)):
            failures+=1
            continue
        detail=record["publicDefinition"]
        samples.append({"id":row["id"],"definitionSha256":canonical_digest(detail),
                        "captureCompleteness":"not-independently-verified",
                        "structure":structural_summary(detail),
                        "reliability":reliability(detail,receipts.get(row["id"]))})
    return {"schemaVersion":1,"generatedAt":datetime.now(timezone.utc).isoformat(),
            "catalogGeneratedAt":index.get("generatedAt"),
            "scope":"current-public-catalog-and-explicitly-shared-saved-definitions",
            "coverage":{"catalogRows":len(catalog),"currentPublic":len(public),
                        "publicVisibility":dict(Counter(visibility(r) for r in public)),
                        "publicSavedContentFlags":sum(r.get("contentSaved") is True for r in public),
                        "eligibleSharedSavedRecords":len(eligible),"definitionsInspected":len(samples),
                        "unreadableOrIneligibleSelectedRecords":failures,
                        "definitionCap":max_definitions,"candidateLeads":len(leads),
                        "returnedCandidateLeads":min(MAX_CANDIDATES,len(leads))},
            "candidates":leads[:MAX_CANDIDATES],"definitionObservations":samples,
            "profileReviewQueue":profile_review_plan(leads,profile_observations or {}),
            "researchPlan":{"contract":"archive.rulebook-continuity-research-plan.v1","path":"data/rulebook-continuity-research-plan.json","baseline":"v2.3 unchanged"},
            "priorityCandidateStatus":[{"id":id,"catalogStatus":next((r.get("status","unknown") for r in catalog if r["id"]==id),"not-in-catalog"),
                "catalogVisibility":next((visibility(r) for r in catalog if r["id"]==id),"unknown"),
                "savedContentFlag":any(r["id"]==id and r.get("contentSaved") is True for r in catalog),
                "definitionInspected":any(v["id"]==id for v in samples)} for id in PRIORITY_IDS],
            "limitations":["Listing matches are research leads, not a quality ranking or proof of shared content.",
                           "Unknown visibility is never permission to retrieve a definition.",
                           "Only current-public explicitly shared saved content is inspected; historical/private definitions are excluded.",
                           "Saved content is not independent proof of complete capture or schema validity.",
                           "Schema validation, native import and native playtest are independent, version-specific evidence.",
                           "No native activity, message sending, or evaluation of always-active coverage was performed.",
                           "Structural counts and characters are not active prompt tokens or runtime reliability.",
                           "Small and selected samples do not establish population-wide patterns. No raw instruction text is published."]}

def main():
    from archive import load_config
    from storage_r2 import R2ArchiveStore
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--quota",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    args=p.parse_args()
    config=load_config()
    guard=config["storage"]["quota_guard"]
    quota=json.loads(args.quota.read_text())
    u=quota.get("usage") or {}
    if (quota.get("selectedMode")!="r2" or quota.get("r2ReadAllowed") is not True
            or type(u.get("classB")) is not int or u["classB"]<0
            or u["classB"]+50_000+MAX_DEFINITIONS>=int(guard["class_b_pause"])):
        raise RuntimeError("Fresh quota guard does not permit research")
    store=R2ArchiveStore(config)
    index=store.get_json(store.key("indexes","rulebooks.json"),None)
    receipt_data=json.loads((BASE/"data/rulebook-research-evidence.json").read_text())
    if receipt_data.get("schemaVersion")!=1 or not isinstance(receipt_data.get("receipts"),dict):
        raise ValueError("Invalid curated evidence file")
    profiles=receipt_data.get("profileObservations",{})
    if not isinstance(profiles,dict):
        raise ValueError("Invalid profile observations")
    result=report(store,index,receipt_data["receipts"],profile_observations=profiles)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(result["coverage"],indent=2),flush=True)

if __name__=="__main__":
    main()
