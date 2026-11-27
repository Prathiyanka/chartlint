"""PROPOSAL SKETCH: ChartSpec and Issue schemas (see 0001-chartspec-and-issue.md).

This file is a design artifact, not library code. Nothing in ``core`` imports it. It is
linted and type-checked so the sketch stays honest, and ``python chartspec_sketch.py``
validates a few example specs. After review, the agreed version moves to
``core/src/chartlint/spec/`` with real tests.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from enum import StrEnum
from typing import Annotated, Final, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, JsonValue, model_validator

SPEC_VERSION: Final = "0.1"


class _Model(BaseModel):
    """Base for every schema model: immutable and strict about unknown keys."""

    model_config = ConfigDict(frozen=True, extra="forbid")


# ---------------------------------------------------------------------------------------
# Data
# ---------------------------------------------------------------------------------------

# Temporal values travel as ISO-8601 strings, so the JSON stays portable.
# The field's FieldType says how to interpret them.
Scalar = str | int | float | bool | None


class FieldType(StrEnum):
    QUANTITATIVE = "quantitative"
    TEMPORAL = "temporal"
    ORDINAL = "ordinal"
    NOMINAL = "nominal"


class Dataset(_Model):
    """Inline, columnar data. Every column has the same length."""

    columns: dict[str, tuple[Scalar, ...]]

    @model_validator(mode="after")
    def _equal_lengths(self) -> Dataset:
        lengths = {len(v) for v in self.columns.values()}
        if len(lengths) > 1:
            raise ValueError(f"columns have unequal lengths: {sorted(lengths)}")
        return self

    @property
    def n_rows(self) -> int:
        return next((len(v) for v in self.columns.values()), 0)


# ---------------------------------------------------------------------------------------
# Scales, axes, encodings
# ---------------------------------------------------------------------------------------


class ScaleType(StrEnum):
    LINEAR = "linear"
    LOG = "log"
    SQRT = "sqrt"
    TIME = "time"
    BAND = "band"  # discrete, equal spacing (bars)
    POINT = "point"  # discrete, equal spacing (lines/points)


class Scale(_Model):
    """*Effective* scale: adapters resolve each library's defaults into this."""

    type: ScaleType | None = None
    # Continuous domain. Temporal values are epoch milliseconds. None means unknown.
    domain: tuple[float, float] | None = None
    # Discrete domain order, for band and point scales.
    categories: tuple[str, ...] | None = None
    zero: bool | None = None
    reverse: bool = False
    # Output range, for example a color palette.
    range: tuple[str, ...] | None = None


class Axis(_Model):
    title: str | None = None  # None means no title is shown
    orient: Literal["left", "right", "top", "bottom"] | None = None
    labels: bool = True  # tick labels visible
    ticks: bool = True
    grid: bool = False


class FieldEncoding(_Model):
    field: str
    type: FieldType
    aggregate: Literal["sum", "mean", "median", "count", "min", "max"] | None = None
    scale: Scale = Field(default_factory=Scale)
    axis: Axis | None = None  # only for positional channels


class SizeEncoding(FieldEncoding):
    # The visual property the value is proportional to. Honest size encodings map value
    # to area. Mapping to radius or length makes differences look quadratically larger.
    mapping: Literal["area", "radius", "length"] = "area"


class Encoding(_Model):
    x: FieldEncoding | None = None
    y: FieldEncoding | None = None
    color: FieldEncoding | None = None
    size: SizeEncoding | None = None
    theta: FieldEncoding | None = None  # pie or donut slice angle

    def channels(self) -> dict[str, FieldEncoding]:
        pairs = {
            "x": self.x,
            "y": self.y,
            "color": self.color,
            "size": self.size,
            "theta": self.theta,
        }
        return {k: v for k, v in pairs.items() if v is not None}


# ---------------------------------------------------------------------------------------
# Marks and layers
# ---------------------------------------------------------------------------------------


class MarkType(StrEnum):
    BAR = "bar"
    LINE = "line"
    AREA = "area"
    POINT = "point"
    ARC = "arc"  # pie or donut
    RECT = "rect"  # heatmap


class Effects(_Model):
    """Visual effects outside Vega-Lite's vocabulary. Kept because they mislead."""

    three_d: bool = False
    # Perspective tilt in degrees. 0 means viewed straight on. None means unknown.
    tilt_degrees: float | None = None


