"""Truncated x-axis on horizontal bars: misleading, honest, edge cases, and round-trips.

The measurement itself is shared with the y-axis rule and tested in depth there. These
tests cover what's specific to horizontal bars: orientation, the x channel, and the fix.
"""

from collections.abc import Sequence
from typing import Any

import pytest

from chartlint.adapters import parse_vega_lite, to_vega_lite
from chartlint.analysis import NotFixable, RuleEngine, discover_rules, run_pipeline
from chartlint.rules import truncated_x_axis, truncated_y_axis
from chartlint.rules.truncated_x_axis import RULE
from chartlint.spec import (
    Axis,
    ChartSpec,
    Dataset,
    Encoding,
    FieldEncoding,
    FieldType,
    Layer,
    Mark,
    MarkType,
    Scale,
    ScaleType,
    Severity,
    Size,
    SourceKind,
    SpecMeta,
)
from chartlint.testing import assert_round_trip, fix_one, only_issue

ENGINE = RuleEngine([RULE])
BOTH = RuleEngine([RULE, truncated_y_axis.RULE])


def hbar(
    values: Sequence[float] = (96, 97.5, 99),
    domain: tuple[float, float] | None = (95, 100),
    *,
    y_type: FieldType = FieldType.NOMINAL,
    mark: MarkType = MarkType.BAR,
    scale_type: ScaleType | None = None,
) -> ChartSpec:
    cats: tuple[Any, ...] = tuple(f"c{i}" for i in range(len(values)))
    if y_type is FieldType.QUANTITATIVE:
        cats = tuple(float(i) for i in range(len(values)))
    return ChartSpec(
        data=Dataset(columns={"cat": cats, "v": tuple(values)}),
        layers=(
            Layer(
                mark=Mark(type=mark),
                encoding=Encoding(
                    x=FieldEncoding(
                        field="v",
                        type=FieldType.QUANTITATIVE,
                        scale=Scale(domain=domain, type=scale_type),
                        axis=Axis(title="Value"),
                    ),
                    y=FieldEncoding(field="cat", type=y_type, axis=Axis(title="Cat")),
                ),
            ),
        ),
        size=Size(width=400, height=300),
        meta=SpecMeta(source=SourceKind.MANUAL),
    )


# --- misleading -----------------------------------------------------------------------


def test_truncated_horizontal_bars() -> None:
    issue = only_issue(ENGINE, hbar())
    assert issue.id == "truncated-x-axis:0:x"
    assert issue.strength == pytest.approx(95 / 99)
    assert issue.severity is Severity.HIGH
    assert issue.title == "Horizontal bar chart x-axis doesn't start at zero"
    assert "The x-axis starts at 95 instead of 0" in issue.explanation
    assert [(r.kind, r.channel) for r in issue.regions] == [("axis", "x"), ("data_range", "x")]  # type: ignore[union-attr]


def test_ordinal_categories_are_horizontal_too() -> None:
    assert only_issue(ENGINE, hbar(y_type=FieldType.ORDINAL))


def test_all_negative_bars_must_reach_zero() -> None:
    issue = only_issue(ENGINE, hbar((-99, -96), (-100, -95)))
    assert issue.evidence["baseline"] == -95


# --- honest ---------------------------------------------------------------------------


def test_zero_based_horizontal_bars_are_fine() -> None:
    assert ENGINE.analyze(hbar(domain=(0, 100))) == []


def test_vertical_bars_belong_to_the_y_rule(bar_spec: ChartSpec) -> None:
    assert ENGINE.analyze(bar_spec) == []  # vertical: x is categorical
    both_quantitative = hbar(y_type=FieldType.QUANTITATIVE)
    assert ENGINE.analyze(both_quantitative) == []  # Vega-Lite draws these vertically


def test_horizontal_bars_are_not_judged_by_the_y_rule() -> None:
    assert [i.rule_id for i in BOTH.analyze(hbar())] == ["truncated-x-axis"]


@pytest.mark.parametrize(
    "spec",
    [
        hbar(mark=MarkType.POINT),  # dots encode position, not length
        hbar(mark=MarkType.LINE),
        hbar(scale_type=ScaleType.LOG),
        hbar(domain=None),
    ],
)
def test_non_length_marks_and_unknowable_domains_are_skipped(spec: ChartSpec) -> None:
    assert ENGINE.analyze(spec) == []


def test_check_is_pure() -> None:
    spec = hbar()
    before = spec.model_dump()
    first = truncated_x_axis.check(spec, RULE.defaults)
    assert truncated_x_axis.check(spec, RULE.defaults) == first
    assert spec.model_dump() == before


# --- fix ------------------------------------------------------------------------------


def test_fix_starts_the_x_axis_at_zero() -> None:
    spec = hbar()
    fixed, applied = fix_one(ENGINE, spec, only_issue(ENGINE, spec))
    assert applied.description == "Start the x-axis at 0"
    assert [(c.path, c.after) for c in applied.changes] == [
        ("/layers/0/encoding/x/scale/domain", [0.0, 100.0]),
        ("/layers/0/encoding/x/scale/zero", True),
    ]
    x = fixed.layers[0].encoding.x
    assert x is not None
    assert x.scale.domain == (0, 100)


@pytest.mark.parametrize(
    "spec",
    [hbar(), hbar((-99, -96), (-100, -95)), hbar(domain=(100, 95)), hbar((10, 20), (50, 100))],
)
def test_fix_then_reanalyze_is_clean(spec: ChartSpec) -> None:
    assert_round_trip(ENGINE, spec)


def test_fix_refuses_a_stale_issue() -> None:
    issue = only_issue(ENGINE, hbar())
    assert isinstance(ENGINE.fix(hbar(domain=(0, 100)), issue), NotFixable)


def test_vega_lite_horizontal_bars_round_trip() -> None:
    vl = {
        "data": {"values": [{"team": "A", "score": 96}, {"team": "B", "score": 99}]},
        "mark": "bar",
        "encoding": {
            "y": {"field": "team", "type": "nominal"},
            "x": {"field": "score", "type": "quantitative", "scale": {"domain": [95, 100]}},
        },
    }
    report = run_pipeline(parse_vega_lite(vl).spec, engine=BOTH)
    assert [f.rule_id for f in report.fixes] == ["truncated-x-axis"]
    assert report.corrected is not None
    compiled: Any = to_vega_lite(report.corrected)
    assert compiled["layer"][0]["encoding"]["x"]["scale"]["domain"] == [0, 100]
    assert BOTH.analyze(parse_vega_lite(compiled).spec) == []


def test_rule_is_discovered_automatically() -> None:
    assert RULE in discover_rules()
