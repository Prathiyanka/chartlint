"""ChartSpec: the normalized, Vega-Lite-flavored chart representation.

Values are *effective* values: adapters resolve their library's defaults, so
``Scale.domain`` is the domain that is actually drawn. Provenance (``meta.provenance``)
records where each value came from.
"""

from __future__ import annotations

from enum import StrEnum
from typing import ClassVar, Literal, Self

from pydantic import Field, JsonValue, model_validator

from chartlint.spec._base import StrictModel
from chartlint.spec.data import Dataset
from chartlint.spec.pointer import (
    JsonPointer,
    PointerError,
    is_within,
    resolve_pointer,
    split_pointer,
)
from chartlint.spec.provenance import EXPLICIT_PROVENANCE, FieldProvenance

SPEC_VERSION: Literal["0.1"] = "0.1"

VegaLiteProps = dict[str, JsonValue]


class _Passthrough(StrictModel):
    """Carries Vega-Lite properties ChartLint doesn't model, so rendering round-trips.

    Rules never read ``vl_passthrough``. ``VL_RESERVED`` lists keys that must *not* travel
    here: keys we model, plus semantic keys that change what is drawn (e.g.
    ``domainMin``). Adapters must lower those into modeled fields or reject them, so
    passthrough can't hide a misleading setting from the rules.
    """

    VL_RESERVED: ClassVar[frozenset[str]] = frozenset()

    vl_passthrough: VegaLiteProps = Field(default_factory=dict)

    @model_validator(mode="after")
    def _check_passthrough(self) -> Self:
        clash = self.vl_passthrough.keys() & type(self).VL_RESERVED
        if clash:
            raise ValueError(
                f"vl_passthrough on {type(self).__name__} cannot carry {sorted(clash)}; "
                "these affect analysis and must be modeled fields"
            )
        return self


# ---------------------------------------------------------------------------------------
# Scales, axes, encodings
# ---------------------------------------------------------------------------------------


class FieldType(StrEnum):
    QUANTITATIVE = "quantitative"
    TEMPORAL = "temporal"
    ORDINAL = "ordinal"
    NOMINAL = "nominal"


class ScaleType(StrEnum):
    LINEAR = "linear"
    LOG = "log"
    SQRT = "sqrt"
    TIME = "time"
    BAND = "band"  # discrete, equal spacing (bars)
    POINT = "point"  # discrete, equal spacing (lines/points)


class Scale(_Passthrough):
    VL_RESERVED = frozenset(
        {"type", "domain", "domainMin", "domainMax", "domainMid", "domainRaw", "zero"}
        | {"reverse", "range"}
    )

    type: ScaleType | None = None
    # Effective continuous domain (temporal values in epoch ms). None means unknown.
    domain: tuple[float, float] | None = None
    # Discrete domain order for band and point scales.
    categories: tuple[str, ...] | None = None
    zero: bool | None = None
    reverse: bool = False
    range: tuple[str, ...] | None = None  # output range, e.g. a color palette


class Axis(_Passthrough):
    VL_RESERVED = frozenset({"title", "orient", "labels", "ticks", "grid"})

    title: str | None = None  # None means no title is shown
    orient: Literal["left", "right", "top", "bottom"] | None = None
    labels: bool = True  # tick labels visible
    ticks: bool = True
    grid: bool = False


class Legend(_Passthrough):
    VL_RESERVED = frozenset({"title"})

    title: str | None = None  # None means no title is shown
    visible: bool = True  # False when the legend is hidden (Vega-Lite ``legend: null``)


class FieldEncoding(_Passthrough):
    VL_RESERVED = frozenset(
        {
            "field",
            "type",
            "aggregate",
            "scale",
            "axis",
            "legend",
            "title",
            "bin",
            "timeUnit",
            "sort",
        }
    )

    field: str
    type: FieldType
    aggregate: Literal["sum", "mean", "median", "count", "min", "max"] | None = None
    scale: Scale = Field(default_factory=Scale)
    axis: Axis | None = None  # positional channels only
    legend: Legend | None = None  # color and size only; None means the default legend


