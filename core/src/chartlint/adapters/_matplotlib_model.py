"""What a matplotlib chart draws, and how that becomes a ChartSpec.

Both matplotlib adapters fill in the same small model: the static parser
(:mod:`chartlint.adapters.matplotlib_static`) reads it from source code, and figure
inspection (:mod:`chartlint.adapters.matplotlib_figure`) reads it from a live Figure. One
builder turns it into a ChartSpec, so the two can only differ in what they *read*, never
in how it's interpreted. That is what makes "both adapters give the same spec" testable.

Interpretation rules (matching matplotlib's defaults):

* **Axis limits.** Explicit limits (``set_ylim``) are used as given. Otherwise the limits
  are matplotlib's autoscale: the data extent plus a 5% margin on each side
  (``axes.xmargin``/``ymargin``), except that a margin never crosses a bar's baseline at
  zero (a "sticky edge"). Log axes take the margin in log space. A descending axis
  (``invert_yaxis``, or limits given high to low) becomes an ascending domain with
  ``reverse``, so the inversion is drawn even when the limits were autoscaled. Limits
  count as explicit only when set by hand, which figure inspection reads as autoscaling
  being off. A one-sided limit (``set_ylim(bottom=95)``) keeps the other end autoscaled
  from all the data, which matches matplotlib when it's called after plotting.
* **Categories.** String x values are categories, drawn evenly spaced. Whole-number
  strings like ``"2010"`` become integers on a discrete axis, so the time rules can see
  the gaps between years. Numbers are a continuous axis.
* **Field names** come from what the chart shows, since both adapters can see that: a
  series' ``label=``, else the axis label, else ``x``/``y``.
* **Plot size** is the axes' share of the figure (``figsize`` × 100 dpi × the subplot
  fractions), so the aspect ratio rule judges the drawn plot, not the whole canvas.
* **Pie** values are each wedge's share of the circle, in percent: matplotlib always
  normalizes a pie, so figure inspection can't see the raw values, and the parser matches.
"""

from __future__ import annotations

import math
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Literal

from chartlint.adapters.base import AdapterError, AdapterResult
from chartlint.spec import (
    DEFAULT_MAX_ROWS,
    Axis,
    ChartSpec,
    Dataset,
    Encoding,
    FieldEncoding,
    FieldProvenance,
    FieldType,
    Layer,
    Mark,
    MarkType,
    Notice,
    Resolve,
    Scalar,
    Scale,
    ScaleType,
    Size,
    SizeEncoding,
    SourceKind,
    SpecMeta,
    ValueSource,
    parse_iso_ms,
)
from chartlint.spec.pointer import join_pointer

SeriesKind = Literal["bar", "barh", "line", "scatter", "pie"]

DEFAULT_FIGSIZE = (6.4, 4.8)  # inches, rcParams["figure.figsize"]
DEFAULT_PLOT_FRACTION = (0.9 - 0.125, 0.88 - 0.11)  # rcParams["figure.subplot.*"]
DPI = 100.0  # pixels per inch for Size; only the aspect ratio matters to the rules
MARGIN = 0.05  # rcParams["axes.xmargin"] and ["axes.ymargin"]
BAR_WIDTH = 0.8

_WHOLE = re.compile(r"^-?\d+$")


@dataclass
class MplSeries:
    kind: SeriesKind
    x: list[Scalar]  # categories or positions; for barh, the categories on the y-axis
    y: list[float]  # values (bar heights, line/point y, pie shares)
    label: str | None = None
    sizes: list[float] | None = None  # scatter marker sizes, when they vary
    size_mapping: Literal["area", "radius", "length"] = "area"
    size_label: str | None = None
    x_temporal: bool = False  # x values are dates on a continuous time axis


@dataclass
class MplAxis:
    label: str | None = None
    # As set, in matplotlib's order; a None end is autoscaled (``set_ylim(bottom=95)``).
    limits: tuple[float | None, float | None] | None = None
    explicit: bool = False  # set by set_xlim/ylim rather than autoscale
    inverted: bool = False  # invert_xaxis/yaxis flips whatever the limits are
    log: bool = False
    labels_hidden: bool = False
    ticks_hidden: bool = False


