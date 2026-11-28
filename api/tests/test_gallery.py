"""The web app's example gallery: every example must show exactly the rules it's about.

The galleries live with the UI (``web/src/examples/*.json``), but whether an example
demonstrates its rule is a fact about the analysis, so it's checked here, through the API.
"""

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from chartlint.adapters import parse_vega_lite
from chartlint.analysis import RuleEngine, discover_rules
from chartlint_api.main import create_app

EXAMPLE_DIR = Path(__file__).resolve().parents[2] / "web" / "src" / "examples"
EXAMPLES: list[dict[str, Any]] = json.loads((EXAMPLE_DIR / "gallery.json").read_text("utf-8"))
MPL_EXAMPLES: list[dict[str, Any]] = json.loads(
    (EXAMPLE_DIR / "matplotlib-gallery.json").read_text("utf-8")
)


@pytest.fixture(scope="module")
def client() -> TestClient:
    return TestClient(create_app())


@pytest.mark.parametrize("example", EXAMPLES, ids=[e["id"] for e in EXAMPLES])
def test_example_shows_exactly_its_rules(client: TestClient, example: dict[str, Any]) -> None:
    response = client.post("/analyze", json={"vega_lite": example["spec"]})
    assert response.status_code == 200, response.json()
    report = response.json()["report"]
    assert sorted({i["rule_id"] for i in report["issues"]}) == sorted(example["rules"])
    assert report["unfixed"] == []


@pytest.mark.parametrize("example", EXAMPLES, ids=[e["id"] for e in EXAMPLES])
def test_example_correction_is_clean(client: TestClient, example: dict[str, Any]) -> None:
    corrected = client.post("/analyze", json={"vega_lite": example["spec"]}).json()[
        "corrected_vega_lite"
    ]
    assert corrected is not None
    assert RuleEngine().analyze(parse_vega_lite(corrected).spec) == []


def test_gallery_covers_every_rule_and_has_multi_issue_examples() -> None:
    covered = {rule for e in EXAMPLES for rule in e["rules"]}
    assert covered == {r.id for r in discover_rules()}
    assert sum(len(e["rules"]) > 1 for e in EXAMPLES) >= 2
    assert len({e["id"] for e in EXAMPLES}) == len(EXAMPLES)


@pytest.mark.parametrize("example", MPL_EXAMPLES, ids=[e["id"] for e in MPL_EXAMPLES])
def test_matplotlib_example_shows_exactly_its_rules(
    client: TestClient, example: dict[str, Any]
) -> None:
    response = client.post("/analyze", json={"matplotlib": example["code"]})
    assert response.status_code == 200, response.json()
    body = response.json()
    assert sorted({i["rule_id"] for i in body["report"]["issues"]}) == sorted(example["rules"])
    corrected = body["corrected_vega_lite"]
    assert corrected is not None
    assert RuleEngine().analyze(parse_vega_lite(corrected).spec) == []


def test_matplotlib_gallery_is_small_and_distinct() -> None:
    assert 3 <= len(MPL_EXAMPLES) <= 4
    assert len({e["id"] for e in MPL_EXAMPLES}) == len(MPL_EXAMPLES)
    assert not {e["id"] for e in MPL_EXAMPLES} & {e["id"] for e in EXAMPLES}