class Mark(_Model):
    type: MarkType
    color: str | None = None  # constant color, when not encoded
    inner_radius: float | None = Field(default=None, ge=0)  # donut
    effects: Effects = Field(default_factory=Effects)


_REQUIRED_CHANNELS: dict[MarkType, frozenset[str]] = {
    MarkType.BAR: frozenset({"x", "y"}),
    MarkType.LINE: frozenset({"x", "y"}),
    MarkType.AREA: frozenset({"x", "y"}),
    MarkType.POINT: frozenset({"x", "y"}),
    MarkType.RECT: frozenset({"x", "y"}),
    MarkType.ARC: frozenset({"theta"}),
}


class Layer(_Model):
    mark: Mark
    encoding: Encoding
    name: str | None = None

    @model_validator(mode="after")
    def _required_channels(self) -> Layer:
        missing = _REQUIRED_CHANNELS[self.mark.type] - self.encoding.channels().keys()
        if missing:
            raise ValueError(f"{self.mark.type} mark requires channels: {sorted(missing)}")
        return self


class Resolve(_Model):
    """How layers share scales. A dual y-axis means independent y."""

    x: Literal["shared", "independent"] = "shared"
    y: Literal["shared", "independent"] = "shared"


class Size(_Model):
    width: float = Field(gt=0)  # pixels of the plot area
    height: float = Field(gt=0)

    @property
    def aspect_ratio(self) -> float:
        return self.width / self.height


# ---------------------------------------------------------------------------------------
# Provenance: where each value came from and how much to trust it
# ---------------------------------------------------------------------------------------


class ValueSource(StrEnum):
    EXPLICIT = "explicit"  # the author wrote it (set_ylim, scale.domain)
    DEFAULT = "default"  # resolved from the library's default behavior
    INFERRED = "inferred"  # computed by the adapter, e.g. matplotlib autoscale
    ESTIMATED = "estimated"  # read from pixels (Stage 2 image adapter)
    FIXED = "fixed"  # written by the Fixer


class FieldProvenance(_Model):
    source: ValueSource
    confidence: float = Field(default=1.0, ge=0, le=1)


class SourceKind(StrEnum):
    VEGA_LITE = "vega-lite"
    MATPLOTLIB = "matplotlib"
    PLOTLY = "plotly"
    IMAGE = "image"
    RECOMMENDER = "recommender"
    MANUAL = "manual"


# RFC 6901 JSON Pointer into the ChartSpec, e.g. "/layers/0/encoding/y/scale/domain".
JsonPointer = str


class SpecMeta(_Model):
    source: SourceKind
    # Sparse: a missing path means EXPLICIT with confidence 1.0.
    provenance: dict[JsonPointer, FieldProvenance] = Field(default_factory=dict)


# ---------------------------------------------------------------------------------------
# ChartSpec
# ---------------------------------------------------------------------------------------


class ChartSpec(_Model):
    spec_version: Literal["0.1"] = SPEC_VERSION
    title: str | None = None
    description: str | None = None
    data: Dataset
    layers: tuple[Layer, ...] = Field(min_length=1)
    resolve: Resolve = Field(default_factory=Resolve)
    size: Size
    meta: SpecMeta

    @model_validator(mode="after")
    def _fields_exist(self) -> ChartSpec:
        for i, layer in enumerate(self.layers):
            for channel, enc in layer.encoding.channels().items():
                if enc.field not in self.data.columns:
                    raise ValueError(
                        f"layers[{i}].{channel} references unknown field {enc.field!r}"
                    )
        return self


# ---------------------------------------------------------------------------------------
# Issues
# ---------------------------------------------------------------------------------------


class Severity(StrEnum):
    INFO = "info"  # worth knowing; not misleading on its own
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


SEVERITY_WEIGHT: dict[Severity, float] = {
    Severity.INFO: 0.0,
    Severity.LOW: 0.25,
    Severity.MEDIUM: 0.6,
    Severity.HIGH: 1.0,
}


# Regions are semantic (data space), not pixels. The web app maps them to pixels with
# Vega's scale functions, so highlights survive resizing and work on the corrected chart.
class AxisRegion(_Model):
    kind: Literal["axis"] = "axis"
    layer: int = Field(ge=0)
    channel: Literal["x", "y"]