@dataclass
class MplAxes:
    series: list[MplSeries] = field(default_factory=list)
    x: MplAxis = field(default_factory=MplAxis)
    y: MplAxis = field(default_factory=MplAxis)
    title: str | None = None
    plot_fraction: tuple[float, float] = DEFAULT_PLOT_FRACTION


@dataclass
class MplChart:
    """One chart: a primary Axes and any twins sharing its x-axis."""

    axes: list[MplAxes]
    figsize: tuple[float, float] = DEFAULT_FIGSIZE
    figsize_explicit: bool = False
    notices: list[Notice] = field(default_factory=list)


def _clean_label(label: object) -> str | None:
    """matplotlib marks "no label" with a leading underscore (e.g. ``_child0``)."""
    if not isinstance(label, str) or not label.strip() or label.startswith("_"):
        return None
    return label


# --- autoscale ------------------------------------------------------------------------


def _extent(values: Sequence[float]) -> tuple[float, float] | None:
    finite = [v for v in values if math.isfinite(v)]
    return (min(finite), max(finite)) if finite else None


def autoscale(
    extent: tuple[float, float], *, log: bool = False, sticky: Sequence[float] = ()
) -> tuple[float, float]:
    """matplotlib's default view limits for a data extent: 5% margins, sticky edges."""
    lo, hi = extent
    if log:
        if lo <= 0:
            raise AdapterError("unsupported", "log axes need positive values")
        llo, lhi = math.log10(lo), math.log10(hi)
        span = lhi - llo
        return 10 ** (llo - MARGIN * span), 10 ** (lhi + MARGIN * span)
    span = hi - lo
    if span == 0:  # matplotlib's nonsingular expansion for a single value
        pad = abs(lo) * 0.05 if lo else 0.05
        return lo - pad, hi + pad
    new_lo, new_hi = lo - MARGIN * span, hi + MARGIN * span
    for edge in sticky:  # a margin can't push past a sticky edge it started on
        if lo >= edge > new_lo:
            new_lo = edge
        if hi <= edge < new_hi:
            new_hi = edge
    return new_lo, new_hi


def _value_extent(axes: MplAxes, axis: Literal["x", "y"]) -> tuple[tuple[float, float], bool]:
    """The data extent of an axis's values and whether bars pin it at zero."""
    values: list[float] = []
    sticky = False
    for s in axes.series:
        value_axis = "x" if s.kind == "barh" else "y"
        if axis == value_axis and s.kind in ("bar", "barh"):
            values.extend([*s.y, 0.0])
            sticky = True
        elif axis == value_axis:
            values.extend(s.y)
        elif all(_is_number(v) for v in s.x):
            positions = [float(v) for v in s.x if isinstance(v, int | float)]
            if s.kind in ("bar", "barh"):  # bars span their width around each position
                half = BAR_WIDTH / 2
                values.extend([*(p - half for p in positions), *(p + half for p in positions)])
            else:
                values.extend(positions)
    extent = _extent(values)
    if extent is None:
        raise AdapterError("unsupported", "an axis has no numeric data")
    return extent, sticky


