"""Validate the generated PBIR JSON files against Microsoft's published schemas.

    python powerbi/validate_pbir.py <local mirror of json-schemas/fabric/item/report/definition>
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from jsonschema import Draft7Validator
from referencing import Registry, Resource

BASE = "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/"


def main(mirror: Path) -> int:
    def retrieve(uri: str) -> Resource:
        rel = uri.split("/definition/", 1)[1]
        return Resource.from_contents(json.loads((mirror / rel).read_text(encoding="utf-8")))

    registry = Registry(retrieve=retrieve)
    report = Path(__file__).parent / "RetailAnalytics.Report" / "definition"
    failures = 0
    for path in sorted(report.rglob("*.json")):
        doc = json.loads(path.read_text(encoding="utf-8"))
        schema_url = doc.get("$schema", "")
        if not schema_url.startswith(BASE):
            continue
        schema = retrieve(schema_url).contents
        errors = list(Draft7Validator(schema, registry=registry).iter_errors(doc))
        for e in errors[:5]:
            failures += 1
            print(f"{path.relative_to(report)}: {'/'.join(map(str, e.absolute_path))}: {e.message[:300]}")
    print(f"checked {len(list(report.rglob('*.json')))} files, {failures} errors")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main(Path(sys.argv[1])))
