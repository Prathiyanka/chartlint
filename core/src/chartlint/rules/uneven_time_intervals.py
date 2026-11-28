"""Uneven or out-of-order time intervals on a category-style time axis.

When dates are plotted as categories (an ordinal or nominal field, or a band or point
scale), every date gets the same slot, however far apart the dates really are. A series
sampled in 2000, 2010, 2020, 2021 and 2022 then shows the last two one-year changes
as wide as the two ten-year ones. The line's slope, which is the whole message of a
trend, is wrong by up to the ratio of the gaps. And when an explicit sort order puts
the dates out of sequence, the line jumps back and forth in time.

A continuous time scale (``type: temporal``) spaces dates by their actual distance, so
it's honest by construction. Only the x-axis is checked, since that's where time goes.

**What counts as time.** ISO date strings always do. A numeric field does when it's
marked temporal (Vega-Lite reads the numbers as epoch milliseconds), or when every value
is a whole number in a plausible year range (``min_year`` to ``max_year``), like 2010,
2015, 2020, 2021. Gaps come from the full-data stats either way, so sampling can't hide
a gap. The fix for numeric years is a continuous *quantitative* axis, not a temporal one,
because Vega-Lite would read the number 2010 as 2010 milliseconds after 1970.

**Strength** has two parts, combined like independent problems:

* **Uneven gaps.** The irregularity is ``largest gap / smallest gap`` between consecutive
  distinct dates, from the full-data stats. Calendar noise (months of 28 to 31 days)
  stays within ``gap_tolerance``. Past it, strength grows in log space and reaches 1 at
  ``irregularity_for_max_strength``.
* **Out of order.** An explicit category order that isn't chronological adds
  ``out_of_order_strength``.
"""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass
from typing import Literal

from pydantic import Field, model_validator

from chartlint.analysis import NotFixable, Rule, RuleSettings, SpecEditor, issue_id
from chartlint.spec import (
    Axis,
    AxisRegion,
    ChartSpec,
    ColumnStats,
    FieldEncoding,
    FieldType,
    Issue,
    ScaleType,
    parse_iso_ms,
)
from chartlint.spec.pointer import join_pointer

RULE_ID = "uneven-time-intervals"
_DISCRETE_TYPES = frozenset({FieldType.ORDINAL, FieldType.NOMINAL})
_DISCRETE_SCALES = frozenset({ScaleType.BAND, ScaleType.POINT})
_DAY_MS = 86_400_000.0
_YEAR_MS = 365.25 * _DAY_MS


class UnevenTimeIntervalsSettings(RuleSettings):
    gap_tolerance: float = Field(
        default=0.25,
        ge=0,
        le=10,
        description="How much gaps may differ (as a fraction) and still count as even.",
    )
    irregularity_for_max_strength: float = Field(
        default=4.0,
        gt=1,
        le=100,
        description="Largest-to-smallest gap ratio at which the issue reaches full strength.",
    )
    out_of_order_strength: float = Field(
        default=0.8, ge=0, le=1, description="Strength of dates sorted out of order."
    )
    min_year: int = Field(
        default=1500,
        ge=0,
        le=9999,
        description="Smallest whole number read as a year on a category axis.",
    )
    max_year: int = Field(
        default=2200,
        ge=0,
        le=9999,
        description="Largest whole number read as a year on a category axis.",
    )

    @model_validator(mode="after")
    def _ordered(self) -> UnevenTimeIntervalsSettings:
        if self.irregularity_for_max_strength <= 1 + self.gap_tolerance:
            raise ValueError("irregularity_for_max_strength must exceed 1 + gap_tolerance")
        if self.min_year >= self.max_year:
            raise ValueError("min_year must be less than max_year")
        return self


def _x_ptr(layer: int, *rest: str) -> str:
    return join_pointer("layers", layer, "encoding", "x", *rest)


def _is_discrete(enc: FieldEncoding) -> bool:
    return enc.type in _DISCRETE_TYPES or enc.scale.type in _DISCRETE_SCALES