class SizeEncoding(FieldEncoding):
    # The visual property the value is proportional to. Honest size encodings map value
    # to area. Mapping to radius or length makes differences look quadratically larger.
    mapping: Literal["area", "radius", "length"] = "area"


CHANNELS = ("x", "y", "color", "size", "theta")


class Encoding(_Passthrough):
    """Unmodeled channels (tooltip, opacity, detail, ...) go in ``vl_passthrough``."""

    VL_RESERVED = frozenset(
        {*CHANNELS, "x2", "y2", "theta2", "radius", "radius2", "fill", "stroke"}
    )

    x: FieldEncoding | None = None
    y: FieldEncoding | None = None
    color: FieldEncoding | None = None
    size: SizeEncoding | None = None
    theta: FieldEncoding | None = None  # pie or donut slice angle

    @model_validator(mode="after")
    def _check_guides(self) -> Self:
        for name in ("color", "size", "theta"):
            enc = getattr(self, name)
            if enc is not None and enc.axis is not None:
                raise ValueError(f"encoding.{name} can't have an axis; axes are for x and y")
        for name in ("x", "y", "theta"):
            enc = getattr(self, name)
            if enc is not None and enc.legend is not None:
                raise ValueError(f"encoding.{name} can't have a legend")
        return self

    def channels(self) -> dict[str, FieldEncoding]:
        """The channels that are set, keyed by name."""
        found = {name: getattr(self, name) for name in CHANNELS}
        return {k: v for k, v in found.items() if v is not None}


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


POLAR_MARKS = frozenset({MarkType.ARC})

_REQUIRED: dict[MarkType, frozenset[str]] = {
    MarkType.BAR: frozenset({"x", "y"}),
    MarkType.LINE: frozenset({"x", "y"}),
    MarkType.AREA: frozenset({"x", "y"}),
    MarkType.POINT: frozenset({"x", "y"}),
    MarkType.RECT: frozenset({"x", "y"}),
    MarkType.ARC: frozenset({"theta"}),
}
_FORBIDDEN_POLAR = frozenset({"x", "y"})
_FORBIDDEN_CARTESIAN = frozenset({"theta"})


class Effects(StrictModel):
    """Visual effects outside Vega-Lite's vocabulary. Kept because they mislead."""

    three_d: bool = False
    tilt_degrees: float | None = Field(default=None, ge=0, le=90)  # 0 means straight on


class Mark(_Passthrough):
    VL_RESERVED = frozenset({"type", "color", "fill", "innerRadius"})

    type: MarkType
    color: str | None = None  # constant color, when not encoded
    inner_radius: float | None = Field(default=None, ge=0)  # donut
    effects: Effects = Field(default_factory=Effects)

    @property
    def is_polar(self) -> bool:
        return self.type in POLAR_MARKS


class Layer(_Passthrough):
    VL_RESERVED = frozenset(
        {"mark", "encoding", "name", "data", "transform", "layer", "width", "height"} | {"resolve"}
    )

    mark: Mark
    encoding: Encoding
    name: str | None = None

    @model_validator(mode="after")
    def _check_channels(self) -> Self:
        present = self.encoding.channels().keys()
        missing = _REQUIRED[self.mark.type] - present
        if missing:
            raise ValueError(f"{self.mark.type} mark requires channels {sorted(missing)}")
        forbidden = (_FORBIDDEN_POLAR if self.mark.is_polar else _FORBIDDEN_CARTESIAN) & present
        if forbidden:
            raise ValueError(f"{self.mark.type} mark cannot use channels {sorted(forbidden)}")
        return self


class Resolve(StrictModel):
    """How layers share scales. A dual y-axis is ``y="independent"``."""

    x: Literal["shared", "independent"] = "shared"
    y: Literal["shared", "independent"] = "shared"


