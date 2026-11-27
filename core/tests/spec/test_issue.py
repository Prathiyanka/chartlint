from typing import Any

import pytest
from pydantic import TypeAdapter, ValidationError

from chartlint.spec.issue import (
    DataRangeRegion,
    ImageBoxRegion,
    Issue,
    MarksRegion,
    Region,
    Severity,
    severity_for,
)


def make_issue(**overrides: Any) -> Issue:
    fields: dict[str, Any] = {
        "id": "truncated-y-axis:0:y",
        "rule_id": "truncated-y-axis",
        "strength": 0.8,
        "title": "Bar chart y-axis doesn't start at zero",
        "explanation": "Bars start at 95, so a 3% difference looks like a 3x difference.",
        "evidence": {"baseline": 95.0, "data_min": 96.0},
        "regions": (DataRangeRegion(layer=0, channel="y", start=0, end=95),),
        "fixable": True,
    }
    return Issue(**(fields | overrides))


@pytest.mark.parametrize(
    ("strength", "severity"),
    [
        (0.0, Severity.INFO),
        (0.1999, Severity.INFO),
        (0.20, Severity.LOW),
        (0.4499, Severity.LOW),
        (0.45, Severity.MEDIUM),
        (0.6999, Severity.MEDIUM),
        (0.70, Severity.HIGH),
        (1.0, Severity.HIGH),
    ],
)
def test_severity_thresholds(strength: float, severity: Severity) -> None:
    assert severity_for(strength) is severity
    assert make_issue(strength=strength).severity is severity


def test_severity_is_serialized() -> None:
    dumped = make_issue().model_dump(mode="json")
    assert dumped["severity"] == "high"


def test_round_trip_with_derived_severity() -> None:
    issue = make_issue()
    assert Issue.model_validate_json(issue.model_dump_json()) == issue


def test_matching_severity_is_accepted() -> None:
    payload = make_issue().model_dump(mode="json")
    assert Issue.model_validate(payload).severity is Severity.HIGH


def test_contradicting_severity_is_rejected() -> None:
    payload = make_issue(strength=0.1).model_dump(mode="json") | {"severity": "high"}
    with pytest.raises(ValidationError, match="contradicts strength"):
        Issue.model_validate(payload)


def test_severity_cannot_be_passed_directly() -> None:
    with pytest.raises(ValidationError, match="contradicts"):
        make_issue(strength=0.9, severity="low")


def test_severity_updates_with_strength_on_copy() -> None:
    assert make_issue().model_copy(update={"strength": 0.3}).severity is Severity.LOW


@pytest.mark.parametrize("bad", [-0.01, 1.01])
def test_strength_and_confidence_are_bounded(bad: float) -> None:
    with pytest.raises(ValidationError):
        make_issue(strength=bad)
    with pytest.raises(ValidationError):
        make_issue(confidence=bad)


@pytest.mark.parametrize("field", ["id", "rule_id", "title", "explanation"])
def test_text_fields_must_be_non_empty(field: str) -> None:
    with pytest.raises(ValidationError):
        make_issue(**{field: ""})


# --- regions --------------------------------------------------------------------------

REGIONS: TypeAdapter[tuple[Region, ...]] = TypeAdapter(tuple[Region, ...])


def test_regions_parse_by_kind() -> None:
    parsed = REGIONS.validate_python(
        [
            {"kind": "axis", "layer": 0, "channel": "y"},
            {"kind": "data_range", "layer": 0, "channel": "y", "start": 0, "end": 95},
            {"kind": "marks", "layer": 1, "rows": [2, 3]},
            {"kind": "chart", "part": "legend"},
            {"kind": "image_box", "x0": 0.1, "y0": 0.1, "x1": 0.5, "y1": 0.9},
        ]
    )
    assert [r.kind for r in parsed] == ["axis", "data_range", "marks", "chart", "image_box"]


def test_unknown_region_kind_rejected() -> None:
    with pytest.raises(ValidationError):
        REGIONS.validate_python([{"kind": "pixels", "x": 1}])


def test_region_validation() -> None:
    with pytest.raises(ValidationError, match="start must be <= end"):
        DataRangeRegion(layer=0, channel="y", start=5, end=1)
    with pytest.raises(ValidationError):
        MarksRegion(layer=0, rows=())
    with pytest.raises(ValidationError):
        MarksRegion(layer=0, rows=(-1,))
    with pytest.raises(ValidationError, match="x0 <= x1"):
        ImageBoxRegion(x0=0.6, y0=0, x1=0.5, y1=1)
    with pytest.raises(ValidationError):
        ImageBoxRegion(x0=0, y0=0, x1=1.2, y1=1)
