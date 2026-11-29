"""Validate only the public Creation Assistant contract resources."""
import json
from pathlib import Path
from jsonschema import Draft202012Validator, FormatChecker

ROOT = Path(__file__).resolve().parents[1] / "data" / "creation-assistant"

def main():
    schema = json.loads((ROOT / "schema.json").read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    for name in ("manifest.json", "templates.json", "research-summary.json"):
        raw = (ROOT / name).read_bytes()
        validator.validate(json.loads(raw))
        print(f"{name}: validated ({len(raw):,} bytes)")

if __name__ == "__main__":
    main()
