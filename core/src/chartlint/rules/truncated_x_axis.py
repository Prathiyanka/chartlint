"""Truncated x-axis on horizontal bar charts.

A horizontal bar chart puts the categories on y and the values on x, so the bars grow
rightward from the x-axis baseline, and that baseline must be zero for the same reason
as on a vertical bar chart. Vega-Lite draws bars horizontally when x is quantitative
and y isn't. When both are quantitative, the bars are vertical and the y-axis rule
applies instead. The measurement, strength and fix are shared, and are documented in
:mod:`chartlint.rules._truncation`.
"""

from __future__ import annotations

from chartlint.analysis import Rule
from chartlint.rules._truncation import make_check, make_fix
from chartlint.spec import FieldType, Layer, MarkType

RULE_ID = "truncated-x-axis"


def _applies(layer: Layer) -> bool:
    y = layer.encoding.y
    return (
        layer.mark.type is MarkType.BAR and y is not None and y.type is not FieldType.QUANTITATIVE
    )


def _title(layer: Layer) -> str:
    return "Horizontal bar chart x-axis doesn't start at zero"


check = make_check(RULE_ID, "x", _applies, _title)
fix = make_fix("x")

RULE = Rule(
    id=RULE_ID,
    title="Truncated x-axis",
    rationale=(
        "Horizontal bars encode values as lengths from the x-axis baseline. Starting the "
        "axis above zero cuts every bar short and exaggerates differences."
    ),
    check=check,
    fix=fix,
)
