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
    [({"spec": {}}, "spec"), ({"vega_lite": {}, "max_rows": 1}, "max_rows")],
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


def test_rules_endpoint_describes_settings(client: TestClient) -> None:
    rules = {r["id"]: r for r in client.get("/rules").json()}
    assert rules["truncated-y-axis"]["settings"] == []
    slices = {s["name"]: s for s in rules["pie-chart"]["settings"]}["max_slices"]
    assert slices == {
        "name": "max_slices",
        "label": "Max slices",
        "kind": "integer",
        "default": 6,
        "minimum": 2,
        "maximum": 50,
        "exclusive_minimum": False,
        "exclusive_maximum": False,
        "description": "The most slices a pie can have before it's flagged.",
    }
    terms = {s["name"]: s for s in rules["inverted-axis"]["settings"]}["conventional_terms"]
    assert terms["kind"] == "string-list"
    assert "rank" in terms["default"]


def wide_line() -> dict[str, Any]:
    return {
        "width": 1000,
        "height": 100,
        "data": {"values": [{"t": 1, "v": 2}, {"t": 2, "v": 3}]},
        "mark": "line",
        "encoding": {
            "x": {"field": "t", "type": "quantitative", "title": "T"},
            "y": {"field": "v", "type": "quantitative", "title": "V"},
        },
    }


def test_analyze_applies_setting_overrides(client: TestClient) -> None:
    default = client.post("/analyze", json={"vega_lite": wide_line()}).json()
    assert [i["rule_id"] for i in default["report"]["issues"]] == ["extreme-aspect-ratio"]
    relaxed = client.post(
        "/analyze",
        json={"vega_lite": wide_line(), "settings": {"extreme-aspect-ratio": {"max_ratio": 20}}},
    ).json()
    assert relaxed["report"]["issues"] == []


@pytest.mark.parametrize(
    ("settings", "path"),
    [
        ({"no-such-rule": {}}, "settings.no-such-rule"),
        ({"pie-chart": {"max_slices": 1}}, "settings.pie-chart.max_slices"),
        ({"pie-chart": {"bogus": 1}}, "settings.pie-chart.bogus"),
    ],
)
def test_invalid_settings_are_a_422(
    client: TestClient, settings: dict[str, Any], path: str
) -> None:
    response = client.post("/analyze", json={"vega_lite": wide_line(), "settings": settings})
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "invalid"
    assert response.json()["detail"]["path"] == path


def test_committed_api_schemas_are_up_to_date() -> None:
    for filename, expected in build_json_schemas().items():
        path = SCHEMA_DIR / filename
        assert path.exists(), f"missing {path}; run: uv run python -m chartlint_api.schema"
        assert path.read_text(encoding="utf-8") == expected, f"{filename} is stale"


MATPLOTLIB_BARS = """import matplotlib.pyplot as plt
plt.bar(["Q1", "Q2"], [96, 99])
plt.ylim(95, 100)
plt.ylabel("Sales")
"""


def test_analyze_matplotlib_code(client: TestClient) -> None:
    response = client.post("/analyze", json={"matplotlib": MATPLOTLIB_BARS})
    assert response.status_code == 200
    body = response.json()
    assert [i["rule_id"] for i in body["report"]["issues"]] == ["truncated-y-axis"]
    assert body["original_vega_lite"]["layer"][0]["encoding"]["y"]["scale"]["domain"] == [95, 100]
    assert body["corrected_vega_lite"] is not None


def test_unsupported_matplotlib_points_to_the_cli(client: TestClient) -> None:
    code = "import numpy as np\nimport matplotlib.pyplot as plt\nplt.plot(np.arange(3))\n"
    response = client.post("/analyze", json={"matplotlib": code})
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail["code"] == "unsupported"
    assert detail["path"] == "line 1"
    assert "chartlint check script.py" in detail["message"]


def test_hostile_matplotlib_is_rejected_not_run(client: TestClient, tmp_path: Path) -> None:
    sentinel = tmp_path / "pwned.txt"
    code = f"__import__('os').system('echo x > {sentinel.as_posix()}')"
    response = client.post("/analyze", json={"matplotlib": code})
    assert response.status_code == 422
    assert not sentinel.exists()


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"vega_lite": {"mark": "bar"}, "matplotlib": "import matplotlib.pyplot as plt"},
    ],
)
def test_exactly_one_input_is_required(client: TestClient, body: dict[str, Any]) -> None:
    response = client.post("/analyze", json=body)
    assert response.status_code == 422
    assert "exactly one of vega_lite or matplotlib" in response.json()["detail"]["message"]
