import json
import re
import sys
from pathlib import Path

import yaml
from fastavro import parse_schema
from openapi_spec_validator import validate

ROOT = Path(r"E:\AI PROJECT\NASA")
DOC = ROOT / "ASTRA_Implementation_Architecture.md"
REPORT = ROOT / ".architecture-work" / "validation-report.json"
text = DOC.read_text(encoding="utf-8")
results = []


def record(name, passed, detail):
    results.append({"check": name, "passed": bool(passed), "detail": detail})


record("code_fences_balanced", text.count("```") % 2 == 0, text.count("```"))
record("no_drafting_markers", "<!-- SECTION_" not in text, "SECTION markers absent")
record("sources_block", "## Sources" in text, "Sources block present")
for section in range(1, 14):
    record(f"section_{section}", bool(re.search(rf"^# {section}\. ", text, re.M)), f"Section {section} required")

required_terms = [
    "RAPID", "Lightkurve", "PDCSAP_FLUX", "SAP_FLUX", "TIMECORR", "QUALITY",
    "BLS", "TLS", "TESS-EB", "NASA Exoplanet Archive", "ExoFOP", "MPC",
    "oidc: []", "Idempotency-Key", "If-Match", "VOEvent", "WCAG 2.1 AA",
    "/api/v1/mast/search", "/api/v1/transits/searches", "/api/v1/review-queue",
    "TransitFormer", "ConvNeXt-Tiny", "RealNVP", "Isolation Forest",
]
for term in required_terms:
    record(f"required_{term}", term in text, term)

blocks = re.findall(r"^```([A-Za-z0-9_-]*)\n(.*?)^```\s*$", text, re.M | re.S)
record("mermaid_diagram_count", sum(1 for lang, _ in blocks if lang == "mermaid") == 9,
       sum(1 for lang, _ in blocks if lang == "mermaid"))

json_count = 0
avro_count = 0
yaml_count = 0
openapi_count = 0
for index, (lang, body) in enumerate(blocks, 1):
    if lang == "json":
        json_count += 1
        try:
            value = json.loads(body)
            record(f"json_block_{index}", True, "valid JSON")
            if isinstance(value, dict) and value.get("type") == "record":
                avro_count += 1
                try:
                    parse_schema(value)
                    record(f"avro_block_{index}", True, value.get("name"))
                except Exception as exc:
                    record(f"avro_block_{index}", False, str(exc))
        except Exception as exc:
            record(f"json_block_{index}", False, str(exc))
    elif lang == "yaml":
        yaml_count += 1
        try:
            value = yaml.safe_load(body)
            record(f"yaml_block_{index}", True, "valid YAML")
            if isinstance(value, dict) and str(value.get("openapi", "")).startswith("3.1"):
                openapi_count += 1
                out = ROOT / ".architecture-work" / f"openapi-{openapi_count}.yaml"
                out.write_text(body, encoding="utf-8")
                try:
                    validate(value)
                    record(f"openapi_block_{index}", True, f"OpenAPI {value['openapi']}")
                except Exception as exc:
                    record(f"openapi_block_{index}", False, str(exc))
        except Exception as exc:
            record(f"yaml_block_{index}", False, str(exc))

record("json_blocks_expected", json_count == 6, json_count)
record("avro_schemas_expected", avro_count == 3, avro_count)
record("yaml_blocks_expected", yaml_count == 3, yaml_count)
record("openapi_documents_expected", openapi_count == 1, openapi_count)

passed = all(item["passed"] for item in results)
report = {
    "passed": passed,
    "document": str(DOC),
    "checks": results,
    "summary": {
        "total": len(results),
        "failed": sum(not item["passed"] for item in results),
        "json_blocks": json_count,
        "avro_schemas": avro_count,
        "yaml_blocks": yaml_count,
        "openapi_documents": openapi_count,
        "mermaid_diagrams": sum(1 for lang, _ in blocks if lang == "mermaid"),
    },
}
REPORT.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
print(json.dumps(report["summary"], indent=2))
for item in results:
    if not item["passed"]:
        print(f"FAIL {item['check']}: {item['detail']}")
if not passed:
    sys.exit(1)
print("ALL_STRUCTURE_AND_SCHEMA_CHECKS_PASSED")
