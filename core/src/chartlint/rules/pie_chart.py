"""Pie charts with too many slices, or percentages that don't add up to 100%.

A pie asks the reader to compare angles, which people do poorly. That works for two or
three parts of a whole and fails past about six, when the small slices become
indistinguishable. A pie also always fills the circle. When its values are percentages
that add up to 115% (overlapping survey answers, say) or 85% (a missing "other"), every
slice is silently rescaled to the drawn total. A slice labeled 45% then takes up 39%
of the circle, and the reader has no way to know.

The two problems are separate issues on the same layer:

* ``pie-chart:{layer}:slices``. **Strength** rises linearly from 0 at ``max_slices`` to 1
  at ``slices_for_max_strength``.
* ``pie-chart:{layer}:total``. Only for values that claim to be percentages: the field
  name contains one of ``percent_terms``, and every value lies in 0 to 100 (or 0 to 1,
  for fractions). **Strength** is the relative error of the total,
  ``|total − 100| / 100``, scaled so that ``total_error_for_max_strength`` is 1.

The fix for both is the same, so fixing one resolves the other: draw the values as a
bar chart. Bars share a common baseline and don't claim to be a whole. The fixer
declines when there's no category field to put on the x-axis, or when the chart has
extra layers (like slice labels) that only make sense on a pie.
"""

from __future__ import annotations

import re

from pydantic import Field, model_validator

from chartlint.analysis import NotFixable, Rule, RuleSettings, SpecEditor, issue_id
from chartlint.spec import (
    Axis,
    ChartPartRegion,
    ChartSpec,
    Encoding,
    FieldEncoding,
    FieldType,
    Issue,
    Layer,
    Mark,
    MarkType,
    NumericStats,
)
from chartlint.spec.pointer import join_pointer

RULE_ID = "pie-chart"


class PieChartSettings(RuleSettings):
    max_slices: int = Field(
        default=6, ge=2, le=50, description="The most slices a pie can have before it's flagged."
    )
    slices_for_max_strength: int = Field(
        default=12,
        ge=3,
        le=100,
        description="Slice count at which the issue reaches full strength.",
    )
    percent_terms: tuple[str, ...] = Field(
        default=("percent", "percentage", "pct", "share", "proportion", "fraction"),
        description=(
            "Words in the value field's name that mean its values should add up to 100% "
            "(matched as whole words, ignoring case)."
        ),
    )
    total_tolerance: float = Field(
        default=0.02,
        ge=0,
        le=1,
        description="How far a percentage total may be from 100% (as a fraction) for rounding.",
    )
    total_error_for_max_strength: float = Field(
        default=0.25,
        gt=0,
        le=1,
        description="How far off the total must be (as a fraction) to reach full strength.",
    )

    @model_validator(mode="after")
    def _ordered(self) -> PieChartSettings:
        if self.slices_for_max_strength <= self.max_slices:
            raise ValueError("slices_for_max_strength must be above max_slices")
        return self


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z]+", text.lower()))


def _expected_total(field: str, numeric: NumericStats, settings: PieChartSettings) -> float | None:
    """100 or 1 when the values claim to be percentages or fractions, else None."""
    claims_percent = "%" in field or bool(
        _words(field) & {t.lower() for t in settings.percent_terms}
    )
    if not claims_percent or numeric.min < 0:
        return None
    if numeric.max <= 1:
        return 1.0
    if numeric.max <= 100:
        return 100.0
    return None


def _slices_issue(
    index: int, n: int, confidence: float, settings: PieChartSettings
) -> Issue | None:
    if n <= settings.max_slices:
        return None
    span = settings.slices_for_max_strength - settings.max_slices
    return Issue(
        id=issue_id(RULE_ID, index, "slices"),
        rule_id=RULE_ID,
        strength=min(1.0, (n - settings.max_slices) / span),
        confidence=confidence,
        title=f"The pie has {n} slices",
        explanation=(
            f"People compare angles poorly, and with {n} slices the small ones are hard to "
            "tell apart. A bar chart shows the same values on a common scale."
        ),
        evidence={"layer": index, "slices": n, "max_slices": settings.max_slices},
        regions=(ChartPartRegion(part="plot"),),
        fixable=True,
    )


