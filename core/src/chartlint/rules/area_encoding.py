"""Area-encoded values drawn with the wrong mapping: size proportional to radius.

When a value sets a marker's size, the honest mapping makes its *area* proportional to
the value, because area is what the eye compares. If the *radius* (or the side of a
square icon) is proportional instead, the area grows with the square of the value. A
bubble for 50 next to one for 10 then looks 25 times bigger, not 5 times.

This is the area half of the "3D or area-encoded distortion" rule. 3D effects can't be
expressed in Vega-Lite, so they wait for the image adapter (Stage 2).

**Strength** follows the same lie-factor shape as the truncated-axis rule. With values
from ``min`` to ``max``, the largest mark is drawn ``L = max / min`` times too large
relative to the smallest, and strength is ``1 − 1/L = 1 − min / max``. Equal values
can't be distorted, and a zero-sized mark makes the distortion unbounded (strength 1).
"""

from __future__ import annotations

from chartlint.analysis import NoSettings, NotFixable, Rule, SpecEditor, issue_id
from chartlint.spec import ChartPartRegion, ChartSpec, FieldType, Issue
from chartlint.spec.pointer import join_pointer

RULE_ID = "area-encoding"


def _size_ptr(layer: int, *rest: str) -> str:
    return join_pointer("layers", layer, "encoding", "size", *rest)


def check(spec: ChartSpec, settings: NoSettings) -> list[Issue]:
    issues: list[Issue] = []
    for index, layer in enumerate(spec.layers):
        size = layer.encoding.size
        if size is None or size.mapping == "area" or size.type is not FieldType.QUANTITATIVE:
            continue
        numeric = spec.data.stats[size.field].numeric
        if numeric is None or numeric.min < 0 or numeric.max <= 0:
            continue  # negative sizes have no area to compare
        strength = 1.0 - numeric.min / numeric.max
        if strength == 0:
            continue

        shape = "radius" if size.mapping == "radius" else "side length"
        if numeric.min > 0:
            true_ratio = numeric.max / numeric.min
            apparent = (
                f"The largest mark ({numeric.max:g}) looks {true_ratio**2:.3g}× the size of the "
                f"smallest ({numeric.min:g}), when it's really {true_ratio:.3g}×."
            )
        else:
            true_ratio = float("inf")
            apparent = "Small values shrink toward nothing much faster than they should."
        evidence: dict[str, float | int | str | bool] = {
            "layer": index,
            "mapping": size.mapping,
            "min": numeric.min,
            "max": numeric.max,
        }
        if numeric.min > 0:
            evidence["true_ratio"] = round(true_ratio, 3)
            evidence["apparent_ratio"] = round(true_ratio**2, 3)
        issues.append(
            Issue(
                id=issue_id(RULE_ID, index, "size"),
                rule_id=RULE_ID,
                strength=strength,
                confidence=min(
                    spec.confidence_of(_size_ptr(index)),
                    spec.confidence_of(join_pointer("data", "columns", size.field)),
                ),
                title=f"Marker {shape} is proportional to the value, not area",
                explanation=(
                    f"Each mark's {shape} grows with {size.field}, so its area grows with the "
                    f"square of {size.field}. People compare area, so differences look far "
                    f"bigger than they are. {apparent}"
                ),
                evidence=evidence,
                regions=(ChartPartRegion(part="plot"), ChartPartRegion(part="legend")),
                fixable=True,
            )
        )
    return issues


def fix(editor: SpecEditor, issue: Issue, settings: NoSettings) -> str | NotFixable:
    """Make the mark's area, not its radius, proportional to the value."""
    index = issue.evidence.get("layer")
    if not isinstance(index, int) or index >= len(editor.spec.layers):
        return NotFixable("The chart changed since this issue was found.")
    size = editor.spec.layers[index].encoding.size
    if size is None or size.mapping == "area":
        return NotFixable("The chart changed since this issue was found.")
    editor.set(_size_ptr(index, "mapping"), "area")
    return "Scale marker area, not radius, with the value"


RULE = Rule(
    id=RULE_ID,
    title="Area-encoded values",
    rationale=(
        "People judge a marker by its area. Making the radius proportional to the value "
        "squares every difference."
    ),
    check=check,
    fix=fix,
)
