"""Missing axis labels: misleading cases, honest cases, edge cases, and fix round-trips."""

from typing import Any

import pytest

from chartlint.adapters import parse_vega_lite, to_vega_lite
from chartlint.analysis import NotFixable, RuleEngine, discover_rules, run_pipeline
from chartlint.rules import missing_axis_labels
from chartlint.rules.missing_axis_labels import RULE
from chartlint.spec import (
    Axis,
    ChartSpec,
    Dataset,
    Encoding,
    FieldEncoding,
    FieldProvenance,
    FieldType,
    Layer,
    Legend,
    Mark,
    MarkType,
    Resolve,
    Scale,
    Severity,
    Size,
    SourceKind,
    SpecMeta,
    ValueSource,
    replace_at,
)
from chartlint.testing import assert_round_trip, fix_one, only_issue

ENGINE = RuleEngine([RULE])


def chart(
    *,
    y_axis: Axis | None = None,
    x_axis: Axis | None = None,
    y_domain: tuple[float, float] | None = (0, 100),
    x_type: FieldType = FieldType.NOMINAL,
    color_by_x: bool = False,
    mark: MarkType = MarkType.LINE,
    provenance: dict[str, FieldProvenance] | None = None,
) -> ChartSpec:
    x = FieldEncoding(field="cat", type=x_type, axis=x_axis or Axis(title="Category"))
    return ChartSpec(
        data=Dataset(columns={"cat": ("a", "b", "c"), "sales": (96.0, 97.0, 99.0)}),
        layers=(
            Layer(
                mark=Mark(type=mark),
                encoding=Encoding(
                    x=x,
                    y=FieldEncoding(
                        field="sales",
                        type=FieldType.QUANTITATIVE,
                        scale=Scale(domain=y_domain),
                        axis=y_axis or Axis(title="Sales ($M)"),
                    ),
                    color=FieldEncoding(field="cat", type=FieldType.NOMINAL)
                    if color_by_x
                    else None,
                ),
            ),
        ),
        size=Size(width=400, height=300),
        meta=SpecMeta(source=SourceKind.MANUAL, provenance=provenance or {}),
    )


HIDDEN = Axis(title=None, labels=False, ticks=False)  # what `axis: null` becomes


# --- misleading -----------------------------------------------------------------------


def test_hidden_value_labels() -> None:
    issue = only_issue(ENGINE, chart(y_axis=Axis(title="Sales", labels=False)))
    assert issue.id == "missing-axis-labels:0:y"
    assert issue.strength == pytest.approx(0.6)
    assert issue.title == "The y-axis has no tick labels"
    assert issue.evidence == {
        "layer": 0,
        "channel": "y",
        "labels_hidden": True,
        "baseline_hidden": False,
        "title_missing": False,
    }
    assert [r.kind for r in issue.regions] == ["axis"]


def test_hidden_labels_on_a_non_zero_axis_hide_the_baseline() -> None:
    issue = only_issue(ENGINE, chart(y_axis=Axis(title="Sales", labels=False), y_domain=(95, 100)))
    assert issue.evidence["baseline_hidden"] is True
    assert issue.strength == pytest.approx(0.85)
    assert issue.severity is Severity.HIGH
    assert "doesn't start at zero" in issue.explanation


def test_missing_title_on_a_value_axis() -> None:
    issue = only_issue(ENGINE, chart(y_axis=Axis(title=None)))
    assert issue.title == "The y-axis has no title"
    assert issue.strength == pytest.approx(0.3)
    assert issue.severity is Severity.LOW


def test_fully_hidden_axis_combines_both_parts() -> None:
    issue = only_issue(ENGINE, chart(y_axis=HIDDEN, y_domain=(95, 100)))
    assert issue.title == "The y-axis has no labels or title"
    assert issue.strength == pytest.approx(1 - (1 - 0.85) * (1 - 0.3))


def test_hidden_category_labels() -> None:
    issue = only_issue(ENGINE, chart(x_axis=Axis(title="Cat", labels=False)))
    assert issue.id == "missing-axis-labels:0:x"
    assert issue.strength == pytest.approx(0.5)
    assert "which mark is which" in issue.explanation


def test_low_confidence_axis_lowers_issue_confidence() -> None:
    prov = {
        "/layers/0/encoding/y/axis": FieldProvenance(source=ValueSource.ESTIMATED, confidence=0.7)
    }
    assert only_issue(ENGINE, chart(y_axis=HIDDEN, provenance=prov)).confidence == 0.7


def test_each_independent_axis_is_checked(dual_axis_spec: ChartSpec) -> None:
    def hide(layer: Layer) -> Layer:
        y = layer.encoding.y
        assert y is not None
        encoding = layer.encoding.model_copy(update={"y": y.model_copy(update={"axis": HIDDEN})})
        return layer.model_copy(update={"encoding": encoding})

    spec = dual_axis_spec.model_copy(update={"layers": tuple(map(hide, dual_axis_spec.layers))})
    ids = [i.id for i in ENGINE.analyze(spec)]
    assert sorted(ids) == ["missing-axis-labels:0:y", "missing-axis-labels:1:y"]
    shared = spec.model_copy(update={"resolve": Resolve()})
    assert [i.id for i in ENGINE.analyze(shared)] == ["missing-axis-labels:0:y"]