def _total_issue(
    index: int,
    field: str,
    numeric: NumericStats,
    confidence: float,
    settings: PieChartSettings,
) -> Issue | None:
    expected = _expected_total(field, numeric, settings)
    if expected is None or numeric.sum <= 0:
        return None
    error = abs(numeric.sum - expected) / expected
    if error <= settings.total_tolerance:
        return None

    def pct(value: float) -> str:
        return f"{value / expected * 100:.0f}%"

    largest_drawn = numeric.max / numeric.sum * 100
    if numeric.sum > expected:
        why = "Totals over 100% usually mean the categories overlap."
    else:
        why = "Part of the whole is missing, so every slice looks bigger than it is."
    return Issue(
        id=issue_id(RULE_ID, index, "total"),
        rule_id=RULE_ID,
        strength=min(1.0, error / settings.total_error_for_max_strength),
        confidence=confidence,
        title=f"The slices add up to {pct(numeric.sum)}, not 100%",
        explanation=(
            f"A pie always fills the circle, so the slices are drawn as shares of "
            f"{pct(numeric.sum)}. The largest, {pct(numeric.max)}, takes up "
            f"{largest_drawn:.0f}% of the pie. {why}"
        ),
        evidence={
            "layer": index,
            "total": round(numeric.sum, 6),
            "expected_total": expected,
            "largest": numeric.max,
            "largest_drawn_percent": round(largest_drawn, 3),
        },
        regions=(ChartPartRegion(part="plot"),),
        fixable=True,
    )


def check(spec: ChartSpec, settings: PieChartSettings) -> list[Issue]:
    issues: list[Issue] = []
    for index, layer in enumerate(spec.layers):
        theta = layer.encoding.theta
        if layer.mark.type is not MarkType.ARC or theta is None:
            continue
        if theta.type is not FieldType.QUANTITATIVE:
            continue
        stats = spec.data.stats[theta.field]
        if stats.numeric is None:
            continue
        confidence = spec.confidence_of(join_pointer("data", "columns", theta.field))
        found = (
            _slices_issue(index, stats.count, confidence, settings),
            _total_issue(index, theta.field, stats.numeric, confidence, settings),
        )
        issues.extend(issue for issue in found if issue is not None)
    return issues


def fix(editor: SpecEditor, issue: Issue, settings: PieChartSettings) -> str | NotFixable:
    """Redraw the pie as a bar chart: categories on x, values on y."""
    spec = editor.spec
    index = issue.evidence.get("layer")
    if not isinstance(index, int) or index >= len(spec.layers):
        return NotFixable("The chart changed since this issue was found.")
    layer = spec.layers[index]
    theta, color = layer.encoding.theta, layer.encoding.color
    if layer.mark.type is not MarkType.ARC or theta is None:
        return NotFixable("The chart changed since this issue was found.")
    if color is None or color.type is FieldType.QUANTITATIVE:
        return NotFixable(
            "The slices have no category field, so there's nothing to label the bars with."
        )
    if len(spec.layers) > 1 or spec.vl_unmodeled_layers:
        return NotFixable(
            "The chart has extra layers (like slice labels) that only make sense on a pie."
        )

    bars = Layer(
        mark=Mark(type=MarkType.BAR, color=layer.mark.color),
        encoding=Encoding(
            x=FieldEncoding(field=color.field, type=color.type, axis=Axis(title=color.field)),
            y=FieldEncoding(
                field=theta.field,
                type=FieldType.QUANTITATIVE,
                aggregate=theta.aggregate,
                axis=Axis(title=theta.field, grid=True),
            ),
            color=color,
            vl_passthrough=layer.encoding.vl_passthrough,  # tooltips and the like
        ),
        name=layer.name,
    )
    editor.set(join_pointer("layers", index), bars)
    return "Draw the values as a bar chart"


RULE = Rule(
    id=RULE_ID,
    title="Pie chart misuse",
    rationale=(
        "Pies make readers compare angles, which fails past a handful of slices, and they "
        "always fill the circle, even when the percentages don't add up to 100%."
    ),
    check=check,
    fix=fix,
    defaults=PieChartSettings(),
)