@dataclass(frozen=True)
class _Gaps:
    shortest_ms: float
    longest_ms: float

    @property
    def irregularity(self) -> float:
        return self.longest_ms / self.shortest_ms


@dataclass(frozen=True)
class _Time:
    """How a field's values are read as time: ISO dates, epoch ms, or whole-number years."""

    kind: Literal["dates", "epoch", "years"]
    gaps: _Gaps | None

    def parse(self, category: str) -> float | None:
        if self.kind == "dates":
            return parse_iso_ms(category)
        try:
            return float(category)
        except ValueError:
            return None


def _make_gaps(shortest: float | None, longest: float | None, unit_ms: float) -> _Gaps | None:
    if shortest is None or longest is None or shortest <= 0:
        return None
    return _Gaps(shortest * unit_ms, longest * unit_ms)


def _as_time(
    enc: FieldEncoding, stats: ColumnStats, settings: UnevenTimeIntervalsSettings
) -> _Time | None:
    if stats.temporal is not None:
        t = stats.temporal
        return _Time("dates", _make_gaps(t.min_gap_ms, t.max_gap_ms, 1.0))
    n = stats.numeric
    if n is None:
        return None
    if enc.type is FieldType.TEMPORAL:
        return _Time("epoch", _make_gaps(n.min_gap, n.max_gap, 1.0))
    if n.integers and settings.min_year <= n.min and n.max <= settings.max_year:
        return _Time("years", _make_gaps(n.min_gap, n.max_gap, _YEAR_MS))
    return None


def _uneven_strength(irregularity: float, settings: UnevenTimeIntervalsSettings) -> float:
    even = 1 + settings.gap_tolerance
    if irregularity <= even:
        return 0.0
    return min(
        1.0, math.log(irregularity / even) / math.log(settings.irregularity_for_max_strength / even)
    )


def _out_of_order(categories: tuple[str, ...] | None, time: _Time) -> tuple[str, str] | None:
    """The first adjacent pair of dates in the wrong order, if every category is a date."""
    if not categories:
        return None
    parsed: list[tuple[float, str]] = []
    for category in categories:
        ms = time.parse(category)
        if ms is None:
            return None
        parsed.append((ms, category))
    for (ms_a, a), (ms_b, b) in itertools.pairwise(parsed):
        if ms_a > ms_b:
            return a, b
    return None


_UNITS = (  # name, length in days, smallest span (in days) to express in this unit
    ("year", 365.25, 360.0),
    ("month", 30.44, 28.0),
    ("week", 7.0, 7.0),
    ("day", 1.0, 1.0),
)


def _duration(ms: float) -> str:
    """A rough human duration: "1 year", "2.5 months", "6 hours"."""
    days = ms / _DAY_MS
    name, amount = next(
        ((unit, days / size) for unit, size, smallest in _UNITS if days >= smallest),
        ("hour", ms / 3_600_000),
    )
    text = f"{amount:.0f}" if amount >= 10 else f"{amount:.1f}".removesuffix(".0")
    return f"{text} {name}{'' if text == '1' else 's'}"


def _combine(parts: list[float]) -> float:
    remaining = 1.0
    for s in parts:
        remaining *= 1.0 - s
    return 1.0 - remaining