class DataRangeRegion(_Model):
    """A band in data units, e.g. the hidden 0 to 95 strip below a truncated axis."""

    kind: Literal["data_range"] = "data_range"
    layer: int = Field(ge=0)
    channel: Literal["x", "y"]
    start: float
    end: float


class MarksRegion(_Model):
    """Specific marks, addressed by row index into the dataset."""

    kind: Literal["marks"] = "marks"
    layer: int = Field(ge=0)
    rows: tuple[int, ...]


class ChartPartRegion(_Model):
    kind: Literal["chart"] = "chart"
    part: Literal["whole", "plot", "title", "legend"]


class ImageBoxRegion(_Model):
    """Reserved for Stage 2 (image input). Coordinates normalized to the 0 to 1 range."""

    kind: Literal["image_box"] = "image_box"
    x0: float = Field(ge=0, le=1)
    y0: float = Field(ge=0, le=1)
    x1: float = Field(ge=0, le=1)
    y1: float = Field(ge=0, le=1)


Region = Annotated[
    AxisRegion | DataRangeRegion | MarksRegion | ChartPartRegion | ImageBoxRegion,
    Field(discriminator="kind"),
]

EvidenceValue = float | int | str | bool


class Issue(_Model):
    # Stable across re-runs, e.g. "truncated-y-axis:0:y". The UI keeps an issue selected
    # while what-if controls re-run the analysis.
    id: str
    rule_id: str
    analyzer: str = "rules"  # "rules", or "ml-classifier" in Stage 2
    severity: Severity
    # Continuous strength in the 0 to 1 range, defined per rule (e.g. a normalized lie
    # factor). It drives the score smoothly while severity stays a coarse label for people.
    magnitude: float = Field(ge=0, le=1)
    confidence: float = Field(default=1.0, ge=0, le=1)
    title: str
    explanation: str
    evidence: dict[str, EvidenceValue] = Field(default_factory=dict)
    regions: tuple[Region, ...] = ()
    fixable: bool = False


class Change(_Model):
    path: JsonPointer
    before: JsonValue
    after: JsonValue


class AppliedFix(_Model):
    issue_id: str
    rule_id: str
    description: str  # e.g. "Start the y-axis at 0"
    changes: tuple[Change, ...]


class AnalysisReport(_Model):
    spec_version: Literal["0.1"] = SPEC_VERSION
    issues: tuple[Issue, ...]
    score: float = Field(ge=0, le=1)
    corrected: ChartSpec | None = None
    fixes: tuple[AppliedFix, ...] = ()


def misleadingness_score(issues: Sequence[Issue]) -> float:
    """Noisy-OR aggregation: 1 - prod(1 - w*m*c).

    The result is bounded in [0, 1], is monotonic (adding an issue never lowers it),
    gives diminishing returns, and does not depend on issue order.
    """
    keep = 1.0
    for issue in issues:
        keep *= 1.0 - SEVERITY_WEIGHT[issue.severity] * issue.magnitude * issue.confidence
    return round(1.0 - keep, 4)


# ---------------------------------------------------------------------------------------
# Extension-point protocols (implementations arrive in later steps or stages)
# ---------------------------------------------------------------------------------------


class AdapterWarning(_Model):
    code: str  # e.g. "unsupported-call"
    message: str  # e.g. "ax.annotate(...) on line 12 was ignored"
    line: int | None = None


class AdapterResult(_Model):
    spec: ChartSpec
    warnings: tuple[AdapterWarning, ...] = ()


class InputAdapter(Protocol):
    kind: SourceKind

    def parse(self, source: str | bytes) -> AdapterResult: ...


class Analyzer(Protocol):
    name: str

    def analyze(self, spec: ChartSpec) -> list[Issue]: ...


class Rule(Protocol):
    id: str
    title: str

    def check(self, spec: ChartSpec) -> list[Issue]: ...

    def fix(self, spec: ChartSpec, issue: Issue) -> tuple[ChartSpec, AppliedFix] | None: ...


class Recommender(Protocol):
    def recommend(self, data: Dataset, goal: str) -> list[ChartSpec]: ...


# ---------------------------------------------------------------------------------------
# Examples: run this file to validate them
# ---------------------------------------------------------------------------------------


