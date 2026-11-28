"""Extreme aspect ratio: misleading cases, honest cases, edge cases, and fix round-trips."""

import math
from typing import Any

import pytest
from pydantic import ValidationError

from chartlint.adapters import parse_vega_lite, to_vega_lite
from chartlint.analysis import NotFixable, RuleEngine, discover_rules, run_pipeline
from chartlint.rules import extreme_aspect_ratio
from chartlint.rules.extreme_aspect_ratio import RULE, ExtremeAspectRatioSettings
from chartlint.spec import (
    Axis,
    ChartSpec,
    Dataset,
    Encoding,
    FieldEncoding,
    FieldProvenance,
    FieldType,
    Layer,
    Mark,
    MarkType,
    Severity,
    Size,
    SourceKind,
    SpecMeta,
    ValueSource,
)
from chartlint.testing import assert_round_trip, fix_one, only_issue

ENGINE = RuleEngine([RULE])


def chart(
    width: float,
    height: float,
    *,
    mark: MarkType = MarkType.LINE,
    provenance: dict[str, FieldProvenance] | None = None,
) -> ChartSpec:
    return ChartSpec(
        data=Dataset(columns={"t": ("2020-01-01", "2021-01-01"), "v": (1.0, 2.0)}),
        layers=(
            Layer(
                mark=Mark(type=mark),
                encoding=Encoding(
                    x=FieldEncoding(field="t", type=FieldType.TEMPORAL, axis=Axis()),
                    y=FieldEncoding(field="v", type=FieldType.QUANTITATIVE, axis=Axis(title="V")),
                ),
            ),
        ),
        size=Size(width=width, height=height),
        meta=SpecMeta(source=SourceKind.MANUAL, provenance=provenance or {}),
    )


# --- misleading -----------------------------------------------------------------------


def test_too_wide() -> None:
    issue = only_issue(ENGINE, chart(1800, 200))  # 9:1, three times past 3:1
    assert issue.id == "extreme-aspect-ratio:0:view"
    assert issue.strength == pytest.approx(1.0)
    assert issue.severity is Severity.HIGH
    assert issue.evidence["shape"] == "wide"
    assert issue.evidence["ratio"] == 9
    assert "9.0 times wider" in issue.explanation
    assert [r.kind for r in issue.regions] == ["chart"]


def test_too_tall() -> None:
    issue = only_issue(ENGINE, chart(150, 600))  # 0.25, three times past 0.75
    assert issue.evidence["shape"] == "tall"
    assert issue.strength == pytest.approx(1.0)
    assert "4.0 times taller" in issue.explanation


def test_area_charts_are_checked_too() -> None:
    assert ENGINE.analyze(chart(1200, 200, mark=MarkType.AREA))


def test_strength_is_symmetric_in_log_space() -> None:
    wide = only_issue(ENGINE, chart(600, 100)).strength  # 2× past max (6 vs 3)
    tall = only_issue(ENGINE, chart(75 / 2, 100)).strength  # 2× past min (0.375 vs 0.75)
    assert wide == pytest.approx(tall)
    assert wide == pytest.approx(math.log(2) / math.log(3))


def test_strength_grows_smoothly() -> None:
    strengths = [
        next(iter(ENGINE.analyze(chart(w, 100))), None) for w in (300, 301, 400, 600, 900, 2000)
    ]
    values = [i.strength if i else 0.0 for i in strengths]
    assert values == sorted(values)
    assert values[0] == 0.0
    assert values[1] == pytest.approx(0.0, abs=0.01)
    assert values[-1] == 1.0


def test_low_confidence_size_lowers_issue_confidence() -> None:
    prov = {"/size/width": FieldProvenance(source=ValueSource.ESTIMATED, confidence=0.5)}
    assert only_issue(ENGINE, chart(1800, 200, provenance=prov)).confidence == 0.5


# --- honest ---------------------------------------------------------------------------


@pytest.mark.parametrize(("width", "height"), [(300, 300), (600, 200), (225, 300), (800, 300)])
def test_moderate_ratios_have_no_issue(width: float, height: float) -> None:
    assert ENGINE.analyze(chart(width, height)) == []


