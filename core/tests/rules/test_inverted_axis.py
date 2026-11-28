"""Inverted axis: misleading cases, honest cases, edge cases, and fix round-trips."""

from collections.abc import Sequence
from typing import Any

import pytest

from chartlint.adapters import parse_vega_lite, to_vega_lite
from chartlint.analysis import NotFixable, RuleEngine, discover_rules, run_pipeline
from chartlint.rules import inverted_axis
from chartlint.rules.inverted_axis import RULE, InvertedAxisSettings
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
    Scale,
    Severity,
    Size,
    SourceKind,
    SpecMeta,
    ValueSource,
)
from chartlint.testing import assert_round_trip, fix_one, only_issue

ENGINE = RuleEngine([RULE])
YEARS = ("2019-01-01", "2020-01-01", "2021-01-01")


def chart(
    *,
    y_reverse: bool = False,
    y_domain: tuple[float, float] | None = (0, 100),
    x_reverse: bool = False,
    x_type: FieldType = FieldType.TEMPORAL,
    x_values: Sequence[Any] = YEARS,
    y_field: str = "deaths",
    y_title: str | None = "Deaths",
    mark: MarkType = MarkType.AREA,
    provenance: dict[str, FieldProvenance] | None = None,
) -> ChartSpec:
    return ChartSpec(
        data=Dataset(columns={"x": tuple(x_values), y_field: (90.0, 60.0, 30.0)}),
        layers=(
            Layer(
                mark=Mark(type=mark),
                encoding=Encoding(
                    x=FieldEncoding(
                        field="x", type=x_type, scale=Scale(reverse=x_reverse), axis=Axis()
                    ),
                    y=FieldEncoding(
                        field=y_field,
                        type=FieldType.QUANTITATIVE,
                        scale=Scale(domain=y_domain, reverse=y_reverse),
                        axis=Axis(title=y_title),
                    ),
                ),
            ),
        ),
        size=Size(width=400, height=300),
        meta=SpecMeta(source=SourceKind.MANUAL, provenance=provenance or {}),
    )


# --- misleading -----------------------------------------------------------------------


def test_upside_down_y_axis() -> None:
    issue = only_issue(ENGINE, chart(y_reverse=True))
    assert issue.id == "inverted-axis:0:y"
    assert issue.strength == pytest.approx(0.8)
    assert issue.severity is Severity.HIGH
    assert issue.fixable
    assert issue.evidence == {"layer": 0, "channel": "y", "cause": "reverse", "temporal": False}
    assert [r.kind for r in issue.regions] == ["axis"]
    assert "up to mean more" in issue.explanation


def test_descending_domain_counts_as_inverted() -> None:
    issue = only_issue(ENGINE, chart(y_domain=(100, 0)))
    assert issue.evidence["cause"] == "descending-domain"


def test_time_running_right_to_left() -> None:
    issue = only_issue(ENGINE, chart(x_reverse=True))
    assert issue.id == "inverted-axis:0:x"
    assert issue.strength == pytest.approx(0.6)
    assert issue.title == "Time runs right to left"


def test_ordinal_dates_and_numbers_are_ordered_too() -> None:
    dated = only_issue(ENGINE, chart(x_reverse=True, x_type=FieldType.ORDINAL))
    assert dated.evidence["temporal"] is True
    numbered = only_issue(
        ENGINE, chart(x_reverse=True, x_type=FieldType.ORDINAL, x_values=(1, 2, 3))
    )
    assert numbered.evidence["temporal"] is False
    assert numbered.strength == pytest.approx(0.45)


def test_both_axes_inverted_gives_two_issues() -> None:
    issues = ENGINE.analyze(chart(y_reverse=True, x_reverse=True))
    assert [i.id for i in issues] == ["inverted-axis:0:y", "inverted-axis:0:x"]


def test_low_confidence_scale_lowers_issue_confidence() -> None:
    prov = {
        "/layers/0/encoding/y/scale": FieldProvenance(source=ValueSource.ESTIMATED, confidence=0.4)
    }
    assert only_issue(ENGINE, chart(y_reverse=True, provenance=prov)).confidence == 0.4


# --- honest ---------------------------------------------------------------------------


def test_normal_axes_have_no_issue(bar_spec: ChartSpec) -> None:
    assert ENGINE.analyze(chart()) == []
    assert ENGINE.analyze(bar_spec) == []


