"""Dual axes with mismatched scales: misleading, honest, edge cases, and fix round-trips."""

from typing import Any, Literal

import pytest

from chartlint.adapters import parse_vega_lite, to_vega_lite
from chartlint.analysis import NotFixable, RuleEngine, discover_rules, run_pipeline
from chartlint.rules import dual_axis_mismatch
from chartlint.rules.dual_axis_mismatch import RULE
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
    Resolve,
    Scale,
    ScaleType,
    Severity,
    Size,
    SourceKind,
    SpecMeta,
    ValueSource,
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
    revenue: tuple[float, ...] = (10.0, 12.0, 15.0),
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


def test_fix_starts_every_axis_at_zero() -> None:
    spec = chart(left=(8, 16))
    fixed, applied = fix_one(ENGINE, spec, only_issue(ENGINE, spec))
    assert applied.description == "Start both y-axes at zero"
    domains = [layer.encoding.y.scale.domain for layer in fixed.layers if layer.encoding.y]
    assert domains == [(0, 16), (0, 104)]
    assert {c.path for c in applied.changes} == {
        "/layers/0/encoding/y/scale/domain",
        "/layers/0/encoding/y/scale/zero",
        "/layers/1/encoding/y/scale/domain",
        "/layers/1/encoding/y/scale/zero",
    }


def test_fix_extends_a_clipped_axis_to_the_data() -> None:
    spec = chart(right=(99, 102))  # headcount reaches 103
    fixed, _ = fix_one(ENGINE, spec, only_issue(ENGINE, spec))
    y = fixed.layers[1].encoding.y
    assert y is not None
    assert y.scale.domain == (0, 103)


@pytest.mark.parametrize(
    "spec",
    [
        chart(),
        chart(left=(8, 16)),
        chart(right=(104, 99)),  # descending stays descending
        chart(
            left=(-16, 0), right=(-104, -99), revenue=(-10, -12, -15), headcount=(-100, -101, -103)
        ),
    ],
)
def test_fix_then_reanalyze_is_clean(spec: ChartSpec) -> None:
    assert_round_trip(ENGINE, spec)


def test_fix_refuses_when_axes_already_start_at_zero() -> None:
    issue = only_issue(ENGINE, chart())
    assert isinstance(ENGINE.fix(chart(right=(0, 104)), issue), NotFixable)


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
    assert compiled["resolve"] == {"scale": {"y": "independent"}}
    assert compiled["layer"][1]["encoding"]["y"]["scale"]["zero"] is True
    assert ENGINE.analyze(parse_vega_lite(compiled).spec) == []


def test_rule_is_discovered_automatically() -> None:
    assert RULE in discover_rules()
