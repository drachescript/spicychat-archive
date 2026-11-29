"""Validate public Creation Assistant resources, including actual byte budgets."""
import json
from pathlib import Path
from jsonschema import Draft202012Validator, FormatChecker

ROOT = Path(__file__).resolve().parents[1] / "data" / "creation-assistant"

def main():
    schema = json.loads((ROOT / "schema.json").read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    manifest = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))
    caps = {"manifest.json": 65536,
            "templates.json": manifest["resources"]["templates"]["maxBytes"],
            "research-summary.json": manifest["resources"]["researchSummary"]["maxBytes"]}
    for name, resource_schema in zip(caps, schema["oneOf"]):
        raw = (ROOT / name).read_bytes()
        if len(raw) > caps[name]:
            raise ValueError(f"{name}: byte budget exceeded")
        validator = Draft202012Validator(resource_schema, format_checker=FormatChecker())
        errors = list(validator.iter_errors(json.loads(raw)))
        if errors:
            details = "; ".join(f"{list(e.absolute_path)}: {e.message[:200]}" for e in errors[:10])
            raise ValueError(f"{name}: {details}")
        print(f"{name}: validated ({len(raw):,} bytes)")

if __name__ == "__main__":
    main()
