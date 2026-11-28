"""Missing axis labels: the reader can't tell what is measured, or where the axis starts.

Three things can be missing from a positional axis, and they combine into one issue
per axis:

* **Tick labels on a value axis** (quantitative or temporal). Without them, the chart
  shows shapes but no amounts. If the axis also doesn't start at zero, the reader can't
  even tell that: a hidden baseline makes a 2% change look like a 50% one, and nothing
  on the chart gives it away. That's the "missing zero baseline" case, and it's the
  strongest.
* **Tick labels on a category axis.** The reader can't tell which bar is which, unless a
  color legend names the same field.
* **The title of a quantitative axis.** The reader sees numbers but not what they count
  or their unit. Temporal and category axes are usually self-explanatory, so their
  titles aren't required.

An axis with no ``Axis`` object at all is drawn with defaults (labels and a title), so it
isn't flagged. For layers that share a scale, the axis is drawn once, so only the first
layer with that channel is checked.

**Strength** combines the missing parts like independent problems:
``1 − Π(1 − sᵢ)``, using the per-part strengths from the settings.
"""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from chartlint.analysis import NotFixable, Rule, RuleSettings, SpecEditor, issue_id
from chartlint.spec import AxisRegion, ChartSpec, FieldEncoding, FieldType, Issue, Layer
from chartlint.spec.pointer import join_pointer

RULE_ID = "missing-axis-labels"
Channel = Literal["x", "y"]
_CHANNELS: tuple[Channel, ...] = ("x", "y")
_VALUE_TYPES = frozenset({FieldType.QUANTITATIVE, FieldType.TEMPORAL})


class MissingAxisLabelsSettings(RuleSettings):
    hidden_values_strength: float = Field(
        default=0.6, ge=0, le=1, description="Strength of hidden value labels."
    )
    hidden_baseline_strength: float = Field(
        default=0.85,
        ge=0,
        le=1,
        description="Strength of hidden value labels on an axis that doesn't start at zero.",
    )
    hidden_categories_strength: float = Field(
        default=0.5, ge=0, le=1, description="Strength of hidden category labels."
    )
    missing_title_strength: float = Field(
        default=0.3, ge=0, le=1, description="Strength of a value axis with no title."
    )


def _axes_to_check(spec: ChartSpec) -> list[tuple[int, Channel, Layer]]:
    """Each drawn axis once: per layer when independent, else the first layer using it."""
    out: list[tuple[int, Channel, Layer]] = []
    for channel in _CHANNELS:
        shared = getattr(spec.resolve, channel) == "shared"
        for index, layer in enumerate(spec.layers):
            if getattr(layer.encoding, channel) is None:
                continue
            out.append((index, channel, layer))
            if shared:
                break
    return sorted(out, key=lambda t: (t[0], t[1]))


def _baseline_hidden(enc: FieldEncoding) -> bool:
    domain = enc.scale.domain
    if enc.type is not FieldType.QUANTITATIVE or domain is None:
        return False
    lo, hi = min(domain), max(domain)
    return lo > 0 or hi < 0


def _legend_names_categories(layer: Layer, enc: FieldEncoding) -> bool:
    color = layer.encoding.color
    if color is None or color.field != enc.field:
        return False
    return color.legend is None or color.legend.visible


def _axis_ptr(layer: int, channel: str, *rest: str) -> str:
    return join_pointer("layers", layer, "encoding", channel, "axis", *rest)


def _combine(strengths: list[float]) -> float:
    remaining = 1.0
    for s in strengths:
        remaining *= 1.0 - s
    return 1.0 - remaining


def check(spec: ChartSpec, settings: MissingAxisLabelsSettings) -> list[Issue]:
    issues: list[Issue] = []
    for index, channel, layer in _axes_to_check(spec):
        enc: FieldEncoding = getattr(layer.encoding, channel)
        axis = enc.axis
        if axis is None:
            continue

        name = f"{channel}-axis"
        parts: list[float] = []
        sentences: list[str] = []
        values_axis = enc.type in _VALUE_TYPES
        labels_hidden = not axis.labels
        baseline_hidden = labels_hidden and _baseline_hidden(enc)
        title_missing = enc.type is FieldType.QUANTITATIVE and not (axis.title or "").strip()

        if labels_hidden and values_axis:
            if baseline_hidden:
                parts.append(settings.hidden_baseline_strength)
                sentences.append(
                    f"The {name} has no tick labels and doesn't start at zero, and nothing "
                    "on the chart says so. Small differences can look large."
                )
            else:
                parts.append(settings.hidden_values_strength)
                sentences.append(
                    f"The {name} has no tick labels, so the reader sees shapes but can't "
                    "read the values."
                )
        elif labels_hidden and not _legend_names_categories(layer, enc):
            parts.append(settings.hidden_categories_strength)
            sentences.append(
                f"The {name} has no labels, so the reader can't tell which mark is which."
            )
        if title_missing:
            parts.append(settings.missing_title_strength)
            sentences.append(f"The {name} has no title, so it doesn't say what is measured.")
        if not parts:
            continue

        if labels_hidden and title_missing:
            title = f"The {name} has no labels or title"
        elif labels_hidden:
            title = f"The {name} has no tick labels"
        else:
            title = f"The {name} has no title"
        issues.append(
            Issue(
                id=issue_id(RULE_ID, index, channel),
                rule_id=RULE_ID,
                strength=_combine(parts),
                confidence=spec.confidence_of(_axis_ptr(index, channel)),
                title=title,
                explanation=" ".join(sentences),
                evidence={
                    "layer": index,
                    "channel": channel,
                    "labels_hidden": labels_hidden,
                    "baseline_hidden": baseline_hidden,
                    "title_missing": title_missing,
                },
                regions=(AxisRegion(layer=index, channel=channel),),
                fixable=True,
            )
        )
    return issues


def fix(editor: SpecEditor, issue: Issue, settings: MissingAxisLabelsSettings) -> str | NotFixable:
    """Show the tick labels and ticks, and title a quantitative axis with its field name."""
    layer = issue.evidence.get("layer")
    channel = issue.evidence.get("channel")
    stale = NotFixable("The chart changed since this issue was found.")
    if not isinstance(layer, int) or layer >= len(editor.spec.layers) or channel not in _CHANNELS:
        return stale
    assert isinstance(channel, str)
    enc: FieldEncoding | None = getattr(editor.spec.layers[layer].encoding, channel)
    if enc is None or enc.axis is None:
        return stale

    done: list[str] = []
    if not enc.axis.labels:
        editor.set(_axis_ptr(layer, channel, "labels"), True)
        editor.set(_axis_ptr(layer, channel, "ticks"), True)
        done.append("tick labels")
    if enc.type is FieldType.QUANTITATIVE and not (enc.axis.title or "").strip():
        # Vega-Lite's own default title is the field name, so that's the honest choice.
        editor.set(_axis_ptr(layer, channel, "title"), enc.field)
        done.append("a title")
    if not done:
        return stale
    return f"Give the {channel}-axis {' and '.join(done)}"


RULE = Rule(
    id=RULE_ID,
    title="Missing axis labels",
    rationale=(
        "Without tick labels or a title, the reader can't tell what is measured, how "
        "much, or whether the axis starts at zero."
    ),
    check=check,
    fix=fix,
    defaults=MissingAxisLabelsSettings(),
)
