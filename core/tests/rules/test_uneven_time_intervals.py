"""Uneven or out-of-order time axis: misleading, honest, edge cases, and fix round-trips."""

import math
from collections.abc import Sequence
from typing import Any

import pytest
from pydantic import ValidationError

from chartlint.adapters import parse_vega_lite, to_vega_lite
from chartlint.analysis import NotFixable, RuleEngine, discover_rules, run_pipeline
from chartlint.rules import uneven_time_intervals
from chartlint.rules.uneven_time_intervals import RULE, UnevenTimeIntervalsSettings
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
    ScaleType,
    Severity,
    Size,
    SourceKind,
    SpecMeta,
    ValueSource,
)
from chartlint.testing import assert_round_trip, fix_one, only_issue

ENGINE = RuleEngine([RULE])
UNEVEN = ("2000-01-01", "2010-01-01", "2020-01-01", "2021-01-01", "2022-01-01")
YEARLY = ("2019-01-01", "2020-01-01", "2021-01-01", "2022-01-01")
MONTHLY = ("2021-01-01", "2021-02-01", "2021-03-01", "2021-04-01")


YEARS = (2010, 2015, 2020, 2021)


def chart(
    dates: Sequence[str | int | float] = UNEVEN,
    *,
    x_type: FieldType = FieldType.ORDINAL,
    scale_type: ScaleType | None = None,
    categories: tuple[str, ...] | None = None,
    mark: MarkType = MarkType.LINE,
    provenance: dict[str, FieldProvenance] | None = None,
) -> ChartSpec:
    return ChartSpec(
        data=Dataset(columns={"t": tuple(dates), "v": tuple(float(i) for i in range(len(dates)))}),
        layers=(
            Layer(
                mark=Mark(type=mark),
                encoding=Encoding(
                    x=FieldEncoding(
                        field="t",
                        type=x_type,
                        scale=Scale(type=scale_type, categories=categories),
                        axis=Axis(title="Year"),
                    ),
                    y=FieldEncoding(field="v", type=FieldType.QUANTITATIVE, axis=Axis(title="V")),
                ),
            ),
        ),
        size=Size(width=400, height=300),
        meta=SpecMeta(source=SourceKind.MANUAL, provenance=provenance or {}),
    )


# --- misleading -----------------------------------------------------------------------


def test_uneven_gaps_on_an_ordinal_axis() -> None:
    issue = only_issue(ENGINE, chart())
    assert issue.id == "uneven-time-intervals:0:x"
    assert issue.title == "Uneven time gaps are drawn evenly spaced"
    assert issue.evidence["irregularity"] == pytest.approx(3653 / 365, abs=1e-3)
    assert issue.evidence["out_of_order"] is False
    assert issue.strength == 1.0  # ten-year vs one-year gaps
    assert issue.severity is Severity.HIGH
    assert "from 1 year to 10 years" in issue.explanation
    assert [r.kind for r in issue.regions] == ["axis"]


def test_nominal_and_band_scaled_time_axes_are_checked_too() -> None:
    assert only_issue(ENGINE, chart(x_type=FieldType.NOMINAL))
    assert only_issue(ENGINE, chart(x_type=FieldType.TEMPORAL, scale_type=ScaleType.BAND))
    assert only_issue(ENGINE, chart(mark=MarkType.BAR))


def test_out_of_order_categories() -> None:
    order = ("2021-01-01", "2019-01-01", "2020-01-01", "2022-01-01")
    issue = only_issue(ENGINE, chart(YEARLY, categories=order))
    assert issue.title == "The time axis is out of order"
    assert issue.strength == pytest.approx(0.8)
    assert "2021-01-01 comes before 2019-01-01" in issue.explanation


def test_both_problems_combine() -> None:
    issue = only_issue(ENGINE, chart(categories=tuple(reversed(UNEVEN))))
    assert issue.title == "The time axis is unevenly spaced and out of order"
    assert issue.strength == 1.0


def test_strength_grows_with_irregularity() -> None:
    def dates(big_gap_years: int) -> list[str]:
        return ["2000-01-01", f"{2000 + big_gap_years}-01-01", f"{2001 + big_gap_years}-01-01"]

    values = [
        next((i.strength for i in ENGINE.analyze(chart(dates(g)))), 0.0) for g in (1, 2, 3, 5)
    ]
    assert values == sorted(values)
    assert values[0] == 0.0
    assert values[1] == pytest.approx(math.log(2 / 1.25) / math.log(4 / 1.25), abs=0.01)
    assert values[-1] == 1.0


@pytest.mark.parametrize(
    ("days", "text"),
    [(365, "1 year"), (3653, "10 years"), (45, "1.5 months"), (14, "2 weeks"), (1, "1 day")],
)
def test_durations_read_naturally(days: float, text: str) -> None:
    assert uneven_time_intervals._duration(days * 86_400_000) == text
    assert uneven_time_intervals._duration(6 * 3_600_000) == "6 hours"


def test_low_confidence_dates_lower_issue_confidence() -> None:
    prov = {"/data/columns/t": FieldProvenance(source=ValueSource.ESTIMATED, confidence=0.6)}
    assert only_issue(ENGINE, chart(provenance=prov)).confidence == 0.6


