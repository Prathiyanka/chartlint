"""Dual y-axes whose scales are set very differently.

A chart with two independent y-axes lets the author pick each scale freely, and with two
free scales any two series can be made to cross, track each other, or diverge. The
classic trick is to start one axis at zero and zoom the other in on a narrow band, so a
1% wiggle in one series is drawn as large as a 50% swing in the other, and the lines
appear to move together.

This rule measures how far each axis **zooms in**: the visible span relative to the
largest value on the axis, ``(hi − lo) / max(|lo|, |hi|)``, capped at 1. An axis that
includes zero has a zoom of 1. An axis showing 99 to 104 has about 0.05. The
**mismatch** is ``1 − smallest zoom / largest zoom``. Dual axes whose zooms are close
(both from zero, or both zoomed alike) are left alone. Whether two series belong on
one chart at all is a judgment call, so the rule doesn't make it.

**Strength** rises linearly from 0 at ``min_mismatch`` to 1 at a total mismatch.

The fix starts every independent y-axis at zero. Then each line's height is
proportional to its value, and the remaining comparison between the two series is
honest about relative change.
"""

from __future__ import annotations

from dataclasses import dataclass

from pydantic import Field

from chartlint.analysis import NotFixable, Rule, RuleSettings, SpecEditor, issue_id
from chartlint.spec import (
    AxisRegion,
    ChartSpec,
    FieldEncoding,
    FieldType,
    Issue,
    ScaleType,
)
from chartlint.spec.pointer import join_pointer

RULE_ID = "dual-axis-mismatch"


class DualAxisMismatchSettings(RuleSettings):
    min_mismatch: float = Field(default=0.2, ge=0, lt=1)


@dataclass(frozen=True)
class _Axis:
    layer: int
    enc: FieldEncoding
    lo: float
    hi: float

    @property
    def zoom(self) -> float:
        magnitude = max(abs(self.lo), abs(self.hi))
        return min(1.0, (self.hi - self.lo) / magnitude)

    @property
    def name(self) -> str:
        title = self.enc.axis.title if self.enc.axis else None
        return title or self.enc.field


def _axes(spec: ChartSpec) -> list[_Axis]:
    if spec.resolve.y != "independent":
        return []
    out: list[_Axis] = []
    for index, layer in enumerate(spec.layers):
        y = layer.encoding.y
        if y is None or y.type is not FieldType.QUANTITATIVE or y.scale.domain is None:
            continue
        if y.scale.type is ScaleType.LOG:
            continue  # zero can't be on a log axis, so zoom isn't comparable
        lo, hi = min(y.scale.domain), max(y.scale.domain)
        if max(abs(lo), abs(hi)) == 0 or hi == lo:
            continue
        out.append(_Axis(index, y, lo, hi))
    return out


def _domain_ptr(layer: int) -> str:
    return join_pointer("layers", layer, "encoding", "y", "scale", "domain")


def _includes_zero(axis: _Axis) -> bool:
    return axis.lo <= 0 <= axis.hi


def check(spec: ChartSpec, settings: DualAxisMismatchSettings) -> list[Issue]:
    axes = _axes(spec)
    if len(axes) < 2:
        return []
    zoomed = min(axes, key=lambda a: (a.zoom, a.layer))
    widest = max(axes, key=lambda a: (a.zoom, -a.layer))
    mismatch = 1.0 - zoomed.zoom / widest.zoom
    if mismatch <= settings.min_mismatch:
        return []

    start = zoomed.lo if zoomed.lo > 0 else zoomed.hi
    if _includes_zero(widest):
        other = f"the {widest.name} axis starts at zero"
    else:
        other = f"the {widest.name} axis shows {widest.zoom:.0%} of its range"
    confidence = min(
        min(spec.confidence_of(_domain_ptr(a.layer)) for a in axes),
        min(spec.confidence_of(join_pointer("data", "columns", a.enc.field)) for a in axes),
    )
    return [
        Issue(
            id=issue_id(RULE_ID, 0, "y"),
            rule_id=RULE_ID,
            strength=(mismatch - settings.min_mismatch) / (1.0 - settings.min_mismatch),
            confidence=confidence,
            title="The two y-axes are scaled very differently",
            explanation=(
                f"This chart has independent y-axes. The {zoomed.name} axis starts at "
                f"{start:g} and zooms in on {zoomed.zoom:.0%} of its range, while {other}. "
                f"Small changes in {zoomed.name} are drawn as large as big changes in "
                f"{widest.name}, so the lines can appear to move together, or cross, "
                "only because of where the axes were set."
            ),
            evidence={
                "layer": zoomed.layer,
                "other_layer": widest.layer,
                "mismatch": round(mismatch, 3),
                "zoom": round(zoomed.zoom, 4),
                "other_zoom": round(widest.zoom, 4),
            },
            regions=tuple(AxisRegion(layer=a.layer, channel="y") for a in axes),
            fixable=True,
        )
    ]


def fix(editor: SpecEditor, issue: Issue, settings: DualAxisMismatchSettings) -> str | NotFixable:
    """Extend every independent y-axis to zero, keeping the far end and the direction."""
    axes = [a for a in _axes(editor.spec) if not _includes_zero(a)]
    if not axes:
        return NotFixable("The chart changed since this issue was found.")
    for axis in axes:
        numeric = editor.spec.data.stats[axis.enc.field].numeric
        data_lo = numeric.min if numeric else axis.lo
        data_hi = numeric.max if numeric else axis.hi
        domain = (0.0, max(axis.hi, data_hi)) if axis.lo > 0 else (min(axis.lo, data_lo), 0.0)
        current = axis.enc.scale.domain
        if current is not None and current[0] > current[1]:
            domain = (domain[1], domain[0])
        editor.set(_domain_ptr(axis.layer), domain)
        editor.set(join_pointer("layers", axis.layer, "encoding", "y", "scale", "zero"), True)
    return "Start both y-axes at zero"


RULE = Rule(
    id=RULE_ID,
    title="Dual axes with mismatched scales",
    rationale=(
        "With two independent y-axes, the author can make any two series look correlated "
        "by zooming one axis in. Starting both at zero keeps the comparison honest."
    ),
    check=check,
    fix=fix,
    defaults=DualAxisMismatchSettings(),
)
