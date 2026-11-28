"""Read what a live matplotlib Figure draws: the adapter for local use (pip package, CLI).

This module imports matplotlib, which is the optional ``chartlint[matplotlib]`` extra, and
it reads Figures that the user's own code built on their own machine. The public API
never uses it: it only ever sees source code, through
:mod:`chartlint.adapters.matplotlib_static`.

It reads the artists matplotlib keeps on each Axes (bar containers, lines, scatter
collections, pie wedges) plus the axis state: limits, whether they were set by hand or
autoscaled, inversion, log scales, labels, hidden ticks, twin axes and the plot's share
of the figure. Both adapters fill the same model (:mod:`._matplotlib_model`), so a chart
reads the same either way, apart from what only one side can see. For example, only
figure inspection sees data computed at runtime, and only the parser sees that marker
sizes were computed as ``v ** 2``.

Supported artists: ``bar``/``barh`` containers, ``plot`` lines, ``scatter`` collections and
``pie`` wedges. Everything else on the Axes (text, reference lines like ``axhline``,
images, fills) is ignored, and each kind is reported once as a notice.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterable, Sequence
from typing import TYPE_CHECKING, Any

from chartlint.adapters._matplotlib_model import (
    MplAxes,
    MplAxis,
    MplChart,
    MplSeries,
    _clean_label,
    build_spec,
)
from chartlint.adapters.base import AdapterError, AdapterResult
from chartlint.spec import DEFAULT_MAX_ROWS, Notice, Scalar, SourceKind

if TYPE_CHECKING:
    from matplotlib.axes import Axes
    from matplotlib.axis import Axis as MAxis
    from matplotlib.figure import Figure


def _scalar(value: Any) -> Scalar:
    """numpy scalars, datetimes and strings → plain JSON-friendly values."""
    if isinstance(value, dt.datetime | dt.date):
        return value.isoformat()
    if hasattr(value, "item"):  # numpy scalar (datetime64 gives datetime, or ns ints)
        if type(value).__name__ == "datetime64":
            return str(value.astype("datetime64[ms]")).replace(" ", "T")
        value = value.item()
        if isinstance(value, dt.datetime | dt.date):
            return value.isoformat()
    if isinstance(value, bool):
        return value
    if isinstance(value, int | float | str):
        return value
    return str(value)


def _list(values: Any) -> list[Any]:
    """matplotlib returns arrays typed as anything array-like; read them as a list."""
    return list(values)


def _is_datetime(value: Any) -> bool:
    if isinstance(value, dt.datetime | dt.date):
        return True
    return type(value).__name__ == "datetime64"


def _floats(values: Iterable[Any]) -> list[float]:
    return [float(v) for v in values]


def _category_names(axis: MAxis) -> dict[float, str] | None:
    """Position → category string, for an axis drawing categorical (string) data."""
    units = axis.get_units()  # type: ignore[no-untyped-call]
    mapping = getattr(units, "_mapping", None)  # matplotlib.category.UnitData
    if not mapping:
        return None
    return {float(position): str(name) for name, position in mapping.items()}


def _positions_to_values(positions: Sequence[float], axis: MAxis) -> list[Scalar]:
    names = _category_names(axis)
    if names is None:
        return [float(p) for p in positions]
    out: list[Scalar] = []
    for p in positions:
        name = names.get(float(round(p)))
        if name is None:
            raise AdapterError("unsupported", "bars aren't aligned with their categories")
        out.append(name)
    return out


def _axis_state(ax: Axes, which: str) -> MplAxis:
    axis: MAxis = ax.xaxis if which == "x" else ax.yaxis
    lo, hi = ax.get_xlim() if which == "x" else ax.get_ylim()
    autoscaled = ax.get_autoscalex_on() if which == "x" else ax.get_autoscaley_on()
    params = axis.get_tick_params(which="major")
    side = axis.get_label_position()  # "left", or "right" for a twinx axis
    no_ticks = len(axis.get_majorticklocs()) == 0
    return MplAxis(
        label=_clean_label(axis.get_label_text()),
        limits=(float(lo), float(hi)),
        # Autoscaled limits are still the limits drawn; "explicit" records who chose them.
        explicit=not autoscaled,
        inverted=False,  # get_xlim already reports an inverted axis as (hi, lo)
        log=(ax.get_xscale() if which == "x" else ax.get_yscale()) == "log",
        labels_hidden=no_ticks or not params.get(f"label{side}", True),
        ticks_hidden=no_ticks or not params.get(side, True),
    )


def _read_axes(ax: Axes, notices: list[Notice]) -> MplAxes:
    from matplotlib.collections import PathCollection
    from matplotlib.container import BarContainer
    from matplotlib.patches import Wedge

    out = MplAxes(
        x=_axis_state(ax, "x"),
        y=_axis_state(ax, "y"),
        title=_clean_label(ax.get_title()),
        plot_fraction=(float(ax.get_position().width), float(ax.get_position().height)),
    )
    ignored: set[str] = set()

    # Pie wedges aren't in a container; they're the Axes' Wedge patches, in order.
    wedges = [p for p in ax.patches if isinstance(p, Wedge)]
    if wedges:
        spans = [(w.theta2 - w.theta1) for w in wedges]
        total = sum(spans)
        labels = [_clean_label(w.get_label()) or str(i) for i, w in enumerate(wedges)]
        out.series.append(MplSeries("pie", list(labels), [s / total * 100 for s in spans]))
        return out

    bar_patches: set[int] = set()
    for container in ax.containers:
        if not isinstance(container, BarContainer):
            ignored.add(type(container).__name__)
            continue
        patches = list(container.patches)
        bar_patches.update(id(p) for p in patches)
        horizontal = getattr(container, "orientation", "vertical") == "horizontal"
        if horizontal:
            centers = [p.get_y() + p.get_height() / 2 for p in patches]
            categories = _positions_to_values(centers, ax.yaxis)
        else:
            centers = [p.get_x() + p.get_width() / 2 for p in patches]
            categories = _positions_to_values(centers, ax.xaxis)
        values = _floats(_list(container.datavalues))
        out.series.append(
            MplSeries(
                "barh" if horizontal else "bar",
                categories,
                values,
                label=_clean_label(container.get_label()),
            )
        )

    for line in ax.get_lines():
        if line.get_transform() != ax.transData:  # axhline/axvline: a reference line
            ignored.add("reference lines (axhline/axvline)")
            continue
        raw_x = _list(line.get_xdata(orig=True))
        temporal = bool(raw_x) and all(_is_datetime(v) for v in raw_x)
        xs = [_scalar(v) for v in raw_x]
        ys = _floats(_list(line.get_ydata(orig=False)))
        out.series.append(
            MplSeries("line", xs, ys, label=_clean_label(line.get_label()), x_temporal=temporal)
        )

    for collection in ax.collections:
        if not isinstance(collection, PathCollection):
            ignored.add(type(collection).__name__)
            continue
        offsets: Any = collection.get_offsets()
        xs_raw = [float(p[0]) for p in offsets]
        ys = [float(p[1]) for p in offsets]
        xs = _positions_to_values(xs_raw, ax.xaxis)
        series = MplSeries("scatter", xs, ys, label=_clean_label(collection.get_label()))
        sizes = _floats(_list(collection.get_sizes()))
        if len(sizes) == len(ys) and len(set(sizes)) > 1:
            series.sizes = sizes  # matplotlib's ``s`` is marker area, so mapping stays area
        out.series.append(series)

    others = [p for p in ax.patches if id(p) not in bar_patches]
    if others:
        ignored.add("shapes (patches)")
    if ax.texts:
        ignored.add("text annotations")
    if ax.images:
        ignored.add("images")
    for kind in sorted(ignored):
        notices.append(
            Notice(
                code="ignored-artist",
                level="info",
                message=(
                    f"Ignored {kind} on the chart; ChartLint reads bars, lines, points and pies."
                ),
            )
        )
    return out


def _groups(fig: Figure) -> list[list[Axes]]:
    """Primary Axes with their twinx partners (shared x, same box), in figure order."""
    groups: list[list[Axes]] = []
    for ax in fig.axes:
        if not ax.get_visible():
            continue
        for group in groups:
            host = group[0]
            same_box = list(host.get_position().bounds) == list(ax.get_position().bounds)
            if same_box and host.get_shared_x_axes().joined(host, ax):
                group.append(ax)
                break
        else:
            groups.append([ax])
    return groups


def _chart(group: list[Axes], size: tuple[float, float]) -> MplChart | None:
    notices: list[Notice] = []
    axes = [_read_axes(ax, notices) for ax in group]
    if not any(a.series for a in axes):
        return None
    drawn = [a for a in axes if a.series]
    return MplChart(axes=drawn, figsize=size, figsize_explicit=True, notices=notices)


def inspect_figure(fig: Figure, *, max_rows: int = DEFAULT_MAX_ROWS) -> list[AdapterResult]:
    """One AdapterResult per chart in ``fig``: each Axes, together with its twin axes.

    Axes with nothing ChartLint reads (empty, or only text) are skipped. Raises
    AdapterError if no Axes in the figure draws a supported chart.
    """
    width, height = (float(v) for v in fig.get_size_inches())
    results: list[AdapterResult] = []
    errors: list[AdapterError] = []
    for group in _groups(fig):
        chart = _chart(group, (width, height))
        if chart is None:
            continue
        try:
            results.append(build_spec(chart, max_rows=max_rows, source=SourceKind.MATPLOTLIB))
        except AdapterError as exc:
            errors.append(exc)
    if not results:
        if errors:
            raise errors[0]
        raise AdapterError("unsupported", "the figure has no bars, lines, points or pies")
    return results


def inspect_axes(ax: Axes, *, max_rows: int = DEFAULT_MAX_ROWS) -> AdapterResult:
    """The chart drawn on ``ax`` (and its twin axes, if any)."""
    figure: Any = ax.get_figure(root=True)
    if figure is None:
        raise AdapterError("invalid", "the Axes isn't attached to a figure")
    width, height = (float(v) for v in figure.get_size_inches())
    for group in _groups(figure):
        if ax in group:
            chart = _chart(group, (width, height))
            if chart is None:
                break
            return build_spec(chart, max_rows=max_rows, source=SourceKind.MATPLOTLIB)
    raise AdapterError("unsupported", "these Axes draw nothing ChartLint reads")
