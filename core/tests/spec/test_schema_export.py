import json
from pathlib import Path

import chartlint.spec as spec_pkg
from chartlint.spec.schema import build_json_schemas

SCHEMA_DIR = Path(__file__).resolve().parents[3] / "schemas"


def test_committed_schemas_are_up_to_date() -> None:
    for filename, expected in build_json_schemas().items():
        path = SCHEMA_DIR / filename
        assert path.exists(), f"missing {path}; run: uv run python -m chartlint.spec.schema"
        actual = path.read_text(encoding="utf-8")
        assert actual == expected, (
            f"{filename} is stale; run: uv run python -m chartlint.spec.schema schemas"
        )


def test_report_schema_includes_derived_fields() -> None:
    report = json.loads(build_json_schemas()["analysis-report.schema.json"])
    assert "score" in report["properties"]
    issue = report["$defs"]["Issue"]
    assert "severity" in issue["properties"]


def test_regions_use_a_discriminator() -> None:
    report = json.loads(build_json_schemas()["analysis-report.schema.json"])
    regions = report["$defs"]["Issue"]["properties"]["regions"]["items"]
    assert regions["discriminator"]["propertyName"] == "kind"


def test_public_api_exports_resolve() -> None:
    for name in spec_pkg.__all__:
        assert hasattr(spec_pkg, name), name