def _is_number(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


# --- categories -----------------------------------------------------------------------


def _categories(values: Sequence[Scalar]) -> tuple[list[Scalar], FieldType]:
    """Strings are evenly spaced categories; whole-number strings become years etc."""
    if all(_is_number(v) for v in values):
        return list(values), FieldType.QUANTITATIVE
    if all(isinstance(v, str) for v in values):
        strings = [str(v) for v in values]
        if all(_WHOLE.match(v) for v in strings):
            return [int(v) for v in strings], FieldType.ORDINAL
        if all(parse_iso_ms(v) is not None for v in strings):
            return list(strings), FieldType.ORDINAL
        return list(strings), FieldType.NOMINAL
    raise AdapterError("unsupported", "x values mix text and numbers")


# --- building -------------------------------------------------------------------------


class _Names:
    def __init__(self) -> None:
        self.taken: set[str] = set()

    def new(self, *candidates: str | None) -> str:
        base = next((c for c in candidates if c), "value")
        name, n = base, 2
        while name in self.taken:
            name, n = f"{base}_{n}", n + 1
        self.taken.add(name)
        return name


def build_spec(
    chart: MplChart, *, max_rows: int = DEFAULT_MAX_ROWS, source: SourceKind = SourceKind.MATPLOTLIB
) -> AdapterResult:
    if not chart.axes or not any(a.series for a in chart.axes):
        raise AdapterError("unsupported", "the figure has nothing drawn that ChartLint reads")
    series = [s for a in chart.axes for s in a.series]
    lengths = {len(s.x) for s in series}
    if len(lengths) > 1:
        raise AdapterError(
            "unsupported", "series with different numbers of points can't be combined yet"
        )
    if any(s.kind == "pie" for s in series) and len(series) > 1:
        raise AdapterError("unsupported", "a pie can't share a chart with other series")

    names = _Names()
    columns: dict[str, list[Scalar]] = {}
    provenance: dict[str, FieldProvenance] = {}
    layers: list[Layer] = []
    primary = chart.axes[0]
    x_field_by_values: dict[tuple[object, ...], tuple[str, FieldType]] = {}

    def x_column(values: list[Scalar], label: str | None, temporal: bool) -> tuple[str, FieldType]:
        if temporal:
            drawn, field_type = list(values), FieldType.TEMPORAL
        else:
            drawn, field_type = _categories(values)
        key = tuple(drawn)
        if key not in x_field_by_values:
            name = names.new(label, "x")
            columns[name] = drawn
            x_field_by_values[key] = (name, field_type)
        return x_field_by_values[key]

    def axis_spec(axis: MplAxis, title_fallback: str | None = None) -> Axis:
        return Axis(
            title=axis.label or title_fallback,
            labels=not axis.labels_hidden,
            ticks=not axis.ticks_hidden,
        )

    def value_scale(axes: MplAxes, axis_name: Literal["x", "y"]) -> tuple[Scale, ValueSource]:
        axis = axes.x if axis_name == "x" else axes.y
        extent, sticky = _value_extent(axes, axis_name)
        auto: tuple[float, float] | None = None
        if axis.limits is None or None in axis.limits:
            auto = autoscale(extent, log=axis.log, sticky=(0.0,) if sticky else ())
        if axis.limits is None:
            assert auto is not None
            domain = auto
        else:
            lo_set, hi_set = axis.limits
            # A one-sided limit keeps the autoscaled other end, as matplotlib does.
            domain = (
                lo_set if lo_set is not None else (auto[0] if auto else 0.0),
                hi_set if hi_set is not None else (auto[1] if auto else 1.0),
            )
        if axis.inverted:
            domain = (domain[1], domain[0])
        lo, hi = min(domain), max(domain)
        # A descending axis is stored as an ascending domain drawn in reverse, so the
        # inversion survives rendering even when the limits themselves were autoscaled.
        reverse = domain[0] > domain[1]
        source = ValueSource.EXPLICIT if axis.explicit else ValueSource.INFERRED
        scale = Scale(
            type=ScaleType.LOG if axis.log else None,
            domain=(lo, hi),
            reverse=reverse,
            # Rendering hint: Vega-Lite redraws inferred domains itself, so tell it whether
            # matplotlib's autoscale reached zero (bars) or hugged the data (lines).
            zero=None if axis.log else (lo <= 0 <= hi),
        )
        return scale, source

    for axes_index, axes in enumerate(chart.axes):
        twin = axes_index > 0
        for s in axes.series:
            index = len(layers)

            def ptr(*tokens: str, index: int = index) -> str:
                return join_pointer("layers", index, "encoding", *tokens)

            if s.kind == "pie":
                theta_name = names.new("share")
                label_name = names.new("label")
                columns[theta_name] = list(s.y)
                columns[label_name] = [str(v) for v in s.x]
                layers.append(
                    Layer(
                        mark=Mark(type=MarkType.ARC),
                        encoding=Encoding(
                            theta=FieldEncoding(field=theta_name, type=FieldType.QUANTITATIVE),
                            color=FieldEncoding(field=label_name, type=FieldType.NOMINAL),
                        ),
                    )
                )
                continue

            horizontal = s.kind == "barh"
            cat_axis, val_axis = (axes.y, axes.x) if horizontal else (axes.x, axes.y)
            cat_name, cat_type = x_column(s.x, cat_axis.label, s.x_temporal)
            value_name = names.new(s.label, val_axis.label if len(axes.series) == 1 else None, "y")
            columns[value_name] = [float(v) for v in s.y]

            cat_channel: Literal["x", "y"] = "y" if horizontal else "x"
            val_channel: Literal["x", "y"] = "x" if horizontal else "y"
            cat_scale = Scale()
            if cat_type is FieldType.QUANTITATIVE:
                cat_scale, cat_source = value_scale(axes, cat_channel)
                provenance[ptr(cat_channel, "scale", "domain")] = FieldProvenance(source=cat_source)
            else:
                limits = cat_axis.limits
                descending = (
                    limits is not None
                    and limits[0] is not None
                    and limits[1] is not None
                    and limits[0] > limits[1]
                )
                if cat_axis.inverted != descending:  # an inverted category axis
                    cat_scale = Scale(reverse=True)
            val_scale, val_source = value_scale(axes, val_channel)
            provenance[ptr(val_channel, "scale", "domain")] = FieldProvenance(source=val_source)

            cat_enc = FieldEncoding(
                field=cat_name,
                type=cat_type,
                scale=cat_scale,
                axis=axis_spec(cat_axis),
            )
            val_axis_spec = axis_spec(val_axis)
            if twin:
                val_axis_spec = val_axis_spec.model_copy(update={"orient": "right"})
            elif len(chart.axes) > 1:
                val_axis_spec = val_axis_spec.model_copy(update={"orient": "left"})
            val_enc = FieldEncoding(
                field=value_name, type=FieldType.QUANTITATIVE, scale=val_scale, axis=val_axis_spec
            )
            size = None
            if s.sizes is not None:
                size_name = names.new(s.size_label, "size")
                columns[size_name] = list(s.sizes)
                size = SizeEncoding(
                    field=size_name, type=FieldType.QUANTITATIVE, mapping=s.size_mapping
                )
            mark = {
                "bar": MarkType.BAR,
                "barh": MarkType.BAR,
                "line": MarkType.LINE,
                "scatter": MarkType.POINT,
            }[s.kind]
            encoding = Encoding(
                **{cat_channel: cat_enc, val_channel: val_enc},  # type: ignore[arg-type]
                size=size,
            )
            layers.append(Layer(mark=Mark(type=mark), encoding=encoding, name=s.label))

    width = chart.figsize[0] * DPI * primary.plot_fraction[0]
    height = chart.figsize[1] * DPI * primary.plot_fraction[1]
    if any(s.kind == "pie" for s in series):  # pie() sets aspect="equal": a square box
        width = height = min(width, height)
    if not chart.figsize_explicit:
        provenance["/size/width"] = FieldProvenance(source=ValueSource.DEFAULT)
        provenance["/size/height"] = FieldProvenance(source=ValueSource.DEFAULT)

    try:
        spec = ChartSpec(
            title=primary.title,
            data=Dataset.from_columns(columns, max_rows=max_rows),
            layers=tuple(layers),
            resolve=Resolve(y="independent" if len(chart.axes) > 1 else "shared"),
            size=Size(width=width, height=height),
            meta=SpecMeta(source=source, provenance=provenance),
        )
    except ValueError as exc:  # pydantic ValidationError is a ValueError
        raise AdapterError("invalid", f"the chart can't be represented: {exc}") from exc
    notices = list(chart.notices)
    sampling = spec.data.sampling_notice()
    if sampling is not None:
        notices.append(sampling)
    return AdapterResult(spec=spec, notices=tuple(notices))
