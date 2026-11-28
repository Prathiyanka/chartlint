"""Inverted axis: an axis that runs the "wrong" way.

Readers assume that up means more and that time runs left to right. An upside-down
y-axis makes a rising series look like a fall. The best-known example is a gun-deaths
chart whose filled area read as a decline. A reversed time axis makes the past look like
the future.

An axis is inverted when ``scale.reverse`` is set, or when the domain is written high to
low (``[110, 100]``), which Vega-Lite also draws reversed. If both are set, they cancel out.

Only ordered, magnitude-like axes are checked: quantitative or temporal fields, plus
ordinal fields whose values are numbers or dates. Nominal categories have no natural
direction. Some fields are conventionally drawn inverted (rank 1 at the top, depth
increasing downward), so a field or axis title matching ``conventional_terms`` is skipped.

**Strength** is a fixed value per case, because an axis is either inverted or it isn't.
An upside-down y-axis is the most deceptive, then a reversed time axis, then a reversed
quantitative x-axis.
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import Field

from chartlint.analysis import NotFixable, Rule, RuleSettings, SpecEditor, issue_id
from chartlint.spec import AxisRegion, ChartSpec, FieldEncoding, FieldType, Issue
from chartlint.spec.pointer import join_pointer

RULE_ID = "inverted-axis"
_CHANNELS: tuple[Literal["x", "y"], ...] = ("x", "y")


class InvertedAxisSettings(RuleSettings):
    y_strength: float = Field(
        default=0.8, ge=0, le=1, description='Strength of an inverted y-axis ("up means less").'
    )
    time_strength: float = Field(
        default=0.6, ge=0, le=1, description="Strength of a time axis running right to left."
    )
    x_strength: float = Field(
        default=0.45, ge=0, le=1, description="Strength of larger values drawn on the left."
    )
    conventional_terms: tuple[str, ...] = Field(
        default=("rank", "ranking", "place", "position", "depth"),
        description=(
            "Fields drawn inverted by convention, matched as whole words in the field name "
            "or axis title (ignoring case)."
        ),
    )


def _is_ordered(spec: ChartSpec, enc: FieldEncoding) -> bool:
    if enc.type in (FieldType.QUANTITATIVE, FieldType.TEMPORAL):
        return True
    if enc.type is FieldType.ORDINAL:
        stats = spec.data.stats[enc.field]
        return stats.numeric is not None or stats.temporal is not None
    return False


def _is_temporal(spec: ChartSpec, enc: FieldEncoding) -> bool:
    return enc.type is FieldType.TEMPORAL or spec.data.stats[enc.field].temporal is not None


def _descending(enc: FieldEncoding) -> bool:
    domain = enc.scale.domain
    return domain is not None and domain[0] > domain[1]


def _conventional(enc: FieldEncoding, terms: tuple[str, ...]) -> bool:
    words = set(re.findall(r"[a-z]+", f"{enc.field} {enc.axis.title if enc.axis else ''}".lower()))
    return any(term.lower() in words for term in terms)


def _scale_ptr(layer: int, channel: str, *rest: str) -> str:
    return join_pointer("layers", layer, "encoding", channel, "scale", *rest)


def _explain(channel: str, temporal: bool) -> tuple[str, str]:
    if channel == "y":
        return (
            "The y-axis is upside down",
            "Larger values are drawn lower on this chart. Readers expect up to mean more, "
            "so a rise reads as a fall at a glance.",
        )
    if temporal:
        return (
            "Time runs right to left",
            "The x-axis puts later dates on the left. Readers expect time to run left to "
            "right, so the trend reads backwards.",
        )
    return (
        "The x-axis is reversed",
        "Larger values are drawn on the left. Readers expect values to grow to the "
        "right, so comparisons read backwards.",
    )


def check(spec: ChartSpec, settings: InvertedAxisSettings) -> list[Issue]:
    issues: list[Issue] = []
    for index, layer in enumerate(spec.layers):
        for channel in _CHANNELS:
            enc: FieldEncoding | None = getattr(layer.encoding, channel)
            if enc is None or not _is_ordered(spec, enc):
                continue
            if enc.scale.reverse == _descending(enc):
                continue  # not inverted, or reversed twice
            if _conventional(enc, settings.conventional_terms):
                continue

            temporal = _is_temporal(spec, enc)
            if channel == "y":
                strength = settings.y_strength
            else:
                strength = settings.time_strength if temporal else settings.x_strength
            confidence = min(
                spec.confidence_of(_scale_ptr(index, channel, "reverse")),
                spec.confidence_of(_scale_ptr(index, channel, "domain")),
            )
            title, explanation = _explain(channel, temporal)
            issues.append(
                Issue(
                    id=issue_id(RULE_ID, index, channel),
                    rule_id=RULE_ID,
                    strength=strength,
                    confidence=confidence,
                    title=title,
                    explanation=explanation,
                    evidence={
                        "layer": index,
                        "channel": channel,
                        "cause": "reverse" if enc.scale.reverse else "descending-domain",
                        "temporal": temporal,
                    },
                    regions=(AxisRegion(layer=index, channel=channel),),
                    fixable=True,
                )
            )
    return issues


def fix(editor: SpecEditor, issue: Issue, settings: InvertedAxisSettings) -> str | NotFixable:
    """Point the axis the conventional way: clear ``reverse`` and sort the domain."""
    layer = issue.evidence.get("layer")
    channel = issue.evidence.get("channel")
    if not isinstance(layer, int) or layer >= len(editor.spec.layers) or channel not in _CHANNELS:
        return NotFixable("The chart changed since this issue was found.")
    assert isinstance(channel, str)
    enc: FieldEncoding | None = getattr(editor.spec.layers[layer].encoding, channel)
    if enc is None:
        return NotFixable("The chart changed since this issue was found.")
    if enc.scale.reverse:
        editor.set(_scale_ptr(layer, channel, "reverse"), False)
    if enc.scale.domain is not None and _descending(enc):
        lo, hi = enc.scale.domain[1], enc.scale.domain[0]
        editor.set(_scale_ptr(layer, channel, "domain"), (lo, hi))
    return "Flip the y-axis so up means more" if channel == "y" else "Run the x-axis left to right"


RULE = Rule(
    id=RULE_ID,
    title="Inverted axis",
    rationale=(
        "Readers assume up means more and time runs left to right. A flipped axis makes "
        "a rise look like a fall, or the past look like the future."
    ),
    check=check,
    fix=fix,
    defaults=InvertedAxisSettings(),
)