def check(spec: ChartSpec, settings: UnevenTimeIntervalsSettings) -> list[Issue]:
    issues: list[Issue] = []
    for index, layer in enumerate(spec.layers):
        x = layer.encoding.x
        if x is None or not _is_discrete(x):
            continue
        time = _as_time(x, spec.data.stats[x.field], settings)
        if time is None:
            continue

        parts: list[float] = []
        sentences: list[str] = []
        gaps = time.gaps
        uneven = 0.0 if gaps is None else _uneven_strength(gaps.irregularity, settings)
        if gaps is not None and uneven > 0:
            parts.append(uneven)
            sentences.append(
                "The dates on the x-axis are evenly spaced, but the gaps between them range "
                f"from {_duration(gaps.shortest_ms)} to {_duration(gaps.longest_ms)}. "
                "A change over a long gap is drawn as steeply as one over a short gap, so "
                "the rate of change is distorted."
            )
        swapped = _out_of_order(x.scale.categories, time)
        if swapped is not None:
            parts.append(settings.out_of_order_strength)
            sentences.append(
                f"The dates are out of order ({swapped[0]} comes before {swapped[1]}), so the "
                "chart jumps back and forth in time."
            )
        if not parts:
            continue

        if uneven > 0 and swapped is not None:
            title = "The time axis is unevenly spaced and out of order"
        elif uneven > 0:
            title = "Uneven time gaps are drawn evenly spaced"
        else:
            title = "The time axis is out of order"
        evidence: dict[str, float | int | str | bool] = {
            "layer": index,
            "out_of_order": swapped is not None,
            "time_kind": time.kind,
        }
        if gaps is not None:
            evidence["irregularity"] = round(gaps.irregularity, 3)
            evidence["min_gap_days"] = round(gaps.shortest_ms / _DAY_MS, 3)
            evidence["max_gap_days"] = round(gaps.longest_ms / _DAY_MS, 3)
        issues.append(
            Issue(
                id=issue_id(RULE_ID, index, "x"),
                rule_id=RULE_ID,
                strength=_combine(parts),
                confidence=min(
                    spec.confidence_of(_x_ptr(index)),
                    spec.confidence_of(join_pointer("data", "columns", x.field)),
                ),
                title=title,
                explanation=" ".join(sentences),
                evidence=evidence,
                regions=(AxisRegion(layer=index, channel="x"),),
                fixable=True,
            )
        )
    return issues


def fix(
    editor: SpecEditor, issue: Issue, settings: UnevenTimeIntervalsSettings
) -> str | NotFixable:
    """Uneven gaps: use a continuous time scale. Even gaps out of order: sort them."""
    index = issue.evidence.get("layer")
    stale = NotFixable("The chart changed since this issue was found.")
    if not isinstance(index, int) or index >= len(editor.spec.layers):
        return stale
    x = editor.spec.layers[index].encoding.x
    if x is None or not _is_discrete(x):
        return stale
    stats = editor.spec.data.stats[x.field]
    time = _as_time(x, stats, settings)
    if time is None:
        return stale

    gaps = time.gaps
    if gaps is not None and _uneven_strength(gaps.irregularity, settings) > 0:
        years = time.kind == "years"
        editor.set(_x_ptr(index, "type"), FieldType.QUANTITATIVE if years else FieldType.TEMPORAL)
        if x.scale.type in _DISCRETE_SCALES:
            editor.set(_x_ptr(index, "scale", "type"), None)
        if x.scale.categories is not None:
            editor.set(_x_ptr(index, "scale", "categories"), None)
        if not years:
            return "Space the dates by their real distance (a time scale)"
        assert stats.numeric is not None  # years are numeric by definition
        editor.set(_x_ptr(index, "scale", "domain"), (stats.numeric.min, stats.numeric.max))
        editor.set(_x_ptr(index, "scale", "zero"), False)
        axis = x.axis or Axis(title=x.field)
        passthrough = {**axis.vl_passthrough, "format": "d"}  # 2010, not 2,010
        editor.set(_x_ptr(index, "axis"), axis.model_copy(update={"vl_passthrough": passthrough}))
        return "Space the years by their real distance (a continuous axis)"

    categories = x.scale.categories
    if categories is not None and _out_of_order(categories, time) is not None:
        ordered = sorted(categories, key=lambda c: time.parse(c) or 0.0)
        editor.set(_x_ptr(index, "scale", "categories"), tuple(ordered))
        return "Put the dates in chronological order"
    return stale


RULE = Rule(
    id=RULE_ID,
    title="Uneven or out-of-order time axis",
    rationale=(
        "Drawing dates as evenly spaced categories gives a one-year gap the same width "
        "as a ten-year gap, which distorts every slope. Out-of-order dates make the line "
        "jump back and forth in time."
    ),
    check=check,
    fix=fix,
    defaults=UnevenTimeIntervalsSettings(),
)