def _truncated_bar() -> ChartSpec:
    return ChartSpec(
        title="Quarterly sales",
        data=Dataset(columns={"quarter": ("Q1", "Q2", "Q3"), "sales": (96.0, 97.5, 99.0)}),
        layers=(
            Layer(
                mark=Mark(type=MarkType.BAR),
                encoding=Encoding(
                    x=FieldEncoding(field="quarter", type=FieldType.ORDINAL, axis=Axis()),
                    y=FieldEncoding(
                        field="sales",
                        type=FieldType.QUANTITATIVE,
                        scale=Scale(type=ScaleType.LINEAR, domain=(95.0, 100.0), zero=False),
                        axis=Axis(title="Sales ($M)"),
                    ),
                ),
            ),
        ),
        size=Size(width=400, height=300),
        meta=SpecMeta(source=SourceKind.VEGA_LITE),
    )


def _dual_axis() -> ChartSpec:
    def line(field: str, domain: tuple[float, float], orient: Literal["left", "right"]) -> Layer:
        return Layer(
            mark=Mark(type=MarkType.LINE),
            encoding=Encoding(
                x=FieldEncoding(field="year", type=FieldType.TEMPORAL, axis=Axis(title="Year")),
                y=FieldEncoding(
                    field=field,
                    type=FieldType.QUANTITATIVE,
                    scale=Scale(domain=domain),
                    axis=Axis(title=field, orient=orient),
                ),
            ),
        )

    return ChartSpec(
        data=Dataset(
            columns={
                "year": ("2020-01-01", "2021-01-01", "2022-01-01"),
                "revenue": (10.0, 12.0, 15.0),
                "headcount": (100.0, 101.0, 103.0),
            }
        ),
        layers=(line("revenue", (0, 16), "left"), line("headcount", (99, 104), "right")),
        resolve=Resolve(y="independent"),
        size=Size(width=600, height=300),
        meta=SpecMeta(
            source=SourceKind.MATPLOTLIB,
            provenance={
                "/layers/0/encoding/y/scale/domain": FieldProvenance(source=ValueSource.INFERRED),
            },
        ),
    )


def _pie() -> ChartSpec:
    return ChartSpec(
        data=Dataset(columns={"party": ("A", "B", "C"), "share": (45.0, 40.0, 30.0)}),
        layers=(
            Layer(
                mark=Mark(type=MarkType.ARC, effects=Effects(three_d=True, tilt_degrees=50)),
                encoding=Encoding(
                    theta=FieldEncoding(field="share", type=FieldType.QUANTITATIVE),
                    color=FieldEncoding(field="party", type=FieldType.NOMINAL),
                ),
            ),
        ),
        size=Size(width=300, height=300),
        meta=SpecMeta(
            source=SourceKind.IMAGE,
            provenance={
                "/data/columns/share": FieldProvenance(source=ValueSource.ESTIMATED, confidence=0.8)
            },
        ),
    )


def _main() -> None:
    examples = {"truncated_bar": _truncated_bar(), "dual_axis": _dual_axis(), "pie": _pie()}
    for name, spec in examples.items():
        again = ChartSpec.model_validate_json(spec.model_dump_json())
        assert again == spec, f"{name}: JSON round-trip changed the spec"
        print(f"ok  {name:14s} layers={len(spec.layers)} rows={spec.data.n_rows}")

    issue = Issue(
        id="truncated-y-axis:0:y",
        rule_id="truncated-y-axis",
        severity=Severity.HIGH,
        magnitude=0.8,
        title="Bar chart y-axis doesn't start at zero",
        explanation="Bars start at 95, so a 3% difference looks like a 3x difference.",
        evidence={"baseline": 95.0, "data_min": 96.0, "lie_factor": 3.1},
        regions=(DataRangeRegion(layer=0, channel="y", start=0, end=95),),
        fixable=True,
    )
    report = AnalysisReport(issues=(issue,), score=misleadingness_score([issue]))
    assert math.isclose(report.score, 0.8)
    assert AnalysisReport.model_validate_json(report.model_dump_json()) == report
    print(f"ok  report         score={report.score}")

    schema_bytes = len(str(ChartSpec.model_json_schema()))
    print(f"ok  json schema    ~{schema_bytes} chars")


if __name__ == "__main__":
    _main()