class Size(StrictModel):
    width: float = Field(gt=0)  # pixels of the plot area
    height: float = Field(gt=0)

    @property
    def aspect_ratio(self) -> float:
        return self.width / self.height


# ---------------------------------------------------------------------------------------
# Metadata and the spec itself
# ---------------------------------------------------------------------------------------


class SourceKind(StrEnum):
    VEGA_LITE = "vega-lite"
    MATPLOTLIB = "matplotlib"
    PLOTLY = "plotly"
    IMAGE = "image"
    RECOMMENDER = "recommender"
    MANUAL = "manual"


class SpecMeta(StrictModel):
    source: SourceKind
    # Sparse. An entry covers its pointer and everything under it, and the longest
    # matching prefix wins. Fields with no entry count as explicit with confidence 1.0.
    provenance: dict[JsonPointer, FieldProvenance] = Field(default_factory=dict)


class ChartSpec(_Passthrough):
    VL_RESERVED = frozenset(
        {"data", "datasets", "layer", "mark", "encoding", "transform", "width", "height"}
        | {"title", "description", "resolve", "facet", "repeat", "spec"}
        | {"concat", "hconcat", "vconcat"}
    )

    spec_version: Literal["0.1"] = SPEC_VERSION
    title: str | None = None
    description: str | None = None
    data: Dataset
    layers: tuple[Layer, ...] = Field(min_length=1)
    resolve: Resolve = Field(default_factory=Resolve)
    size: Size
    meta: SpecMeta
    # Whole Vega-Lite layers ChartLint doesn't model (e.g. text annotations). They're
    # drawn on top unchanged and are NOT analyzed; adapters emit a notice when they're used.
    vl_unmodeled_layers: tuple[VegaLiteProps, ...] = ()

    @model_validator(mode="after")
    def _check_fields_exist(self) -> Self:
        for i, layer in enumerate(self.layers):
            for channel, enc in layer.encoding.channels().items():
                if enc.field not in self.data.columns:
                    raise ValueError(
                        f"layers[{i}].encoding.{channel} references unknown field {enc.field!r}"
                    )
        return self

    @model_validator(mode="after")
    def _check_coordinate_system(self) -> Self:
        if len({layer.mark.is_polar for layer in self.layers}) > 1:
            raise ValueError("cannot mix polar (arc) and cartesian layers in one chart")
        return self

    @model_validator(mode="after")
    def _check_resolve(self) -> Self:
        for axis in ("x", "y"):
            if getattr(self.resolve, axis) == "independent":
                count = sum(getattr(layer.encoding, axis) is not None for layer in self.layers)
                if count < 2:
                    raise ValueError(
                        f"resolve.{axis}='independent' needs at least 2 layers with "
                        f"an {axis} encoding, found {count}"
                    )
        return self

    @model_validator(mode="after")
    def _check_provenance_resolves(self) -> Self:
        for pointer in self.meta.provenance:
            tokens = split_pointer(pointer)
            if not tokens or tokens[0] == "meta":
                raise ValueError(f"provenance pointer {pointer!r} must address chart content")
            try:
                value = resolve_pointer(self, pointer)
            except PointerError:
                raise ValueError(f"provenance pointer {pointer!r} does not resolve") from None
            if value is None:
                raise ValueError(f"provenance pointer {pointer!r} points at an unset (None) field")
        return self

    # --- helpers ----------------------------------------------------------------------

    def provenance_of(self, pointer: JsonPointer) -> FieldProvenance:
        """Provenance of the most specific entry covering ``pointer``, else explicit (1.0)."""
        best: tuple[int, FieldProvenance] | None = None
        for key, prov in self.meta.provenance.items():
            if is_within(pointer, key):
                depth = len(split_pointer(key))
                if best is None or depth > best[0]:
                    best = (depth, prov)
        return best[1] if best else EXPLICIT_PROVENANCE

    def confidence_of(self, pointer: JsonPointer) -> float:
        return self.provenance_of(pointer).confidence

    @property
    def has_dual_y(self) -> bool:
        return self.resolve.y == "independent"
