"""Truncated y-axis on bar and area charts.

A bar's *length* encodes its value, so the length has to be measured from zero. When the
y-axis starts at 95, a bar for 99 is drawn 4 units tall and a bar for 97 is drawn 2 units
tall. A 2% difference then looks like a 2x difference. Line charts are exempt, because a
line encodes position rather than length, and zooming in on a line is honest.

**Strength** is the fraction of the longest bar that's cut off below the axis start:
``baseline / max``. That equals ``1 − 1/L``, where ``L = max / (max − baseline)`` is
Tufte's lie factor for the longest bar. So the strength grows linearly as the axis start
moves away from zero, and the what-if slider gets a smooth score.

Edge cases:

* All-negative data: bars hang down from zero, so the mirror case applies (the axis must
  reach up to 0).
* Data that crosses zero: any domain covering the data already contains zero.
* Log scales: zero can't appear on a log axis. Whether a bar chart should use a log scale
  at all is a separate question, so this rule doesn't flag it.
* Unknown domain (``None``) or no numeric data: skip rather than guess.
"""

from __future__ import annotations

from dataclasses import dataclass

from chartlint.analysis import NoSettings, NotFixable, Rule, SpecEditor, issue_id
from chartlint.spec import (
    AxisRegion,
    ChartSpec,
    DataRangeRegion,
    FieldType,
    Issue,
    MarkType,
    ScaleType,
)
from chartlint.spec.pointer import join_pointer

RULE_ID = "truncated-y-axis"
_LENGTH_MARKS = frozenset({MarkType.BAR, MarkType.AREA})
_ZERO_IMPOSSIBLE = frozenset({ScaleType.LOG})


@dataclass(frozen=True)
class _Truncation:
    baseline: float  # the axis end that bars are drawn from instead of zero
    strength: float
    lie_factor: float | None  # None when bars are entirely hidden (infinite)
    hidden: tuple[float, float]  # the band between zero and the baseline


def _measure(lo: float, hi: float, data_min: float, data_max: float) -> _Truncation | None:
    if lo > 0:  # bars should grow up from 0, but are drawn up from lo
        if data_max <= lo:
            return _Truncation(lo, 1.0, None, (0.0, lo))
        return _Truncation(lo, lo / data_max, data_max / (data_max - lo), (0.0, lo))
    if hi < 0:  # bars should hang down from 0, but are drawn down from hi
        if data_min >= hi:
            return _Truncation(hi, 1.0, None, (hi, 0.0))
        return _Truncation(hi, hi / data_min, data_min / (data_min - hi), (hi, 0.0))
    return None  # the domain contains zero


def _domain_ptr(layer: int) -> str:
    return join_pointer("layers", layer, "encoding", "y", "scale", "domain")


def _explain(t: _Truncation, mark: MarkType, lo: float, hi: float) -> str:
    shape = "Bars" if mark is MarkType.BAR else "Areas"
    if t.lie_factor is None:
        return (
            f"The y-axis runs from {lo:g} to {hi:g} and doesn't include 0, so every value "
            f"is drawn from {t.baseline:g} instead of from zero. Some marks may not be "
            "visible at all, and their lengths no longer reflect the values."
        )
    return (
        f"The y-axis starts at {t.baseline:g} instead of 0. {shape} are measured from "
        f"{t.baseline:g}, so the differences between them look about "
        f"{t.lie_factor:.1f}× larger than they really are."
    )


def check(spec: ChartSpec, settings: NoSettings) -> list[Issue]:
    issues: list[Issue] = []
    for index, layer in enumerate(spec.layers):
        y = layer.encoding.y
        if layer.mark.type not in _LENGTH_MARKS or y is None:
            continue
        if y.type is not FieldType.QUANTITATIVE or y.scale.type in _ZERO_IMPOSSIBLE:
            continue
        if y.scale.domain is None:
            continue
        numeric = spec.data.stats[y.field].numeric
        if numeric is None:
            continue

        lo, hi = min(y.scale.domain), max(y.scale.domain)
        truncation = _measure(lo, hi, numeric.min, numeric.max)
        if truncation is None:
            continue

        domain_ptr = _domain_ptr(index)
        confidence = min(
            spec.confidence_of(domain_ptr),
            spec.confidence_of(join_pointer("data", "columns", y.field)),
        )
        evidence: dict[str, float | int | str | bool] = {
            "layer": index,
            "baseline": truncation.baseline,
            "data_min": numeric.min,
            "data_max": numeric.max,
            "domain_source": spec.provenance_of(domain_ptr).source.value,
        }
        if truncation.lie_factor is not None:
            evidence["lie_factor"] = round(truncation.lie_factor, 3)

        noun = "Bar" if layer.mark.type is MarkType.BAR else "Area"
        issues.append(
            Issue(
                id=issue_id(RULE_ID, index, "y"),
                rule_id=RULE_ID,
                strength=truncation.strength,
                confidence=confidence,
                title=f"{noun} chart y-axis doesn't start at zero",
                explanation=_explain(truncation, layer.mark.type, lo, hi),
                evidence=evidence,
                regions=(
                    AxisRegion(layer=index, channel="y"),
                    DataRangeRegion(
                        layer=index,
                        channel="y",
                        start=truncation.hidden[0],
                        end=truncation.hidden[1],
                    ),
                ),
                fixable=True,
            )
        )
    return issues


def fix(editor: SpecEditor, issue: Issue, settings: NoSettings) -> str | NotFixable:
    """Extend the domain to zero, keeping the far end and the axis direction, and turn on ``zero``.

    The fix recomputes from the *current* spec instead of trusting the issue's numbers.
    """
    stale = NotFixable("The chart changed since this issue was found.")
    layer_index = issue.evidence.get("layer")
    if not isinstance(layer_index, int) or layer_index >= len(editor.spec.layers):
        return stale
    y = editor.spec.layers[layer_index].encoding.y
    if y is None or y.scale.domain is None:
        return stale
    numeric = editor.spec.data.stats[y.field].numeric
    if numeric is None:
        return stale

    lo, hi = min(y.scale.domain), max(y.scale.domain)
    if lo > 0:
        domain = (0.0, max(hi, numeric.max))
    elif hi < 0:
        domain = (min(lo, numeric.min), 0.0)
    else:
        return stale
    if y.scale.domain[0] > y.scale.domain[1]:
        domain = (domain[1], domain[0])  # keep the axis direction; inversion is another rule
    editor.set(_domain_ptr(layer_index), domain)
    editor.set(join_pointer("layers", layer_index, "encoding", "y", "scale", "zero"), True)
    return "Start the y-axis at 0"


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
