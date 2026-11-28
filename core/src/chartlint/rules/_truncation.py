"""Shared logic for the truncated-axis rules: a length-encoding axis that doesn't reach 0.

A bar's *length* encodes its value, so the length has to be measured from zero. When the
value axis starts at 95, a bar for 99 is drawn 4 units long and a bar for 97 is drawn 2
units long. A 2% difference then looks like a 2x difference.

The y-axis rule covers vertical bars and areas, and the x-axis rule covers horizontal
bars. Both use :func:`make_check` and :func:`make_fix` with their channel and the marks
they apply to.

**Strength** is the fraction of the longest bar that's cut off below the axis start:
``baseline / max``. That equals ``1 − 1/L``, where ``L = max / (max − baseline)`` is
Tufte's lie factor for the longest bar. So the strength grows linearly as the axis start
moves away from zero, and the what-if slider gets a smooth score.

Edge cases:

* All-negative data: bars hang down from (or extend left of) zero, so the mirror case
  applies, and the axis must reach 0 at its top.
* Data that crosses zero: any domain covering the data already contains zero.
* Log scales: zero can't appear on a log axis. Whether a bar chart should use a log scale
  at all is a separate question, so it isn't flagged.
* Unknown domain (``None``) or no numeric data: skip rather than guess.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from chartlint.analysis import FixResult, NoSettings, NotFixable, SpecEditor, issue_id
from chartlint.spec import (
    AxisRegion,
    ChartSpec,
    DataRangeRegion,
    FieldEncoding,
    FieldType,
    Issue,
    Layer,
    MarkType,
    ScaleType,
)
from chartlint.spec.pointer import join_pointer

Channel = Literal["x", "y"]
_ZERO_IMPOSSIBLE = frozenset({ScaleType.LOG})


@dataclass(frozen=True)
class Truncation:
    baseline: float  # the axis end that bars are drawn from instead of zero
    strength: float
    lie_factor: float | None  # None when bars are entirely hidden (infinite)
    hidden: tuple[float, float]  # the band between zero and the baseline


def measure(lo: float, hi: float, data_min: float, data_max: float) -> Truncation | None:
    if lo > 0:  # bars should grow from 0, but are drawn from lo
        if data_max <= lo:
            return Truncation(lo, 1.0, None, (0.0, lo))
        return Truncation(lo, lo / data_max, data_max / (data_max - lo), (0.0, lo))
    if hi < 0:  # bars should hang from 0, but are drawn from hi
        if data_min >= hi:
            return Truncation(hi, 1.0, None, (hi, 0.0))
        return Truncation(hi, hi / data_min, data_min / (data_min - hi), (hi, 0.0))
    return None  # the domain contains zero


def domain_ptr(layer: int, channel: Channel) -> str:
    return join_pointer("layers", layer, "encoding", channel, "scale", "domain")


def _explain(t: Truncation, channel: Channel, mark: MarkType, lo: float, hi: float) -> str:
    shape = "Bars" if mark is MarkType.BAR else "Areas"
    if t.lie_factor is None:
        return (
            f"The {channel}-axis runs from {lo:g} to {hi:g} and doesn't include 0, so every "
            f"value is drawn from {t.baseline:g} instead of from zero. Some marks may not be "
            "visible at all, and their lengths no longer reflect the values."
        )
    return (
        f"The {channel}-axis starts at {t.baseline:g} instead of 0. {shape} are measured "
        f"from {t.baseline:g}, so the differences between them look about "
        f"{t.lie_factor:.1f}× larger than they really are."
    )


#: Decides whether a layer draws lengths along ``channel`` (e.g. vertical vs horizontal).
AppliesFn = Callable[[Layer], bool]
TruncationCheck = Callable[[ChartSpec, NoSettings], list[Issue]]
TruncationFix = Callable[[SpecEditor, Issue, NoSettings], FixResult]


def make_check(
    rule_id: str, channel: Channel, applies: AppliesFn, title: Callable[[Layer], str]
) -> TruncationCheck:
    def check(spec: ChartSpec, settings: NoSettings) -> list[Issue]:
        issues: list[Issue] = []
        for index, layer in enumerate(spec.layers):
            enc: FieldEncoding | None = getattr(layer.encoding, channel)
            if enc is None or not applies(layer):
                continue
            if enc.type is not FieldType.QUANTITATIVE or enc.scale.type in _ZERO_IMPOSSIBLE:
                continue
            if enc.scale.domain is None:
                continue
            numeric = spec.data.stats[enc.field].numeric
            if numeric is None:
                continue

            lo, hi = min(enc.scale.domain), max(enc.scale.domain)
            truncation = measure(lo, hi, numeric.min, numeric.max)
            if truncation is None:
                continue

            ptr = domain_ptr(index, channel)
            confidence = min(
                spec.confidence_of(ptr),
                spec.confidence_of(join_pointer("data", "columns", enc.field)),
            )
            evidence: dict[str, float | int | str | bool] = {
                "layer": index,
                "baseline": truncation.baseline,
                "data_min": numeric.min,
                "data_max": numeric.max,
                "domain_source": spec.provenance_of(ptr).source.value,
            }
            if truncation.lie_factor is not None:
                evidence["lie_factor"] = round(truncation.lie_factor, 3)

            issues.append(
                Issue(
                    id=issue_id(rule_id, index, channel),
                    rule_id=rule_id,
                    strength=truncation.strength,
                    confidence=confidence,
                    title=title(layer),
                    explanation=_explain(truncation, channel, layer.mark.type, lo, hi),
                    evidence=evidence,
                    regions=(
                        AxisRegion(layer=index, channel=channel),
                        DataRangeRegion(
                            layer=index,
                            channel=channel,
                            start=truncation.hidden[0],
                            end=truncation.hidden[1],
                        ),
                    ),
                    fixable=True,
                )
            )
        return issues

    return check


def make_fix(channel: Channel) -> TruncationFix:
    def fix(editor: SpecEditor, issue: Issue, settings: NoSettings) -> str | NotFixable:
        """Extend the domain to zero, keeping the far end and the direction; turn on ``zero``.

        The fix recomputes from the *current* spec instead of trusting the issue's numbers.
        """
        stale = NotFixable("The chart changed since this issue was found.")
        layer_index = issue.evidence.get("layer")
        if not isinstance(layer_index, int) or layer_index >= len(editor.spec.layers):
            return stale
        enc: FieldEncoding | None = getattr(editor.spec.layers[layer_index].encoding, channel)
        if enc is None or enc.scale.domain is None:
            return stale
        numeric = editor.spec.data.stats[enc.field].numeric
        if numeric is None:
            return stale

        lo, hi = min(enc.scale.domain), max(enc.scale.domain)
        if lo > 0:
            domain = (0.0, max(hi, numeric.max))
        elif hi < 0:
            domain = (min(lo, numeric.min), 0.0)
        else:
            return stale
        if enc.scale.domain[0] > enc.scale.domain[1]:
            domain = (domain[1], domain[0])  # keep the direction; inversion is another rule
        editor.set(domain_ptr(layer_index, channel), domain)
        editor.set(join_pointer("layers", layer_index, "encoding", channel, "scale", "zero"), True)
        return f"Start the {channel}-axis at 0"

    return fix
