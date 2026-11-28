"""Pie chart misuse: misleading cases, honest cases, edge cases, and fix round-trips."""

from collections.abc import Sequence
from typing import Any

import pytest
from pydantic import ValidationError

from chartlint.adapters import parse_vega_lite, to_vega_lite
from chartlint.analysis import NotFixable, RuleEngine, discover_rules, run_pipeline
from chartlint.rules import pie_chart
from chartlint.rules.pie_chart import RULE, PieChartSettings
from chartlint.spec import (
    ChartSpec,
    Dataset,
    Encoding,
    FieldEncoding,
    FieldType,
    Layer,
    Mark,
    MarkType,
    Severity,
    Size,
    SourceKind,
    SpecMeta,
    UnfixedReason,
)
from chartlint.testing import assert_round_trip, fix_one, only_issue

ENGINE = RuleEngine([RULE])


def pie(
    values: Sequence[float],
    *,
    field: str = "votes",
    with_color: bool = True,
    inner_radius: float | None = None,
) -> ChartSpec:
    names = tuple(f"P{i}" for i in range(len(values)))
    return ChartSpec(
        data=Dataset(columns={"party": names, field: tuple(values)}),
        layers=(
            Layer(
                mark=Mark(type=MarkType.ARC, inner_radius=inner_radius),
                encoding=Encoding(
                    theta=FieldEncoding(field=field, type=FieldType.QUANTITATIVE),
                    color=(
                        FieldEncoding(field="party", type=FieldType.NOMINAL) if with_color else None
                    ),
                ),
            ),
        ),
        size=Size(width=300, height=300),
        meta=SpecMeta(source=SourceKind.MANUAL),
    )


# --- misleading: too many slices ------------------------------------------------------


def test_too_many_slices() -> None:
    issue = only_issue(ENGINE, pie([5.0] * 9))
    assert issue.id == "pie-chart:0:slices"
    assert issue.strength == pytest.approx(3 / 6)  # 9 slices, 3 past the limit of 6
    assert issue.severity is Severity.MEDIUM
    assert issue.evidence == {"layer": 0, "slices": 9, "max_slices": 6}
    assert issue.title == "The pie has 9 slices"


def test_slice_strength_grows_linearly_and_caps() -> None:
    strengths = [
        next((i.strength for i in ENGINE.analyze(pie([1.0] * n))), 0.0) for n in range(5, 16)
    ]
    assert strengths == sorted(strengths)
    assert strengths[:2] == [0.0, 0.0]  # 5 and 6 slices are fine
    assert strengths[-1] == 1.0


def test_donuts_are_pies_too() -> None:
    assert only_issue(ENGINE, pie([5.0] * 9, inner_radius=50)).id == "pie-chart:0:slices"


# --- misleading: total ----------------------------------------------------------------


def test_percentages_over_100() -> None:
    issue = only_issue(ENGINE, pie([45, 40, 30], field="vote_share"))
    assert issue.id == "pie-chart:0:total"
    assert issue.strength == pytest.approx(0.15 / 0.25)
    assert issue.title == "The slices add up to 115%, not 100%"
    assert "The largest, 45%, takes up 39% of the pie" in issue.explanation
    assert "overlap" in issue.explanation
    assert issue.evidence["expected_total"] == 100


def test_percentages_under_100() -> None:
    issue = only_issue(ENGINE, pie([40, 30, 15], field="percent"))
    assert issue.title == "The slices add up to 85%, not 100%"
    assert "missing" in issue.explanation


def test_fractions_are_checked_against_one() -> None:
    issue = only_issue(ENGINE, pie([0.5, 0.3, 0.4], field="fraction"))
    assert issue.evidence["expected_total"] == 1
    assert issue.title == "The slices add up to 120%, not 100%"


def test_percent_sign_in_field_name_counts() -> None:
    assert only_issue(ENGINE, pie([50, 60], field="Yes (%)")).id == "pie-chart:0:total"


def test_both_problems_at_once() -> None:
    issues = ENGINE.analyze(pie([10.0] * 12, field="share"))  # 12 slices, 120%
    assert sorted(i.id for i in issues) == ["pie-chart:0:slices", "pie-chart:0:total"]


def test_image_read_pie_carries_its_confidence(pie_spec: ChartSpec) -> None:
    issue = only_issue(ENGINE, pie_spec)  # shares of 45, 40 and 30, read from an image
    assert issue.id == "pie-chart:0:total"
    assert issue.confidence == 0.8


# --- honest ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("values", "field"),
    [
        ([45, 40, 15], "share"),  # exactly 100
        ([45.4, 40.3, 15.2], "share"),  # rounding: 100.9 is within tolerance
        ([0.5, 0.5], "fraction"),
        ([4500, 4000, 3000], "votes"),  # counts: a pie of counts is always a whole
        ([45, 40, 30], "votes"),  # no claim to be percentages
        ([450, 400, 300], "share"),  # can't be percentages
        ([1.0] * 6, "votes"),  # six slices is the limit
    ],
)
def test_honest_pies_have_no_issue(values: list[float], field: str) -> None:
    assert ENGINE.analyze(pie(values, field=field)) == []


