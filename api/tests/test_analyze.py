from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from chartlint.analysis import NoSettings, Rule, RuleEngine
from chartlint.spec import ChartSpec, Issue
from chartlint_api.main import create_app
from chartlint_api.schema import build_json_schemas

SCHEMA_DIR = Path(__file__).resolve().parents[2] / "schemas"


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app())


def truncated_bar() -> dict[str, Any]:
    return {
        "title": "Quarterly sales",
        "data": {"values": [{"q": "Q1", "sales": 96}, {"q": "Q2", "sales": 99}]},
        "mark": "bar",
        "encoding": {
            "x": {"field": "q", "type": "ordinal"},
            "y": {"field": "sales", "type": "quantitative", "scale": {"domain": [95, 100]}},
        },
    }


def test_analyze_misleading_chart(client: TestClient) -> None:
    response = client.post("/analyze", json={"vega_lite": truncated_bar()})
    assert response.status_code == 200
    body = response.json()

    [issue] = body["report"]["issues"]
    assert issue["rule_id"] == "truncated-y-axis"
    assert issue["severity"] == "high"
    assert body["report"]["score"]["score"] == pytest.approx(95 / 99)
    assert body["report"]["score"]["contributions"][0]["issue_id"] == issue["id"]

    [fix] = body["report"]["fixes"]
    assert fix["description"] == "Start the y-axis at 0"
    assert fix["changes"][0]["after"] == [0.0, 100.0]

    corrected_y = body["corrected_vega_lite"]["layer"][0]["encoding"]["y"]
    assert corrected_y["scale"]["domain"] == [0, 100]
    original_y = body["original_vega_lite"]["layer"][0]["encoding"]["y"]
    assert original_y["scale"]["domain"] == [95, 100]


def test_analyze_honest_chart(client: TestClient) -> None:
    vl = truncated_bar()
    vl["encoding"]["y"]["scale"] = {"domain": [0, 100]}
    body = client.post("/analyze", json={"vega_lite": vl}).json()
    assert body["report"]["issues"] == []
    assert body["report"]["score"]["score"] == 0
    assert body["corrected_vega_lite"] is None


def test_unsupported_spec_is_a_422_with_code_and_path(client: TestClient) -> None:
    vl = truncated_bar()
    vl["encoding"]["x"]["bin"] = True
    response = client.post("/analyze", json={"vega_lite": vl})
    assert response.status_code == 422
    assert response.json()["detail"] == {
        "code": "unsupported",
        "message": "'bin' isn't supported yet",
        "path": "layer[0].encoding.x.bin",
    }


@pytest.mark.parametrize(
    ("body", "path"),
    [({"spec": {}}, "vega_lite"), ({"vega_lite": {}, "max_rows": 1}, "max_rows")],
)
def test_malformed_request_uses_the_same_error_shape(
    client: TestClient, body: dict[str, Any], path: str
) -> None:
    response = client.post("/analyze", json=body)
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail["code"] == "invalid"
    assert detail["path"].startswith(path)


def test_sampling_notice_is_returned(client: TestClient) -> None:
    vl = truncated_bar()
    vl["data"]["values"] = [{"q": f"Q{i}", "sales": 96 + i % 3} for i in range(50)]
    body = client.post("/analyze", json={"vega_lite": vl, "max_rows": 10}).json()
    assert [n["code"] for n in body["report"]["notices"]] == ["data-sampled"]
    assert len(body["original_vega_lite"]["data"]["values"]) == 10


def test_rule_bug_is_a_500_not_a_crash() -> None:
    def broken(spec: ChartSpec, settings: NoSettings) -> list[Issue]:
        raise RuntimeError("boom")

    engine = RuleEngine([Rule(id="broken", title="t", rationale="r", check=broken)])
    response = TestClient(create_app(engine)).post("/analyze", json={"vega_lite": truncated_bar()})
    assert response.status_code == 500
    assert response.json()["detail"]["code"] == "rule-error"


def test_rules_endpoint_lists_builtin_rules(client: TestClient) -> None:
    rules = {r["id"]: r for r in client.get("/rules").json()}
    assert rules["truncated-y-axis"]["fixable"] is True
    assert list(rules) == sorted(rules)  # discovery order is by id


def test_committed_api_schemas_are_up_to_date() -> None:
    for filename, expected in build_json_schemas().items():
        path = SCHEMA_DIR / filename
        assert path.exists(), f"missing {path}; run: uv run python -m chartlint_api.schema"
        assert path.read_text(encoding="utf-8") == expected, f"{filename} is stale"