# --- honest ---------------------------------------------------------------------------


@pytest.mark.parametrize("dates", [YEARLY, MONTHLY, ("2020-01-01",)])
def test_even_dates_have_no_issue(dates: tuple[str, ...]) -> None:
    assert ENGINE.analyze(chart(dates)) == []


def test_continuous_time_scale_is_honest_however_uneven() -> None:
    assert ENGINE.analyze(chart(x_type=FieldType.TEMPORAL)) == []


def test_non_date_categories_are_skipped(bar_spec: ChartSpec) -> None:
    assert ENGINE.analyze(bar_spec) == []
    assert ENGINE.analyze(chart(("Q1", "Q2", "Q4"))) == []


def test_partly_dated_categories_are_not_judged_for_order() -> None:
    assert ENGINE.analyze(chart(YEARLY, categories=("2021-01-01", "later", "2019-01-01"))) == []


def test_pie_charts_are_skipped(pie_spec: ChartSpec) -> None:
    assert ENGINE.analyze(pie_spec) == []


# --- settings -------------------------------------------------------------------------


def test_thresholds_come_from_settings() -> None:
    engine = RuleEngine(
        [RULE], settings={RULE.id: {"gap_tolerance": 10.0, "irregularity_for_max_strength": 20}}
    )
    assert engine.analyze(chart()) == []
    engine = RuleEngine([RULE], settings={RULE.id: {"gap_tolerance": 0.0}})
    assert engine.analyze(chart(MONTHLY))  # 31 vs 28 days now counts


def test_settings_reject_an_unreachable_maximum() -> None:
    with pytest.raises(ValidationError, match="irregularity_for_max_strength"):
        UnevenTimeIntervalsSettings(gap_tolerance=1.0, irregularity_for_max_strength=2.0)


def test_check_is_pure() -> None:
    spec = chart()
    before = spec.model_dump()
    first = uneven_time_intervals.check(spec, RULE.defaults)
    assert uneven_time_intervals.check(spec, RULE.defaults) == first
    assert spec.model_dump() == before


# --- fix ------------------------------------------------------------------------------


def test_fix_switches_to_a_time_scale() -> None:
    spec = chart(x_type=FieldType.ORDINAL, scale_type=ScaleType.POINT, categories=UNEVEN)
    fixed, applied = fix_one(ENGINE, spec, only_issue(ENGINE, spec))
    assert applied.description == "Space the dates by their real distance (a time scale)"
    assert [c.path for c in applied.changes] == [
        "/layers/0/encoding/x/type",
        "/layers/0/encoding/x/scale/type",
        "/layers/0/encoding/x/scale/categories",
    ]
    x = fixed.layers[0].encoding.x
    assert x is not None
    assert (x.type, x.scale.type, x.scale.categories) == (FieldType.TEMPORAL, None, None)


def test_fix_sorts_evenly_spaced_dates() -> None:
    spec = chart(YEARLY, categories=("2021-01-01", "2019-01-01", "2020-01-01", "2022-01-01"))
    fixed, applied = fix_one(ENGINE, spec, only_issue(ENGINE, spec))
    assert applied.description == "Put the dates in chronological order"
    x = fixed.layers[0].encoding.x
    assert x is not None
    assert x.scale.categories == YEARLY
    assert x.type is FieldType.ORDINAL  # spacing was fine, so the scale stays


@pytest.mark.parametrize(
    "spec",
    [
        chart(),
        chart(x_type=FieldType.NOMINAL, mark=MarkType.BAR),
        chart(x_type=FieldType.TEMPORAL, scale_type=ScaleType.BAND),
        chart(YEARLY, categories=tuple(reversed(YEARLY))),
        chart(categories=tuple(reversed(UNEVEN))),
    ],
)
def test_fix_then_reanalyze_is_clean(spec: ChartSpec) -> None:
    assert_round_trip(ENGINE, spec)


def test_fix_refuses_a_bogus_issue() -> None:
    issue = only_issue(ENGINE, chart())
    assert isinstance(ENGINE.fix(chart(x_type=FieldType.TEMPORAL), issue), NotFixable)
    bogus = issue.model_copy(update={"evidence": {"layer": 2}})
    assert isinstance(ENGINE.fix(chart(), bogus), NotFixable)


def test_vega_lite_round_trip_renders_a_time_axis() -> None:
    vl = {
        "data": {"values": [{"t": d, "v": i} for i, d in enumerate(UNEVEN)]},
        "mark": "line",
        "encoding": {
            "x": {"field": "t", "type": "ordinal"},
            "y": {"field": "v", "type": "quantitative"},
        },
    }
    report = run_pipeline(parse_vega_lite(vl).spec, engine=ENGINE)
    assert report.corrected is not None
    compiled: Any = to_vega_lite(report.corrected)
    assert compiled["layer"][0]["encoding"]["x"]["type"] == "temporal"
    assert ENGINE.analyze(parse_vega_lite(compiled).spec) == []


# --- whole-number years ---------------------------------------------------------------


