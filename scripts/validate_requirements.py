#!/usr/bin/env python3
"""Validate the requirements registry against its schema and internal references.

Checks (each failure exits non-zero):
  1. every requirement validates against docs/req/req-schema.json (Draft 2020-12);
  2. requirement IDs are unique;
  3. every depends_on entry names an existing requirement ID.

Prints the number of valid requirements.
"""

import json
import sys
from pathlib import Path

import jsonschema
import yaml

ROOT = Path(__file__).resolve().parents[1]
REQUIREMENTS = ROOT / "docs" / "req" / "requirements.yaml"
SCHEMA = ROOT / "docs" / "req" / "req-schema.json"


def main() -> int:
    registry = yaml.safe_load(REQUIREMENTS.read_text(encoding="utf-8"))
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))

    try:
        jsonschema.Draft202012Validator(schema).validate(registry)
    except jsonschema.ValidationError as error:
        print(f"schema validation failed: {error.message}", file=sys.stderr)
        print(f"  at: {'/'.join(str(part) for part in error.absolute_path)}", file=sys.stderr)
        return 1

    requirements = registry.get("requirements", [])
    ids = [item["id"] for item in requirements]

    duplicates = sorted({req_id for req_id in ids if ids.count(req_id) > 1})
    if duplicates:
        print(f"duplicate requirement IDs: {', '.join(duplicates)}", file=sys.stderr)
        return 1

    known = set(ids)
    unknown = []
    for item in requirements:
        for dependency in item.get("depends_on", []) or []:
            if dependency not in known:
                unknown.append(f"{item['id']} -> {dependency}")
    if unknown:
        print("unknown depends_on references:", file=sys.stderr)
        for reference in unknown:
            print(f"  {reference}", file=sys.stderr)
        return 1

    print(f"{len(requirements)} requirements valid")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
