"""Dual axes with mismatched scales: misleading, honest, edge cases, and fix round-trips."""

from typing import Any, Literal

import pytest

from chartlint.adapters import parse_vega_lite, to_vega_lite
from chartlint.analysis import NotFixable, RuleEngine, discover_rules, run_pipeline
from chartlint.rules import dual_axis_mismatch
from chartlint.rules.dual_axis_mismatch import RULE
from chartlint.spec import (
    AppliedFix,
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
    ScaleType,
    Severity,
    Size,
    SourceKind,
    SpecMeta,
    ValueSource,
    replace_at,
)
from chartlint.testing import assert_round_trip, fix_one, only_issue

ENGINE = RuleEngine([RULE])


def _line(
    field: str,
    domain: tuple[float, float] | None,
    orient: Literal["left", "right"],
    scale_type: ScaleType | None,
) -> Layer:
    return Layer(
        mark=Mark(type=MarkType.LINE),
        encoding=Encoding(
            x=FieldEncoding(field="year", type=FieldType.TEMPORAL, axis=Axis(title="Year")),
            y=FieldEncoding(
                field=field,
                type=FieldType.QUANTITATIVE,
                scale=Scale(domain=domain, type=scale_type),
                axis=Axis(title=field.title(), orient=orient),
            ),
        ),
    )


def chart(
    left: tuple[float, float] | None = (0, 16),
    right: tuple[float, float] | None = (99, 104),
    *,
    independent: bool = True,
    right_scale: ScaleType | None = None,
    revenue: tuple[float | None, ...] = (10.0, 12.0, 15.0),
    headcount: tuple[float, ...] = (100.0, 101.0, 103.0),
) -> ChartSpec:
    return ChartSpec(
        data=Dataset(
            columns={
                "year": ("2020-01-01", "2021-01-01", "2022-01-01"),
                "revenue": revenue,
                "headcount": headcount,
            }
        ),
        layers=(
            _line("revenue", left, "left", None),
            _line("headcount", right, "right", right_scale),
        ),
        resolve=Resolve(y="independent" if independent else "shared"),
        size=Size(width=600, height=300),
        meta=SpecMeta(source=SourceKind.MANUAL),
    )


# --- misleading -----------------------------------------------------------------------


def test_one_axis_from_zero_one_zoomed_in() -> None:
    issue = only_issue(ENGINE, chart())
    assert issue.id == "dual-axis-mismatch:0:y"
    zoom = 5 / 104
    assert issue.evidence["zoom"] == pytest.approx(zoom, abs=1e-4)
    assert issue.evidence["other_zoom"] == 1
    assert issue.evidence["layer"] == 1  # the zoomed-in axis
    assert issue.strength == pytest.approx((1 - zoom - 0.2) / 0.8, abs=1e-3)
    assert issue.severity is Severity.HIGH
    assert "Headcount axis starts at 99" in issue.explanation
    assert "Revenue axis starts at zero" in issue.explanation
    assert [(r.kind, r.layer) for r in issue.regions] == [("axis", 0), ("axis", 1)]  # type: ignore[union-attr]


def test_both_zoomed_by_different_amounts() -> None:
    issue = only_issue(ENGINE, chart(left=(8, 16)))  # zoom 0.5 vs 0.048
    assert issue.evidence["other_zoom"] == pytest.approx(0.5)
    assert "shows 50% of its range" in issue.explanation


def test_negative_axes_are_measured_by_magnitude() -> None:
    spec = chart(
        left=(-16, 0), right=(-104, -99), revenue=(-10, -12, -15), headcount=(-100, -101, -103)
    )
    issue = only_issue(ENGINE, spec)
    assert "starts at -99" in issue.explanation


def test_strength_grows_with_the_mismatch() -> None:
    values = [
        next((i.strength for i in ENGINE.analyze(chart(right=(lo, 104)))), 0.0)
        for lo in (0, 20, 50, 80, 99)
    ]
    assert values == sorted(values)
    assert values[0] == 0.0


def test_low_confidence_domain_lowers_issue_confidence() -> None:
    estimated = FieldProvenance(source=ValueSource.ESTIMATED, confidence=0.5)
    meta = SpecMeta(
        source=SourceKind.IMAGE, provenance={"/layers/1/encoding/y/scale/domain": estimated}
    )
    assert only_issue(ENGINE, chart().model_copy(update={"meta": meta})).confidence == 0.5


def test_shared_fixture_is_flagged(dual_axis_spec: ChartSpec) -> None:
    assert only_issue(ENGINE, dual_axis_spec).evidence["layer"] == 1


# --- honest ---------------------------------------------------------------------------


def test_both_axes_from_zero_is_fine() -> None:
    assert ENGINE.analyze(chart(right=(0, 104))) == []


