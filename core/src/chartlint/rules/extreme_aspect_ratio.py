"""Extreme aspect ratio on line and area charts.

The slope of a line is the message of a trend chart, and the plot's shape sets that slope.
Squash the plot into a tall, narrow box and a modest rise becomes a cliff. Stretch it into
a wide strip and a real change flattens into noise. Cleveland's "banking to 45°" picks the
ratio from the data's slopes. Rules see only aggregate stats, not slopes, so this rule
uses a band of acceptable ratios instead, which is set in the settings.

Only line and area marks are checked. Bars encode length from a shared baseline, so
stretching the plot scales every bar alike and their ratios survive.

**Strength** grows with how far the ratio is outside the band, in log space, so twice too
wide and twice too tall count the same. It's 0 at the bound and reaches 1 when the ratio
is ``severe_factor`` times past it.
"""

from __future__ import annotations

import math

from pydantic import Field, model_validator

from chartlint.analysis import NotFixable, Rule, RuleSettings, SpecEditor, issue_id
from chartlint.spec import ChartPartRegion, ChartSpec, Issue, MarkType

RULE_ID = "extreme-aspect-ratio"
_TREND_MARKS = frozenset({MarkType.LINE, MarkType.AREA})


class ExtremeAspectRatioSettings(RuleSettings):
    min_ratio: float = Field(
        default=0.75, gt=0, le=10, description="Width ÷ height below this is too tall."
    )
    max_ratio: float = Field(
        default=3.0, gt=0, le=20, description="Width ÷ height above this is too wide."
    )
    severe_factor: float = Field(
        default=3.0,
        gt=1,
        le=20,
        description="How many times past a limit the ratio must be to reach full strength.",
    )

    @model_validator(mode="after")
    def _ordered(self) -> ExtremeAspectRatioSettings:
        if self.min_ratio >= self.max_ratio:
            raise ValueError("min_ratio must be below max_ratio")
        return self


def _strength(ratio: float, bound: float, settings: ExtremeAspectRatioSettings) -> float:
    excess = abs(math.log(ratio / bound))
    return min(1.0, excess / math.log(settings.severe_factor))


def check(spec: ChartSpec, settings: ExtremeAspectRatioSettings) -> list[Issue]:
    if not any(layer.mark.type in _TREND_MARKS for layer in spec.layers):
        return []
    ratio = spec.size.aspect_ratio
    if ratio > settings.max_ratio:
        bound, shape = settings.max_ratio, "wide"
        title = "The chart is stretched too wide"
        explanation = (
            f"The plot is {ratio:.1f} times wider than it is tall. Stretching a trend chart "
            "sideways flattens its slopes, so real changes look smaller than they are."
        )
    elif ratio < settings.min_ratio:
        bound, shape = settings.min_ratio, "tall"
        title = "The chart is squeezed too narrow"
        explanation = (
            f"The plot is {1 / ratio:.1f} times taller than it is wide. Squeezing a trend "
            "chart steepens its slopes, so small changes look dramatic."
        )
    else:
        return []

    return [
        Issue(
            id=issue_id(RULE_ID, 0, "view"),
            rule_id=RULE_ID,
            strength=_strength(ratio, bound, settings),
            confidence=min(spec.confidence_of("/size/width"), spec.confidence_of("/size/height")),
            title=title,
            explanation=explanation,
            evidence={
                "layer": 0,
                "width": spec.size.width,
                "height": spec.size.height,
                "ratio": round(ratio, 3),
                "bound": bound,
                "shape": shape,
            },
            regions=(ChartPartRegion(part="plot"),),
            fixable=True,
        )
    ]


def fix(editor: SpecEditor, issue: Issue, settings: ExtremeAspectRatioSettings) -> str | NotFixable:
    """Keep the width (it's usually fixed by the page) and resize the height to the band.

    Rounding goes toward the band, so the new ratio is never just outside it.
    """
    width, height = editor.spec.size.width, editor.spec.size.height
    ratio = width / height
    if ratio > settings.max_ratio:
        new_height = float(math.ceil(width / settings.max_ratio))
    elif ratio < settings.min_ratio:
        new_height = float(math.floor(width / settings.min_ratio))
    else:
        return NotFixable("The chart changed since this issue was found.")
    if new_height <= 0:
        return NotFixable("The chart is too narrow to resize sensibly.")
    editor.set("/size/height", new_height)
    return f"Resize the plot to {width:g} × {new_height:g} px"


RULE = Rule(
    id=RULE_ID,
    title="Extreme aspect ratio",
    rationale=(
        "A trend chart's shape sets its slopes. Too wide flattens real changes, and too "
        "narrow turns small ones into cliffs."
    ),
    check=check,
    fix=fix,
    defaults=ExtremeAspectRatioSettings(),
)