def test_reverse_and_descending_domain_cancel_out() -> None:
    assert ENGINE.analyze(chart(y_reverse=True, y_domain=(100, 0))) == []


def test_nominal_categories_have_no_direction() -> None:
    spec = chart(x_reverse=True, x_type=FieldType.NOMINAL, x_values=("a", "b", "c"))
    assert ENGINE.analyze(spec) == []


@pytest.mark.parametrize(
    ("field", "title"),
    [("rank", "Rank"), ("chart_position", None), ("depth_m", "Depth (m)"), ("score", "Place")],
)
def test_conventionally_inverted_fields_are_skipped(field: str, title: str | None) -> None:
    assert ENGINE.analyze(chart(y_reverse=True, y_field=field, y_title=title)) == []


def test_conventional_terms_match_whole_words_only() -> None:
    # "ranked" and "displacement" contain "rank" and "place" but aren't those words.
    assert ENGINE.analyze(chart(y_reverse=True, y_field="displacement", y_title="Ranked"))


def test_pie_charts_are_skipped(pie_spec: ChartSpec) -> None:
    assert ENGINE.analyze(pie_spec) == []


# --- settings -------------------------------------------------------------------------


def test_strengths_and_terms_come_from_settings() -> None:
    engine = RuleEngine(
        [RULE], settings={RULE.id: {"y_strength": 0.3, "conventional_terms": ("deaths",)}}
    )
    assert engine.analyze(chart(y_reverse=True)) == []  # "deaths" is now conventional
    engine = RuleEngine([RULE], settings={RULE.id: InvertedAxisSettings(y_strength=0.3)})
    assert only_issue(engine, chart(y_reverse=True)).strength == pytest.approx(0.3)


def test_check_is_pure() -> None:
    spec = chart(y_reverse=True)
    before = spec.model_dump()
    first = inverted_axis.check(spec, RULE.defaults)
    assert inverted_axis.check(spec, RULE.defaults) == first
    assert spec.model_dump() == before


# --- fix ------------------------------------------------------------------------------


def test_fix_clears_reverse() -> None:
    spec = chart(y_reverse=True)
    fixed, applied = fix_one(ENGINE, spec, only_issue(ENGINE, spec))
    assert applied.description == "Flip the y-axis so up means more"
    assert [(c.path, c.before, c.after) for c in applied.changes] == [
        ("/layers/0/encoding/y/scale/reverse", True, False)
    ]
    assert fixed.provenance_of("/layers/0/encoding/y/scale/reverse").source is ValueSource.FIXED


def test_fix_sorts_a_descending_domain() -> None:
    spec = chart(y_domain=(100, 0))
    fixed, _ = fix_one(ENGINE, spec, only_issue(ENGINE, spec))
    y = fixed.layers[0].encoding.y
    assert y is not None
    assert y.scale.domain == (0, 100)


@pytest.mark.parametrize(
    "spec",
    [
        chart(y_reverse=True),
        chart(y_domain=(100, 0)),
        chart(x_reverse=True),
        chart(y_reverse=True, x_reverse=True),
        chart(y_reverse=True, mark=MarkType.LINE, y_domain=None),
    ],
)
def test_fix_then_reanalyze_is_clean(spec: ChartSpec) -> None:
    assert_round_trip(ENGINE, spec)


def test_fix_refuses_a_bogus_issue() -> None:
    spec = chart(y_reverse=True)
    issue = only_issue(ENGINE, spec)
    bogus = issue.model_copy(update={"evidence": {"layer": 3, "channel": "y"}})
    assert isinstance(ENGINE.fix(spec, bogus), NotFixable)


def test_vega_lite_round_trip_renders_the_corrected_axis() -> None:
    vl = {
        "data": {"values": [{"year": "2019", "n": 3}, {"year": "2020", "n": 5}]},
        "mark": "area",
        "encoding": {
            "x": {"field": "year", "type": "ordinal"},
            "y": {"field": "n", "type": "quantitative", "scale": {"reverse": True}},
        },
    }
    report = run_pipeline(parse_vega_lite(vl).spec, engine=ENGINE)
    assert [f.rule_id for f in report.fixes] == ["inverted-axis"]
    assert report.corrected is not None
    compiled: Any = to_vega_lite(report.corrected)
    y = compiled["layer"][0]["encoding"]["y"]
    assert "reverse" not in y.get("scale", {})


def test_rule_is_discovered_automatically() -> None:
    assert RULE in discover_rules()