def test_similar_zoom_is_fine() -> None:
    assert ENGINE.analyze(chart(left=(9, 16), right=(60, 104))) == []  # 0.44 vs 0.42


def test_shared_axis_is_not_dual(bar_spec: ChartSpec) -> None:
    assert ENGINE.analyze(chart(independent=False)) == []
    assert ENGINE.analyze(bar_spec) == []


def test_unknown_or_log_domains_are_skipped() -> None:
    assert ENGINE.analyze(chart(right=None)) == []
    assert ENGINE.analyze(chart(right=(10, 1000), right_scale=ScaleType.LOG)) == []


# --- settings -------------------------------------------------------------------------


def test_threshold_comes_from_settings() -> None:
    engine = RuleEngine([RULE], settings={RULE.id: {"min_mismatch": 0.99}})
    assert engine.analyze(chart()) == []
    engine = RuleEngine([RULE], settings={RULE.id: {"min_mismatch": 0.0}})
    assert only_issue(engine, chart(left=(9, 16), right=(60, 104)))


def test_check_is_pure() -> None:
    spec = chart()
    before = spec.model_dump()
    first = dual_axis_mismatch.check(spec, RULE.defaults)
    assert dual_axis_mismatch.check(spec, RULE.defaults) == first
    assert spec.model_dump() == before


# --- fix ------------------------------------------------------------------------------


def _fix(spec: ChartSpec) -> tuple[ChartSpec, AppliedFix]:
    return fix_one(ENGINE, spec, only_issue(ENGINE, spec))


def _y_domains(spec: ChartSpec) -> list[tuple[float, float] | None]:
    return [layer.encoding.y.scale.domain for layer in spec.layers if layer.encoding.y]


def test_fix_indexes_both_series_on_one_shared_axis() -> None:
    fixed, applied = _fix(chart())
    assert applied.description == (
        "Index Revenue and Headcount to 100 at their first value and plot them on one shared y-axis"
    )
    assert [c.path for c in applied.changes] == ["/data", "/layers", "/resolve"]
    assert fixed.resolve == Resolve()
    assert fixed.data.columns == {
        "year": ("2020-01-01",) * 2 + ("2021-01-01",) * 2 + ("2022-01-01",) * 2,
        "series": ("Revenue", "Headcount") * 3,
        "index": (100.0, 100.0, 120.0, 101.0, 150.0, 103.0),
    }
    (layer,) = fixed.layers
    assert layer.mark.type is MarkType.LINE
    y, color = layer.encoding.y, layer.encoding.color
    assert y is not None
    assert color is not None
    assert (y.field, y.scale.domain, y.scale.zero) == ("index", (100, 150), False)
    assert y.axis is not None
    assert y.axis.title == "Index (first value = 100)"
    assert (color.field, color.scale.categories) == ("series", ("Revenue", "Headcount"))
    assert color.legend == Legend(title="Series (indexed)")
    assert fixed.layers[0].encoding.x == chart().layers[0].encoding.x


def test_aggregated_series_are_indexed_from_their_drawn_values() -> None:
    # The dataset holds one row per drawn mark, so an aggregate needs no special case.
    spec = replace_at(chart(), "/layers/1/encoding/y/aggregate", "sum")[0]
    fixed, applied = _fix(spec)
    assert applied.description.startswith("Index Revenue and Headcount")
    assert fixed.data.columns["index"] == (100.0, 100.0, 120.0, 101.0, 150.0, 103.0)
    y = fixed.layers[0].encoding.y
    assert y is not None
    assert y.aggregate is None  # already-drawn values aren't aggregated again


def test_index_uses_the_first_value_in_x_order_not_row_order() -> None:
    spec = chart().model_copy(
        update={
            "data": Dataset(
                columns={
                    "year": ("2022-01-01", "2020-01-01", "2021-01-01"),
                    "revenue": (15.0, 10.0, 12.0),
                    "headcount": (103.0, 100.0, 101.0),
                }
            )
        }
    )
    fixed, _ = _fix(spec)
    assert fixed.data.columns["index"][:2] == (150.0, 103.0)  # row order is kept


def test_index_skips_missing_first_values() -> None:
    fixed, _ = _fix(chart(revenue=(None, 10.0, 15.0)))
    assert fixed.data.columns["index"] == (None, 100.0, 100.0, 101.0, 150.0, 103.0)


def test_duplicate_series_names_fall_back_to_field_names() -> None:
    spec = replace_at(chart(), "/layers/1/encoding/y/axis/title", "Revenue")[0]
    _, applied = _fix(spec)
    assert "Revenue (revenue) and Revenue (headcount)" in applied.description


# --- fix: fallback to zero ------------------------------------------------------------


