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

**The fix indexes the series.** Each series is divided by its first value (in x order)
and multiplied by 100, and all of them are drawn as lines on one shared y-axis, colored by
series. Then a 1% change looks the same in every series, and the author has no scale left
to choose. Indexing is declined, and the fix falls back to starting every independent
y-axis at zero, when it isn't meaningful or can't be done faithfully:

* a series' first value is zero or negative, or the series crosses zero (a ratio to the
  first value then means nothing, or flips sign),
* the series don't share one x field, a layer splits its series by color, or there are
  layers ChartLint doesn't model,

(Aggregated series are fine: adapters aggregate before building the spec, so the dataset
already holds the drawn values, and the indexed layer draws them without re-aggregating.)
* the data is a sample of a larger dataset, so the full-data statistics of the indexed
  values couldn't be kept truthful.

The fallback keeps each line's height proportional to its value, which is honest though
less readable. The fix's description says which of the two was applied, and why.
"""

from __future__ import annotations

from dataclasses import dataclass

from pydantic import Field

from chartlint.analysis import NotFixable, Rule, RuleSettings, SpecEditor, issue_id
from chartlint.spec import (
    Axis,
    AxisRegion,
    ChartSpec,
    Dataset,
    Encoding,
    FieldEncoding,
    FieldType,
    Issue,
    Layer,
    Legend,
    Mark,
    MarkType,
    Resolve,
    Scalar,
    Scale,
    ScaleType,
    parse_iso_ms,
)
from chartlint.spec.pointer import join_pointer

RULE_ID = "dual-axis-mismatch"


class DualAxisMismatchSettings(RuleSettings):
    min_mismatch: float = Field(
        default=0.2,
        ge=0,
        lt=1,
        description="How different the two axes' zoom must be before it's flagged (0 to 1).",
    )


INDEX_BASE = 100.0
INDEX_AXIS_TITLE = "Index (first value = 100)"
LEGEND_TITLE = "Series (indexed)"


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


@dataclass(frozen=True)
class _Indexed:
    data: Dataset
    layer: Layer
    names: tuple[str, ...]


def _x_key(value: Scalar, field_type: FieldType, row: int) -> tuple[float, int]:
    """Sort key for "first in x order": time or number when possible, else row order."""
    if isinstance(value, str) and field_type is FieldType.TEMPORAL:
        ms = parse_iso_ms(value)
        if ms is not None:
            return (ms, row)
    if isinstance(value, int | float) and not isinstance(value, bool):
        return (float(value), row)
    return (float(row), row)


def _unique(name: str, taken: set[str]) -> str:
    while name in taken:
        name += "_"
    taken.add(name)
    return name


def _index(spec: ChartSpec, axes: list[_Axis]) -> _Indexed | str:
    """Build the indexed one-axis chart, or return why indexing isn't possible."""
    if spec.data.is_sampled:
        return "the chart shows a sample of a larger dataset"
    if spec.vl_unmodeled_layers or len(axes) != len(spec.layers):
        return "the chart has layers that aren't series on the two axes"
    xs = [layer.encoding.x for layer in spec.layers]
    x = xs[0]
    if x is None or any(other is None or other.field != x.field for other in xs):
        return "the series don't share one x field"
    if any(layer.encoding.color is not None for layer in spec.layers):
        return "a layer splits its series by color"

    x_values = spec.data.columns[x.field]
    order = sorted(range(len(x_values)), key=lambda r: _x_key(x_values[r], x.type, r))
    names: list[str] = []
    indexed: list[list[float | None]] = []
    for axis in axes:
        values = spec.data.columns[axis.enc.field]
        numeric = spec.data.stats[axis.enc.field].numeric
        first = next((values[r] for r in order if values[r] is not None), None)
        if numeric is None or not isinstance(first, int | float):
            return f"{axis.name} has no numeric values"
        if first <= 0:
            return f"{axis.name} starts at {first:g}, and indexing needs a positive first value"
        if numeric.min < 0:
            return f"{axis.name} crosses zero"
        names.append(axis.name)
        indexed.append(
            [None if not isinstance(v, int | float) else v / first * INDEX_BASE for v in values]
        )
    if len(set(names)) < len(names):
        names = [f"{n} ({a.enc.field})" for n, a in zip(names, axes, strict=True)]

    taken = {x.field}
    series_col, index_col = _unique("series", taken), _unique("index", taken)
    rows = range(len(x_values))
    data = Dataset(
        columns={
            x.field: tuple(x_values[r] for r in rows for _ in axes),
            series_col: tuple(name for _ in rows for name in names),
            index_col: tuple(series[r] for r in rows for series in indexed),
        }
    )
    stats = data.stats[index_col].numeric
    assert stats is not None  # the first values are positive numbers
    layer = Layer(
        mark=Mark(type=MarkType.LINE),
        encoding=Encoding(
            x=x,
            y=FieldEncoding(
                field=index_col,
                type=FieldType.QUANTITATIVE,
                scale=Scale(domain=(stats.min, stats.max), zero=False),
                axis=Axis(title=INDEX_AXIS_TITLE, grid=True),
            ),
            color=FieldEncoding(
                field=series_col,
                type=FieldType.NOMINAL,
                scale=Scale(categories=tuple(names)),
                legend=Legend(title=LEGEND_TITLE),
            ),
        ),
    )
    return _Indexed(data, layer, tuple(names))


def _start_at_zero(editor: SpecEditor, axes: list[_Axis]) -> bool:
    """Extend every independent y-axis to zero, keeping the far end and the direction."""
    clipped = [a for a in axes if not _includes_zero(a)]
    for axis in clipped:
        numeric = editor.spec.data.stats[axis.enc.field].numeric
        data_lo = numeric.min if numeric else axis.lo
        data_hi = numeric.max if numeric else axis.hi
        domain = (0.0, max(axis.hi, data_hi)) if axis.lo > 0 else (min(axis.lo, data_lo), 0.0)
        current = axis.enc.scale.domain
        if current is not None and current[0] > current[1]:
            domain = (domain[1], domain[0])
        editor.set(_domain_ptr(axis.layer), domain)
        editor.set(join_pointer("layers", axis.layer, "encoding", "y", "scale", "zero"), True)
    return bool(clipped)


def fix(editor: SpecEditor, issue: Issue, settings: DualAxisMismatchSettings) -> str | NotFixable:
    """Index every series to 100 on one shared axis, or else start every axis at zero."""
    axes = _axes(editor.spec)
    if len(axes) < 2:
        return NotFixable("The chart changed since this issue was found.")
    indexed = _index(editor.spec, axes)
    if isinstance(indexed, _Indexed):
        editor.set_many({"/data": indexed.data, "/layers": (indexed.layer,), "/resolve": Resolve()})
        return (
            f"Index {' and '.join(indexed.names)} to {INDEX_BASE:g} at their first value "
            "and plot them on one shared y-axis"
        )
    if not _start_at_zero(editor, axes):
        return NotFixable(
            f"Indexing isn't possible because {indexed}, and both axes already start at zero."
        )
    return f"Start both y-axes at zero (indexing isn't possible: {indexed})"


RULE = Rule(
    id=RULE_ID,
    title="Dual axes with mismatched scales",
    rationale=(
        "With two independent y-axes, the author can make any two series look correlated "
        "by zooming one axis in. Indexing both to 100 on one shared axis keeps the "
        "comparison honest."
    ),
    check=check,
    fix=fix,
    defaults=DualAxisMismatchSettings(),
)