# --- honest ---------------------------------------------------------------------------


def test_labelled_axes_have_no_issue(bar_spec: ChartSpec, dual_axis_spec: ChartSpec) -> None:
    assert ENGINE.analyze(chart()) == []
    assert ENGINE.analyze(bar_spec) == []
    assert ENGINE.analyze(dual_axis_spec) == []


def test_default_axis_is_not_flagged() -> None:
    spec = chart()
    y = spec.layers[0].encoding.y
    assert y is not None
    bare = spec.model_copy(
        update={
            "layers": (
                spec.layers[0].model_copy(
                    update={
                        "encoding": spec.layers[0].encoding.model_copy(
                            update={"y": y.model_copy(update={"axis": None})}
                        )
                    }
                ),
            )
        }
    )
    assert ENGINE.analyze(bare) == []


def test_untitled_category_and_time_axes_are_fine() -> None:
    assert ENGINE.analyze(chart(x_axis=Axis(title=None))) == []
    assert ENGINE.analyze(chart(x_axis=Axis(title=None), x_type=FieldType.TEMPORAL)) == []


def test_legend_can_stand_in_for_category_labels() -> None:
    assert ENGINE.analyze(chart(x_axis=Axis(title="Cat", labels=False), color_by_x=True)) == []


def test_a_hidden_legend_cannot_stand_in() -> None:
    spec = chart(x_axis=Axis(title="Cat", labels=False), color_by_x=True)
    hidden = replace_at(spec, "/layers/0/encoding/color/legend", Legend(visible=False))[0]
    assert only_issue(ENGINE, hidden)


def test_pie_charts_have_no_axes(pie_spec: ChartSpec) -> None:
    assert ENGINE.analyze(pie_spec) == []


# --- settings -------------------------------------------------------------------------


def test_strengths_come_from_settings() -> None:
    engine = RuleEngine([RULE], settings={RULE.id: {"missing_title_strength": 0.1}})
    assert only_issue(engine, chart(y_axis=Axis(title=None))).strength == pytest.approx(0.1)
    engine = RuleEngine([RULE], settings={RULE.id: {"missing_title_strength": 0.0}})
    assert only_issue(engine, chart(y_axis=Axis(title=None))).strength == 0.0


def test_check_is_pure() -> None:
    spec = chart(y_axis=HIDDEN)
    before = spec.model_dump()
    first = missing_axis_labels.check(spec, RULE.defaults)
    assert missing_axis_labels.check(spec, RULE.defaults) == first
    assert spec.model_dump() == before


# --- fix ------------------------------------------------------------------------------


def test_fix_shows_labels_and_titles_with_the_field_name() -> None:
    spec = chart(y_axis=HIDDEN)
    fixed, applied = fix_one(ENGINE, spec, only_issue(ENGINE, spec))
    assert applied.description == "Give the y-axis tick labels and a title"
    assert [(c.path, c.after) for c in applied.changes] == [
        ("/layers/0/encoding/y/axis/labels", True),
        ("/layers/0/encoding/y/axis/ticks", True),
        ("/layers/0/encoding/y/axis/title", "sales"),
    ]
    assert fixed.provenance_of("/layers/0/encoding/y/axis/title").source is ValueSource.FIXED


@pytest.mark.parametrize(
    "spec",
    [
        chart(y_axis=HIDDEN),
        chart(y_axis=HIDDEN, y_domain=(95, 100)),
        chart(y_axis=Axis(title=" ")),
        chart(x_axis=Axis(title="Cat", labels=False)),
        chart(y_axis=HIDDEN, x_axis=Axis(labels=False)),
    ],
)
def test_fix_then_reanalyze_is_clean(spec: ChartSpec) -> None:
    assert_round_trip(ENGINE, spec)


def test_fix_refuses_a_bogus_issue() -> None:
    spec = chart(y_axis=HIDDEN)
    issue = only_issue(ENGINE, spec)
    assert isinstance(ENGINE.fix(chart(), issue), NotFixable)  # already labelled
    bogus = issue.model_copy(update={"evidence": {"layer": 0, "channel": "theta"}})
    assert isinstance(ENGINE.fix(spec, bogus), NotFixable)


def test_vega_lite_axis_null_is_flagged_and_fixed() -> None:
    vl = {
        "data": {"values": [{"q": "Q1", "v": 96}, {"q": "Q2", "v": 99}]},
        "mark": "line",
        "encoding": {
            "x": {"field": "q", "type": "ordinal"},
            "y": {"field": "v", "type": "quantitative", "axis": None, "scale": {"zero": False}},
        },
    }
    report = run_pipeline(parse_vega_lite(vl).spec, engine=ENGINE)
    [issue] = report.issues
    assert issue.evidence["baseline_hidden"] is True
    assert report.corrected is not None
    compiled: Any = to_vega_lite(report.corrected)
    axis = compiled["layer"][0]["encoding"]["y"]["axis"]
    assert (axis["labels"], axis["ticks"], axis["title"]) == (True, True, "v")


def test_rule_is_discovered_automatically() -> None:
    assert RULE in discover_rules()