def test_numeric_years_with_uneven_gaps() -> None:
    issue = only_issue(ENGINE, chart(YEARS))
    assert issue.evidence["time_kind"] == "years"
    assert issue.evidence["min_gap_days"] == 365.25
    assert issue.evidence["max_gap_days"] == 5 * 365.25
    assert issue.evidence["irregularity"] == 5
    assert "range from 1 year to 5 years" in issue.explanation


def test_evenly_spaced_years_are_fine() -> None:
    assert ENGINE.analyze(chart((2019, 2020, 2021, 2022))) == []


@pytest.mark.parametrize(
    "values",
    [
        (1, 2, 5, 6),  # whole numbers, but not years
        (2010.5, 2015, 2020, 2021),  # not whole numbers
        (2010, 2015, 2020, 2300),  # past max_year
    ],
)
def test_numbers_that_arent_years_are_skipped(values: tuple[float, ...]) -> None:
    assert ENGINE.analyze(chart(values)) == []


def test_year_range_comes_from_settings() -> None:
    engine = RuleEngine([RULE], settings={RULE.id: {"min_year": 0, "max_year": 10}})
    assert only_issue(engine, chart((1, 2, 5, 6))).evidence["time_kind"] == "years"
    assert engine.analyze(chart(YEARS)) == []


def test_settings_reject_an_empty_year_range() -> None:
    with pytest.raises(ValidationError, match="min_year"):
        UnevenTimeIntervalsSettings(min_year=2000, max_year=2000)


def test_numeric_temporal_values_are_epoch_milliseconds() -> None:
    day = 86_400_000
    spec = chart((0, day, 2 * day, 30 * day), x_type=FieldType.TEMPORAL, scale_type=ScaleType.BAND)
    issue = only_issue(ENGINE, spec)
    assert issue.evidence["time_kind"] == "epoch"
    assert issue.evidence["max_gap_days"] == 28


def test_year_gaps_come_from_every_row_not_the_sample() -> None:
    spec = chart(YEARS)
    data = Dataset.from_columns(
        {"t": [2000, 2001, 2002, 2003, 2004, 2020], "v": [0, 1, 2, 3, 4, 5]}, max_rows=2
    )
    sampled = ChartSpec.model_validate({**spec.model_dump(), "data": data.model_dump()})
    assert sampled.data.columns["t"] == (2000, 2020)  # a sample alone looks even
    assert only_issue(ENGINE, sampled).evidence["irregularity"] == 16


def test_out_of_order_year_categories() -> None:
    spec = chart((2019, 2020, 2021, 2022), categories=("2021", "2019", "2020", "2022"))
    issue = only_issue(ENGINE, spec)
    assert issue.title == "The time axis is out of order"
    fixed, applied = fix_one(ENGINE, spec, issue)
    assert applied.description == "Put the dates in chronological order"
    x = fixed.layers[0].encoding.x
    assert x is not None
    assert x.scale.categories == ("2019", "2020", "2021", "2022")


def test_fix_puts_years_on_a_continuous_axis() -> None:
    spec = chart(YEARS, scale_type=ScaleType.POINT)
    fixed, applied = fix_one(ENGINE, spec, only_issue(ENGINE, spec))
    assert applied.description == "Space the years by their real distance (a continuous axis)"
    x = fixed.layers[0].encoding.x
    assert x is not None
    assert (x.type, x.scale.type, x.scale.domain, x.scale.zero) == (
        FieldType.QUANTITATIVE,
        None,
        (2010, 2021),
        False,
    )
    assert x.axis is not None
    assert (x.axis.title, x.axis.vl_passthrough) == ("Year", {"format": "d"})


@pytest.mark.parametrize(
    "spec",
    [
        chart(YEARS),
        chart(YEARS, x_type=FieldType.NOMINAL, mark=MarkType.BAR),
        chart(YEARS, scale_type=ScaleType.BAND, categories=("2021", "2010", "2015", "2020")),
        chart((2019, 2020, 2021, 2022), categories=("2022", "2021", "2020", "2019")),
    ],
)
def test_year_fix_then_reanalyze_is_clean(spec: ChartSpec) -> None:
    assert_round_trip(ENGINE, spec)


def test_vega_lite_years_round_trip_to_a_continuous_axis() -> None:
    vl = {
        "data": {"values": [{"year": y, "v": i} for i, y in enumerate(YEARS)]},
        "mark": "line",
        "encoding": {
            "x": {"field": "year", "type": "ordinal"},
            "y": {"field": "v", "type": "quantitative"},
        },
    }
    report = run_pipeline(parse_vega_lite(vl).spec, engine=ENGINE)
    assert [f.rule_id for f in report.fixes] == ["uneven-time-intervals"]
    assert report.corrected is not None
    compiled: Any = to_vega_lite(report.corrected)
    x = compiled["layer"][0]["encoding"]["x"]
    assert x["type"] == "quantitative"
    assert x["scale"] == {"domain": [2010, 2021], "zero": False}
    assert x["axis"]["format"] == "d"
    assert ENGINE.analyze(parse_vega_lite(compiled).spec) == []


def test_rule_is_discovered_automatically() -> None:
    assert RULE in discover_rules()
