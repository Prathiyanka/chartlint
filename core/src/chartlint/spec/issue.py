"""Issues found by analyzers, and the chart regions they point at."""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Any, Literal, Self

from pydantic import Field, computed_field, model_validator

from chartlint.spec._base import StrictModel
from chartlint.spec.notice import EvidenceValue


class Severity(StrEnum):
    INFO = "info"  # worth knowing; not misleading on its own
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


#: Fixed lower bounds, checked from the top. Severity is *derived* from strength using
#: these, so the two can never disagree.
SEVERITY_THRESHOLDS: tuple[tuple[float, Severity], ...] = (
    (0.70, Severity.HIGH),
    (0.45, Severity.MEDIUM),
    (0.20, Severity.LOW),
)


def severity_for(strength: float) -> Severity:
    for lower_bound, severity in SEVERITY_THRESHOLDS:
        if strength >= lower_bound:
            return severity
    return Severity.INFO


# ---------------------------------------------------------------------------------------
# Regions: semantic (data space), not pixels. The UI maps them to pixels with Vega's
# scale functions, so highlights survive resizing and work on the corrected chart too.
# ---------------------------------------------------------------------------------------


class AxisRegion(StrictModel):
    kind: Literal["axis"] = "axis"
    layer: int = Field(ge=0)
    channel: Literal["x", "y"]


class DataRangeRegion(StrictModel):
    """A band in data units, e.g. the hidden 0 to 95 strip below a truncated axis."""

    kind: Literal["data_range"] = "data_range"
    layer: int = Field(ge=0)
    channel: Literal["x", "y"]
    start: float
    end: float

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        if self.start > self.end:
            raise ValueError("data_range start must be <= end")
        return self


class MarksRegion(StrictModel):
    """Specific marks, addressed by row index into the dataset."""

    kind: Literal["marks"] = "marks"
    layer: int = Field(ge=0)
    rows: tuple[Annotated[int, Field(ge=0)], ...] = Field(min_length=1)


class ChartPartRegion(StrictModel):
    kind: Literal["chart"] = "chart"
    part: Literal["whole", "plot", "title", "legend"]


class ImageBoxRegion(StrictModel):
    """Reserved for Stage 2 image input. Coordinates normalized to the 0 to 1 range."""

    kind: Literal["image_box"] = "image_box"
    x0: float = Field(ge=0, le=1)
    y0: float = Field(ge=0, le=1)
    x1: float = Field(ge=0, le=1)
    y1: float = Field(ge=0, le=1)

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        if self.x0 > self.x1 or self.y0 > self.y1:
            raise ValueError("image_box needs x0 <= x1 and y0 <= y1")
        return self


# Open for extension: new kinds (e.g. "annotation") can be added without touching these.
Region = Annotated[
    AxisRegion | DataRangeRegion | MarksRegion | ChartPartRegion | ImageBoxRegion,
    Field(discriminator="kind"),
]


# ---------------------------------------------------------------------------------------
# Issue
# ---------------------------------------------------------------------------------------


class Issue(StrictModel):
    # Stable across re-runs, by convention "{rule_id}:{layer}:{channel}". The UI keeps
    # an issue selected while what-if controls re-run the analysis.
    id: str = Field(min_length=1)
    rule_id: str = Field(min_length=1)
    analyzer: str = "rules"  # "rules", or "ml-classifier" in Stage 2
    # Continuous strength in the 0 to 1 range, defined per rule (e.g. a normalized lie
    # factor). This is the single source of truth: severity and score derive from it.
    strength: float = Field(ge=0, le=1)
    confidence: float = Field(default=1.0, ge=0, le=1)
    title: str = Field(min_length=1)
    explanation: str = Field(min_length=1)
    evidence: dict[str, EvidenceValue] = Field(default_factory=dict)
    regions: tuple[Region, ...] = ()
    fixable: bool = False

    @computed_field  # type: ignore[prop-decorator]
    @property
    def severity(self) -> Severity:
        return severity_for(self.strength)

    @model_validator(mode="before")
    @classmethod
    def _accept_only_consistent_severity(cls, data: Any) -> Any:
        """Allow a serialized ``severity`` to round-trip, but never let it disagree."""
        if not isinstance(data, dict) or "severity" not in data:
            return data
        data = dict(data)
        given = data.pop("severity")
        strength = data.get("strength")
        if isinstance(strength, int | float) and not isinstance(strength, bool):
            derived = severity_for(float(strength))
            if given != derived:
                raise ValueError(
                    f"severity {given!r} contradicts strength {strength} "
                    f"(which means {derived.value!r}); severity is derived, so omit it"
                )
        return data