def test_zero_first_value_falls_back_to_zero_based_axes() -> None:
    fixed, applied = _fix(chart(revenue=(0.0, 12.0, 15.0)))
    assert applied.description == (
        "Start both y-axes at zero (indexing isn't possible: Revenue starts at 0, and "
        "indexing needs a positive first value)"
    )
    assert fixed.resolve.y == "independent"
    assert _y_domains(fixed) == [(0, 16), (0, 104)]


def test_series_that_crosses_zero_falls_back() -> None:
    _, applied = _fix(chart(left=(-16, 16), revenue=(5.0, -3.0, 15.0)))
    assert applied.description.endswith("(indexing isn't possible: Revenue crosses zero)")


def test_negative_series_falls_back() -> None:
    spec = chart(
        left=(-16, 0), right=(-104, -99), revenue=(-10, -12, -15), headcount=(-100, -101, -103)
    )
    fixed, applied = _fix(spec)
    assert "Revenue starts at -10" in applied.description
    assert _y_domains(fixed) == [(-16, 0), (-104, 0)]


def _sampled() -> ChartSpec:
    spec = chart()
    data = Dataset.from_columns(
        {
            "year": ["2020-01-01", "2020-06-01", "2021-01-01", "2022-01-01"],
            "revenue": [10.0, 11.0, 12.0, 15.0],
            "headcount": [100.0, 100.5, 101.0, 103.0],
        },
        max_rows=3,
    )
    return ChartSpec.model_validate({**spec.model_dump(), "data": data.model_dump()})


@pytest.mark.parametrize(
    ("spec", "reason"),
    [
        (_sampled(), "the chart shows a sample of a larger dataset"),
        (
            replace_at(
                chart(),
                "/layers/0/encoding/color",
                FieldEncoding(field="year", type=FieldType.NOMINAL),
            )[0],
            "a layer splits its series by color",
        ),
        (
            replace_at(chart(), "/layers/1/encoding/x/field", "revenue")[0],
            "the series don't share one x field",
        ),
    ],
)
def test_unindexable_charts_fall_back(spec: ChartSpec, reason: str) -> None:
    fixed, applied = _fix(spec)
    assert applied.description.startswith("Start both y-axes at zero")
    assert reason in applied.description
    assert fixed.resolve.y == "independent"


def test_fix_extends_a_clipped_axis_to_the_data() -> None:
    fixed, _ = _fix(chart(right=(99, 102), revenue=(0.0, 12.0, 15.0)))  # headcount reaches 103
    assert _y_domains(fixed)[1] == (0, 103)


@pytest.mark.parametrize(
    "spec",
    [
        chart(),
        chart(left=(8, 16)),
        chart(right=(104, 99)),
        chart(revenue=(0.0, 12.0, 15.0)),
        chart(revenue=(0.0, 12.0, 15.0), right=(104, 99)),  # descending stays descending
        chart(
            left=(-16, 0), right=(-104, -99), revenue=(-10, -12, -15), headcount=(-100, -101, -103)
        ),
        _sampled(),
    ],
)
def test_fix_then_reanalyze_is_clean(spec: ChartSpec) -> None:
    assert_round_trip(ENGINE, spec)


def test_fix_refuses_a_stale_issue() -> None:
    issue = only_issue(ENGINE, chart())
    assert isinstance(ENGINE.fix(chart(independent=False), issue), NotFixable)


def test_vega_lite_dual_axis_round_trip() -> None:
    vl = {
        "data": {
            "values": [
                {"year": "2020-01-01", "revenue": 10, "headcount": 100},
                {"year": "2021-01-01", "revenue": 12, "headcount": 101},
            ]
        },
        "encoding": {"x": {"field": "year", "type": "temporal"}},
        "layer": [
            {"mark": "line", "encoding": {"y": {"field": "revenue", "type": "quantitative"}}},
            {
                "mark": "line",
                "encoding": {
                    "y": {"field": "headcount", "type": "quantitative", "scale": {"zero": False}}
                },
            },
        ],
        "resolve": {"scale": {"y": "independent"}},
    }
    report = run_pipeline(parse_vega_lite(vl).spec, engine=ENGINE)
    assert [f.rule_id for f in report.fixes] == ["dual-axis-mismatch"]
    assert report.corrected is not None
    compiled: Any = to_vega_lite(report.corrected)
    assert "resolve" not in compiled
    (layer,) = compiled["layer"]
    assert layer["encoding"]["color"]["field"] == "series"
    assert layer["encoding"]["y"]["scale"] == {"domain": [100, 120], "zero": False}
    assert layer["encoding"]["y"]["axis"]["title"] == "Index (first value = 100)"
    assert layer["encoding"]["color"]["legend"] == {"title": "Series (indexed)"}
    assert ENGINE.analyze(parse_vega_lite(compiled).spec) == []


def test_rule_is_discovered_automatically() -> None:
    assert RULE in discover_rules()