def test_bars_and_pies_are_skipped(bar_spec: ChartSpec, pie_spec: ChartSpec) -> None:
    assert ENGINE.analyze(chart(3000, 100, mark=MarkType.BAR)) == []
    assert ENGINE.analyze(chart(3000, 100, mark=MarkType.POINT)) == []
    assert ENGINE.analyze(pie_spec) == []


# --- settings -------------------------------------------------------------------------


def test_band_comes_from_settings() -> None:
    engine = RuleEngine([RULE], settings={RULE.id: {"max_ratio": 10.0}})
    assert engine.analyze(chart(1800, 200)) == []
    engine = RuleEngine([RULE], settings={RULE.id: {"max_ratio": 1.5, "severe_factor": 2.0}})
    assert only_issue(engine, chart(600, 200)).strength == pytest.approx(1.0)


def test_settings_reject_an_empty_band() -> None:
    with pytest.raises(ValidationError, match="min_ratio must be below"):
        ExtremeAspectRatioSettings(min_ratio=3, max_ratio=2)
    with pytest.raises(ValidationError):
        ExtremeAspectRatioSettings(severe_factor=1)


def test_check_is_pure() -> None:
    spec = chart(1800, 200)
    before = spec.model_dump()
    first = extreme_aspect_ratio.check(spec, RULE.defaults)
    assert extreme_aspect_ratio.check(spec, RULE.defaults) == first
    assert spec.model_dump() == before


# --- fix ------------------------------------------------------------------------------


def test_fix_keeps_width_and_resizes_height() -> None:
    spec = chart(1800, 200)
    fixed, applied = fix_one(ENGINE, spec, only_issue(ENGINE, spec))
    assert (fixed.size.width, fixed.size.height) == (1800, 600)
    assert applied.description == "Resize the plot to 1800 × 600 px"
    assert fixed.provenance_of("/size/height").source is ValueSource.FIXED


def test_fix_rounds_toward_the_band() -> None:
    wide = fix_one(ENGINE, chart(1000, 100), only_issue(ENGINE, chart(1000, 100)))[0]
    assert wide.size.height == 334  # 1000 / 3 = 333.3, rounded up
    assert wide.size.aspect_ratio <= 3
    tall = fix_one(ENGINE, chart(100, 1000), only_issue(ENGINE, chart(100, 1000)))[0]
    assert tall.size.height == 133  # 100 / 0.75 = 133.3, rounded down
    assert tall.size.aspect_ratio >= 0.75


@pytest.mark.parametrize(
    ("width", "height"), [(1800, 200), (1000, 100), (100, 1000), (301, 100), (74, 100)]
)
def test_fix_then_reanalyze_is_clean(width: float, height: float) -> None:
    assert_round_trip(ENGINE, chart(width, height))


def test_fix_respects_overridden_settings() -> None:
    engine = RuleEngine([RULE], settings={RULE.id: {"max_ratio": 2.0}})
    assert assert_round_trip(engine, chart(1000, 100)).size.height == 500


def test_fix_refuses_when_nothing_is_wrong() -> None:
    issue = only_issue(ENGINE, chart(1800, 200))
    assert isinstance(ENGINE.fix(chart(300, 300), issue), NotFixable)


def test_vega_lite_round_trip_emits_the_new_height() -> None:
    vl = {
        "data": {"values": [{"t": "2020-01-01", "v": 1}, {"t": "2021-01-01", "v": 3}]},
        "mark": "line",
        "width": 1200,
        "height": 100,
        "encoding": {
            "x": {"field": "t", "type": "temporal"},
            "y": {"field": "v", "type": "quantitative"},
        },
    }
    report = run_pipeline(parse_vega_lite(vl).spec, engine=ENGINE)
    assert report.corrected is not None
    compiled: Any = to_vega_lite(report.corrected)
    assert (compiled["width"], compiled["height"]) == (1200, 400)


def test_rule_is_discovered_automatically() -> None:
    assert RULE in discover_rules()