def test_cartesian_charts_are_skipped(bar_spec: ChartSpec) -> None:
    assert ENGINE.analyze(bar_spec) == []


def test_percent_terms_match_whole_words() -> None:
    assert ENGINE.analyze(pie([45, 40, 30], field="shareholders")) == []


# --- settings -------------------------------------------------------------------------


def test_limits_come_from_settings() -> None:
    engine = RuleEngine(
        [RULE], settings={RULE.id: {"max_slices": 10, "slices_for_max_strength": 20}}
    )
    assert engine.analyze(pie([5.0] * 9)) == []
    engine = RuleEngine([RULE], settings={RULE.id: {"percent_terms": ("votes",)}})
    assert only_issue(engine, pie([45, 40, 30])).id == "pie-chart:0:total"
    engine = RuleEngine([RULE], settings={RULE.id: {"total_tolerance": 0.2}})
    assert engine.analyze(pie([45, 40, 30], field="share")) == []


def test_settings_reject_an_inverted_slice_range() -> None:
    with pytest.raises(ValidationError, match="slices_for_max_strength"):
        PieChartSettings(max_slices=8, slices_for_max_strength=8)


def test_check_is_pure() -> None:
    spec = pie([10.0] * 12, field="share")
    before = spec.model_dump()
    first = pie_chart.check(spec, RULE.defaults)
    assert pie_chart.check(spec, RULE.defaults) == first
    assert spec.model_dump() == before


# --- fix ------------------------------------------------------------------------------


def test_fix_draws_a_bar_chart() -> None:
    spec = pie([5.0] * 9)
    fixed, applied = fix_one(ENGINE, spec, only_issue(ENGINE, spec))
    assert applied.description == "Draw the values as a bar chart"
    assert [c.path for c in applied.changes] == ["/layers/0"]
    layer = fixed.layers[0]
    assert layer.mark.type is MarkType.BAR
    assert layer.encoding.theta is None
    assert layer.encoding.x is not None
    assert layer.encoding.y is not None
    assert (layer.encoding.x.field, layer.encoding.y.field) == ("party", "votes")
    assert layer.encoding.color is not None  # keeps the slice colors


def test_one_fix_resolves_both_issues() -> None:
    report = run_pipeline(pie([10.0] * 12, field="share"), engine=ENGINE)
    assert len(report.issues) == 2
    assert len(report.fixes) == 1
    assert report.unfixed == ()


@pytest.mark.parametrize(
    "spec",
    [
        pie([5.0] * 9),
        pie([45, 40, 30], field="share"),
        pie([0.5, 0.3, 0.4], field="fraction"),
        pie([10.0] * 12, field="share", inner_radius=40),
    ],
)
def test_fix_then_reanalyze_is_clean(spec: ChartSpec) -> None:
    assert_round_trip(ENGINE, spec)


def test_fix_declines_without_categories() -> None:
    report = run_pipeline(pie([5.0] * 9, with_color=False), engine=ENGINE)
    assert report.fixes == ()
    [entry] = report.unfixed
    assert entry.reason is UnfixedReason.DECLINED
    assert "no category field" in entry.message


def test_fix_declines_when_there_are_label_layers() -> None:
    vl = {
        "data": {"values": [{"p": f"P{i}", "share": 15} for i in range(8)]},
        "encoding": {
            "theta": {"field": "share", "type": "quantitative", "stack": True},
            "color": {"field": "p", "type": "nominal"},
        },
        "layer": [{"mark": "arc"}, {"mark": "text", "encoding": {"text": {"field": "p"}}}],
    }
    report = run_pipeline(parse_vega_lite(vl).spec, engine=ENGINE)
    assert {i.id for i in report.issues} == {"pie-chart:0:slices", "pie-chart:0:total"}
    assert report.fixes == ()
    assert {u.reason for u in report.unfixed} == {UnfixedReason.DECLINED}
    assert all("slice labels" in u.message for u in report.unfixed)


def test_fix_refuses_a_bogus_issue() -> None:
    issue = only_issue(ENGINE, pie([5.0] * 9))
    bogus = issue.model_copy(update={"evidence": {"layer": 4}})
    assert isinstance(ENGINE.fix(pie([5.0] * 9), bogus), NotFixable)


def test_vega_lite_pie_compiles_to_a_bar_chart() -> None:
    vl = {
        "data": {"values": [{"p": f"P{i}", "n": i + 1} for i in range(9)]},
        "mark": {"type": "arc", "innerRadius": 30},
        "encoding": {
            "theta": {"field": "n", "type": "quantitative"},
            "color": {"field": "p", "type": "nominal"},
        },
    }
    report = run_pipeline(parse_vega_lite(vl).spec, engine=ENGINE)
    assert report.corrected is not None
    compiled: Any = to_vega_lite(report.corrected)
    layer = compiled["layer"][0]
    assert layer["mark"] == {"type": "bar"}
    assert set(layer["encoding"]) == {"x", "y", "color"}
    # The corrected chart parses again and is clean.
    assert ENGINE.analyze(parse_vega_lite(compiled).spec) == []


def test_rule_is_discovered_automatically() -> None:
    assert RULE in discover_rules()
