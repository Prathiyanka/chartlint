"""Truncated y-axis on vertical bar and area charts.

Bars and areas encode values as lengths from the y-axis baseline, so starting the axis
above zero exaggerates every difference. Line charts are exempt, because a line encodes
position rather than length, and zooming in on a line is honest. The measurement,
strength and fix are shared with the x-axis rule, and are documented in
:mod:`chartlint.rules._truncation`.
"""

from __future__ import annotations

from chartlint.analysis import Rule
from chartlint.rules._truncation import make_check, make_fix
from chartlint.spec import Layer, MarkType

RULE_ID = "truncated-y-axis"
_LENGTH_MARKS = frozenset({MarkType.BAR, MarkType.AREA})


def _applies(layer: Layer) -> bool:
    return layer.mark.type in _LENGTH_MARKS


def _title(layer: Layer) -> str:
    noun = "Bar" if layer.mark.type is MarkType.BAR else "Area"
    return f"{noun} chart y-axis doesn't start at zero"


check = make_check(RULE_ID, "y", _applies, _title)
fix = make_fix("y")

RULE = Rule(
    id=RULE_ID,
    title="Truncated y-axis",
    rationale=(
        "Bar and area charts encode values as lengths from a baseline. Starting the axis "
        "above zero cuts every bar short by the same amount and exaggerates differences."
    ),
    check=check,
    fix=fix,
)
