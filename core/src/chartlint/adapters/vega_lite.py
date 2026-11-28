"""Vega-Lite JSON → ChartSpec (a minimal, well-defined subset).

**Supported:**

* inline ``data.values``
* single views and one level of ``layer``, with top-level ``encoding`` inherited
* marks bar, line, area, point, arc and rect, as a string or ``{type, ...}``
* channels x, y, color, size and theta, as ``{field, type, aggregate, scale, axis, title, sort}``
* a size scale of ``{type: pow, exponent: 2}``, read as size mapped to radius
* aggregates sum, mean/average, median, min, max and count
* ``scale.type``, ``domain``, ``domainMin``/``domainMax``, ``zero``, ``reverse`` and ``range``
* ``width``/``height`` (numbers or ``{step}``), ``title``, ``description`` and ``resolve.scale``

**Unsupported input raises AdapterError rather than being silently misread.** That
includes transforms, bins, time units, facets and concat, data URLs, ranged channels
(x2/y2), and stacked bars. Coloring bars by the category axis's own field isn't
stacking, and neither is ``stack: true`` on a pie's theta, so both are accepted. Layers
with unmodeled marks (e.g. ``text``) are kept for rendering only, with a notice. Other
unmodeled properties travel in ``vl_passthrough``.

**Effective values (D2).** When no domain is given, the adapter computes the one Vega-Lite
draws: the data extent, extended to zero when ``zero`` applies (the default for
linear-like scales). It records ``default`` or ``inferred`` provenance. Vega-Lite's "nice"
rounding is not modeled. It only widens the domain, and it never changes whether zero is
included.

**Aggregation (D3).** Aggregates are computed on the full data *before* sampling. The
dataset holds one row per drawn mark, in a column such as ``sum_sales``.
"""

from __future__ import annotations

import math
import statistics
from collections.abc import Callable, Mapping, Sequence
from typing import Any, Literal, cast

from pydantic import ValidationError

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
    Legend,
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
)
from chartlint.spec.data import compute_column_stats
from chartlint.spec.pointer import join_pointer

Json = dict[str, Any]

_MARKS = {m.value: m for m in MarkType}
_CHANNELS = ("x", "y", "color", "size", "theta")
_POSITIONAL = ("x", "y")
_LEGEND_CHANNELS = ("color", "size")
_UNSUPPORTED_TOP = ("facet", "repeat", "concat", "hconcat", "vconcat", "spec", "transform")
_UNSUPPORTED_LAYER = ("data", "transform", "layer", "facet", "repeat")
_UNSUPPORTED_CHANNELS = (
    "x2", "y2", "theta2", "radius", "radius2", "fill", "stroke", "xOffset", "yOffset",
    "row", "column", "facet",
)  # fmt: skip
_UNSUPPORTED_FIELD_KEYS = ("bin", "timeUnit", "datum", "value", "condition", "impute")
_HANDLED_TOP = (
    "data", "layer", "mark", "encoding", "width", "height", "title", "description", "resolve",
)  # fmt: skip
_TYPES = {t.value: t for t in FieldType}
_SCALE_TYPES = {t.value: t for t in ScaleType}
_DEFAULT_VIEW = 300.0  # Vega-Lite's continuousWidth / continuousHeight
_DEFAULT_STEP = 20.0  # Vega-Lite's discrete step

_AGGREGATES: dict[str, tuple[str, str]] = {  # VL name → (our op, default-title prefix)
    "sum": ("sum", "Sum of"),
    "mean": ("mean", "Mean of"),
    "average": ("mean", "Mean of"),
    "median": ("median", "Median of"),
    "min": ("min", "Min of"),
    "max": ("max", "Max of"),
    "count": ("count", "Count of"),
}


def _err(code: str, message: str, path: str = "") -> AdapterError:
    return AdapterError(code, message, path=path)


def _as_dict(value: object, path: str) -> Json:
    if not isinstance(value, dict):
        raise _err("invalid", "expected an object", path)
    return cast(Json, value)


# ---------------------------------------------------------------------------------------
# Data
# ---------------------------------------------------------------------------------------


def _rows(data: object) -> list[dict[str, Scalar]]:
    if data is None:
        raise _err("unsupported", "a chart needs inline data (data.values)", "data")
    data = _as_dict(data, "data")
    if "values" not in data:
        kind = "url" if "url" in data else "named" if "name" in data else "this kind of"
        raise _err("unsupported", f"{kind} data isn't supported; inline data.values", "data")
    values = data["values"]
    if not isinstance(values, list) or not all(isinstance(r, dict) for r in values):
        raise _err("invalid", "data.values must be a list of objects", "data.values")
    for i, row in enumerate(values):
        for key, v in row.items():
            if not (v is None or isinstance(v, str | int | float | bool)):
                raise _err("unsupported", f"nested value in column {key!r}", f"data.values[{i}]")
            if isinstance(v, float) and not math.isfinite(v):
                raise _err("invalid", f"non-finite number in column {key!r}", f"data.values[{i}]")
    return cast(list[dict[str, Scalar]], values)


def _columns(rows: Sequence[Mapping[str, Scalar]]) -> dict[str, list[Scalar]]:
    names: dict[str, None] = {}
    for row in rows:
        names.update(dict.fromkeys(row))
    return {name: [row.get(name) for row in rows] for name in names}


def _numbers(values: Sequence[Scalar], path: str) -> list[float]:
    out: list[float] = []
    for v in values:
        if v is None:
            continue
        if isinstance(v, bool) or not isinstance(v, int | float):
            raise _err("invalid", f"cannot aggregate non-numeric value {v!r}", path)
        out.append(float(v))
    return out


_OPS: dict[str, Callable[[list[float]], float]] = {
    "sum": math.fsum,
    "mean": statistics.fmean,
    "median": statistics.median,
    "min": min,
    "max": max,
}


def _aggregate(
    rows: Sequence[Mapping[str, Scalar]],
    group_by: Sequence[str],
    measures: Mapping[str, tuple[str, str | None]],  # out column → (op, source field)
) -> list[dict[str, Scalar]]:
    """Group rows (in first-appearance order) and compute each measure on *all* rows."""
    groups: dict[tuple[Scalar, ...], list[Mapping[str, Scalar]]] = {}
    for row in rows:
        groups.setdefault(tuple(row.get(f) for f in group_by), []).append(row)
    out: list[dict[str, Scalar]] = []
    for key, members in groups.items():
        record: dict[str, Scalar] = dict(zip(group_by, key, strict=True))
        for column, (op, source) in measures.items():
            if op == "count":
                record[column] = (
                    len(members)
                    if source is None
                    else sum(m.get(source) is not None for m in members)
                )
                continue
            assert source is not None
            nums = _numbers([m.get(source) for m in members], f"aggregate {op}({source})")
            record[column] = _OPS[op](nums) if nums else None
        out.append(record)
    return out


# ---------------------------------------------------------------------------------------
# Encodings
# ---------------------------------------------------------------------------------------


def _infer_type(values: Sequence[Scalar]) -> FieldType:
    stats = compute_column_stats(values)
    if stats.numeric is not None:
        return FieldType.QUANTITATIVE
    if stats.temporal is not None:
        return FieldType.TEMPORAL
    return FieldType.NOMINAL


SizeMapping = Literal["area", "radius", "length"]


def _size_mapping(raw: Json, path: str) -> tuple[Json, SizeMapping]:
    """Read what a size scale makes proportional to the value.

    Vega-Lite's ``size`` is a mark's area. A ``pow`` scale with exponent 2 makes the area
    grow with the square of the value, so the *radius* is what's proportional: a
    well-known way to exaggerate differences. Exponent 1 is plain area.
    """
    scale = raw.get("scale")
    if not isinstance(scale, dict) or scale.get("type") != "pow":
        return raw, "area"
    exponent = scale.get("exponent", 1)
    if exponent not in (1, 2):
        raise _err("unsupported", "size scales support only pow exponents 1 and 2", path)
    rest_scale = {k: v for k, v in scale.items() if k not in ("type", "exponent")}
    return {**raw, "scale": rest_scale}, "radius" if exponent == 2 else "area"


def _stacks(fields: Mapping[str, FieldEncoding]) -> bool:
    """Whether Vega-Lite would stack these bars or areas by color.

    Coloring by the category axis's own field gives each bar exactly one segment, so
    nothing stacks. That's a common style, and it's how the pie-chart fix draws bars.
    """
    color = fields.get("color")
    if color is None:
        return False
    return not any(
        (axis := fields.get(channel)) is not None
        and axis.field == color.field
        and axis.type in (FieldType.NOMINAL, FieldType.ORDINAL)
        for channel in _POSITIONAL
    )


class _LayerBuilder:
    """Builds one Layer, collecting provenance entries and notices along the way."""

    def __init__(
        self,
        index: int,
        columns: Mapping[str, Sequence[Scalar]],
        provenance: dict[str, FieldProvenance],
        notices: list[Notice],
        default_titles: Mapping[str, str] | None = None,
    ) -> None:
        self.index = index
        self.columns = columns
        self.provenance = provenance
        self.notices = notices
        self.default_titles = default_titles or {}  # channel → title (for aggregates)

    def ptr(self, *tokens: str | int) -> str:
        return join_pointer("layers", self.index, *tokens)

    def mark(self, raw: object) -> Mark:
        path = f"layer[{self.index}].mark"
        spec = {"type": raw} if isinstance(raw, str) else _as_dict(raw, path)
        rest = dict(spec)
        mark_type = _MARKS[rest.pop("type")]
        color = rest.pop("color", None)
        fill = rest.pop("fill", None)
        inner = rest.pop("innerRadius", None)
        if inner is not None and not isinstance(inner, int | float):
            raise _err("unsupported", "innerRadius must be a number", path)
        return Mark(
            type=mark_type,
            color=color if isinstance(color, str) else fill if isinstance(fill, str) else None,
            inner_radius=inner,
            vl_passthrough=rest,
        )

    def encoding(self, raw: Json, mark: Mark) -> Encoding:
        path = f"layer[{self.index}].encoding"
        rest = dict(raw)
        for channel in _UNSUPPORTED_CHANNELS:
            if channel in rest:
                raise _err("unsupported", f"the {channel} channel isn't supported yet", path)
        fields: dict[str, FieldEncoding] = {}
        size_mapping: SizeMapping = "area"
        for channel in _CHANNELS:
            if channel in rest:
                raw_field = _as_dict(rest.pop(channel), path)
                if channel == "size":
                    raw_field, size_mapping = _size_mapping(raw_field, f"{path}.size")
                fields[channel] = self.field(channel, raw_field, mark)
        if mark.type in (MarkType.BAR, MarkType.AREA) and _stacks(fields):
            stack = (
                raw.get("y", {}).get("stack", "zero") if isinstance(raw.get("y"), dict) else "zero"
            )
            if stack not in (None, False):
                raise _err(
                    "unsupported",
                    "stacked bars/areas aren't supported yet; set y.stack to null",
                    f"{path}.y.stack",
                )
        size = fields.pop("size", None)
        size_enc = (
            SizeEncoding(**size.model_dump(), mapping=size_mapping) if size is not None else None
        )
        return Encoding(**fields, size=size_enc, vl_passthrough=rest)

    def field(self, channel: str, raw: Json, mark: Mark) -> FieldEncoding:
        path = f"layer[{self.index}].encoding.{channel}"
        rest = dict(raw)
        for key in _UNSUPPORTED_FIELD_KEYS:
            if key in rest:
                raise _err("unsupported", f"{key!r} isn't supported yet", f"{path}.{key}")
        name = rest.pop("field", None)
        if not isinstance(name, str):
            raise _err("unsupported", "channels must reference a data field", path)
        if any(c in name for c in ".[]\\"):
            raise _err("unsupported", f"nested field access {name!r} isn't supported", path)
        if name not in self.columns:
            raise _err("invalid", f"field {name!r} is not in the data", path)
        values = self.columns[name]

        raw_type = rest.pop("type", None)
        if raw_type is None:
            field_type = _infer_type(values)
            self.provenance[self.ptr("encoding", channel, "type")] = FieldProvenance(
                source=ValueSource.INFERRED
            )
        elif raw_type in _TYPES:
            field_type = _TYPES[raw_type]
        else:
            raise _err("unsupported", f"field type {raw_type!r} isn't supported", path)

        title = rest.pop("title", self.default_titles.get(channel, name))
        categories = self._categories(rest.pop("sort", None), path)
        scale = self.scale(channel, rest.pop("scale", {}), field_type, values, path)

        axis: Axis | None = None
        legend: Legend | None = None
        if channel in _POSITIONAL:
            axis = self.axis(rest.pop("axis", {}), title, field_type, path)
        elif channel in _LEGEND_CHANNELS:
            legend = self.legend(rest.pop("legend", {}), title, path)

        if categories is not None:
            scale = scale.model_copy(update={"categories": categories})
        if channel == "theta" and rest.get("stack") in (True, "zero"):
            del rest["stack"]  # how every pie is drawn, and Vega-Lite's default for arcs
        if "stack" in rest and rest["stack"] is not None and rest["stack"] is not False:
            raise _err("unsupported", "stacking isn't supported yet", f"{path}.stack")
        return FieldEncoding(
            field=name, type=field_type, scale=scale, axis=axis, legend=legend, vl_passthrough=rest
        )

    @staticmethod
    def _categories(sort: object, path: str) -> tuple[str, ...] | None:
        if sort is None or sort == "ascending":
            return None
        if isinstance(sort, list) and all(isinstance(s, str) for s in sort):
            return tuple(sort)
        raise _err("unsupported", "only sort lists are supported", f"{path}.sort")

    def scale(
        self,
        channel: str,
        raw: object,
        field_type: FieldType,
        values: Sequence[Scalar],
        path: str,
    ) -> Scale:
        if raw is None:
            raise _err("unsupported", "scale: null isn't supported", f"{path}.scale")
        rest = dict(_as_dict(raw, f"{path}.scale"))
        raw_type = rest.pop("type", None)
        if raw_type is not None and raw_type not in _SCALE_TYPES:
            raise _err("unsupported", f"scale type {raw_type!r} isn't supported", f"{path}.scale")
        scale_type = _SCALE_TYPES[raw_type] if raw_type is not None else None
        explicit_domain = rest.pop("domain", None)
        domain_min = rest.pop("domainMin", None)
        domain_max = rest.pop("domainMax", None)
        for semantic in ("domainMid", "domainRaw"):
            if semantic in rest:
                raise _err("unsupported", f"{semantic} isn't supported", f"{path}.scale")
        zero_given = rest.pop("zero", None)
        reverse = bool(rest.pop("reverse", False))
        color_range = rest.pop("range", None)
        if color_range is not None and not (
            isinstance(color_range, list) and all(isinstance(c, str) for c in color_range)
        ):
            raise _err("unsupported", "only string-list ranges are supported", f"{path}.scale")

        domain: tuple[float, float] | None = None
        categories: tuple[str, ...] | None = None
        zero: bool | None = zero_given if isinstance(zero_given, bool) else None
        domain_ptr = self.ptr("encoding", channel, "scale", "domain")
        zero_ptr = self.ptr("encoding", channel, "scale", "zero")

        if explicit_domain is not None:
            if (
                isinstance(explicit_domain, list)
                and len(explicit_domain) == 2
                and all(
                    isinstance(v, int | float) and not isinstance(v, bool) for v in explicit_domain
                )
            ):
                domain = (float(explicit_domain[0]), float(explicit_domain[1]))
            elif isinstance(explicit_domain, list) and all(
                isinstance(v, str) for v in explicit_domain
            ):
                categories = tuple(explicit_domain)
            else:
                raise _err("unsupported", "domain must be [min, max] or a category list", path)
        elif channel in _POSITIONAL and field_type is FieldType.QUANTITATIVE:
            numeric = compute_column_stats(values).numeric
            if numeric is not None:
                if zero is None:
                    zero = (
                        scale_type is not ScaleType.LOG
                        and domain_min is None
                        and domain_max is None
                    )
                    if zero:
                        self.provenance[zero_ptr] = FieldProvenance(source=ValueSource.DEFAULT)
                lo, hi = numeric.min, numeric.max
                if zero:
                    lo, hi = min(lo, 0.0), max(hi, 0.0)
                if isinstance(domain_min, int | float):
                    lo = float(domain_min)
                if isinstance(domain_max, int | float):
                    hi = float(domain_max)
                domain = (lo, hi)
                if domain_min is None and domain_max is None:
                    # A computed domain: the compiler omits it so Vega-Lite computes the same one.
                    source = ValueSource.DEFAULT if zero_given is None else ValueSource.INFERRED
                    self.provenance[domain_ptr] = FieldProvenance(source=source)

        return Scale(
            type=scale_type,
            domain=domain,
            categories=categories,
            zero=zero,
            reverse=reverse,
            range=tuple(color_range) if color_range is not None else None,
            vl_passthrough=rest,
        )

    @staticmethod
    def legend(raw: object, title: object, path: str) -> Legend:
        if raw is None:  # legend: null hides the legend
            return Legend(title=None, visible=False)
        rest = dict(_as_dict(raw, f"{path}.legend"))
        title = rest.pop("title", title)
        return Legend(title=title if isinstance(title, str) else None, vl_passthrough=rest)

    def axis(self, raw: object, title: object, field_type: FieldType, path: str) -> Axis:
        if raw is None:  # axis: null hides the axis entirely
            return Axis(title=None, labels=False, ticks=False, vl_passthrough={"domain": False})
        rest = dict(_as_dict(raw, f"{path}.axis"))
        title = rest.pop("title", title)
        orient = rest.pop("orient", None)
        default_grid = field_type in (FieldType.QUANTITATIVE, FieldType.TEMPORAL)
        return Axis(
            title=title if isinstance(title, str) else None,
            orient=orient,
            labels=bool(rest.pop("labels", True)),
            ticks=bool(rest.pop("ticks", True)),
            grid=bool(rest.pop("grid", default_grid)),
            vl_passthrough=rest,
        )


# ---------------------------------------------------------------------------------------
# Top level
# ---------------------------------------------------------------------------------------


def _raw_layers(vl: Json) -> list[Json]:
    if "layer" in vl:
        layers = vl["layer"]
        if not isinstance(layers, list) or not layers:
            raise _err("invalid", "layer must be a non-empty list", "layer")
        inherited = _as_dict(vl.get("encoding", {}), "encoding")
        out = []
        for i, raw in enumerate(layers):
            layer = dict(_as_dict(raw, f"layer[{i}]"))
            for key in _UNSUPPORTED_LAYER:
                if key in layer:
                    raise _err(
                        "unsupported", f"layer-level {key!r} isn't supported yet", f"layer[{i}]"
                    )
            layer["encoding"] = {**inherited, **_as_dict(layer.get("encoding", {}), f"layer[{i}]")}
            out.append(layer)
        return out
    if "mark" not in vl:
        raise _err("invalid", "a chart needs a mark or a layer", "")
    return [{"mark": vl["mark"], "encoding": _as_dict(vl.get("encoding", {}), "encoding")}]


def _mark_type(raw: object) -> str | None:
    if isinstance(raw, str):
        return raw
    if isinstance(raw, dict):
        t = raw.get("type")
        return t if isinstance(t, str) else None
    return None


def _apply_aggregation(
    modeled: list[Json], unmodeled: list[Json], rows: list[dict[str, Scalar]]
) -> tuple[list[dict[str, Scalar]], dict[str, str]]:
    """Rewrite aggregated channels to point at pre-aggregated columns (D3).

    Returns the drawn rows and each aggregated channel's default title.
    """
    titles: dict[str, str] = {}
    aggregated = [
        (i, ch, enc)
        for i, layer in enumerate(modeled)
        for ch, enc in layer["encoding"].items()
        if isinstance(enc, dict) and "aggregate" in enc
    ]
    if not aggregated:
        return rows, titles
    if len(modeled) > 1 or unmodeled:
        raise _err("unsupported", "aggregation is only supported in single-layer charts", "layer")
    encoding = modeled[0]["encoding"]
    measures: dict[str, tuple[str, str | None]] = {}
    for _, channel, enc in aggregated:
        name = enc["aggregate"]
        if name not in _AGGREGATES:
            raise _err("unsupported", f"aggregate {name!r} isn't supported", f"encoding.{channel}")
        op, prefix = _AGGREGATES[name]
        source = enc.get("field")
        if op != "count" and not isinstance(source, str):
            raise _err("invalid", f"aggregate {name!r} needs a field", f"encoding.{channel}")
        column = "count" if op == "count" and source is None else f"{op}_{source}"
        default_title = "Count of Records" if column == "count" else f"{prefix} {source}"
        measures[column] = (op, source if isinstance(source, str) else None)
        rewritten = {k: v for k, v in enc.items() if k != "aggregate"}
        rewritten["field"] = column
        titles[channel] = default_title
        rewritten.setdefault("type", "quantitative")
        encoding[channel] = rewritten
    group_by = [
        enc["field"]
        for ch, enc in encoding.items()
        if ch in _CHANNELS
        and isinstance(enc, dict)
        and enc.get("field") not in measures
        and isinstance(enc.get("field"), str)
    ]
    clash = set(measures) & {k for row in rows for k in row}
    if clash:
        raise _err("unsupported", f"aggregate column {sorted(clash)} collides with data", "data")
    return _aggregate(rows, group_by, measures), titles


def _size(
    vl: Json,
    layers: Sequence[Layer],
    columns: Mapping[str, Sequence[Scalar]],
    provenance: dict[str, FieldProvenance],
) -> Size:
    def dimension(key: str, channel: str) -> float:
        raw = vl.get(key)
        enc = getattr(layers[0].encoding, channel)
        discrete = enc is not None and enc.type in (FieldType.NOMINAL, FieldType.ORDINAL)
        n = len(set(columns[enc.field])) if discrete and enc is not None else 0
        if isinstance(raw, int | float) and not isinstance(raw, bool) and raw > 0:
            return float(raw)
        if isinstance(raw, dict) and isinstance(raw.get("step"), int | float):
            provenance[f"/size/{key}"] = FieldProvenance(source=ValueSource.INFERRED)
            return float(raw["step"]) * max(n, 1)
        if raw is not None:
            raise _err("unsupported", f"{key} must be a positive number or {{step}}", key)
        provenance[f"/size/{key}"] = FieldProvenance(source=ValueSource.DEFAULT)
        return _DEFAULT_STEP * n if n else _DEFAULT_VIEW

    return Size(width=dimension("width", "x"), height=dimension("height", "y"))


def _title(raw: object, notices: list[Notice]) -> str | None:
    if raw is None or isinstance(raw, str):
        return raw
    if isinstance(raw, list) and all(isinstance(t, str) for t in raw):
        return " ".join(raw)
    if isinstance(raw, dict):
        text = raw.get("text")
        if set(raw) - {"text"}:
            notices.append(Notice(code="dropped-property", message="Title styling was dropped."))
        return _title(text, notices)
    raise _err("invalid", "title must be a string or {text}", "title")


def _resolve(raw: object, notices: list[Notice]) -> Resolve:
    if raw is None:
        return Resolve()
    raw = _as_dict(raw, "resolve")
    if set(raw) - {"scale"}:
        notices.append(
            Notice(code="dropped-property", message="resolve.axis/legend settings were dropped.")
        )
    scale = _as_dict(raw.get("scale", {}), "resolve.scale")
    values = {k: v for k, v in scale.items() if k in ("x", "y")}
    for k, v in values.items():
        if v not in ("shared", "independent"):
            raise _err("invalid", f"resolve.scale.{k} must be shared or independent", "resolve")
    return Resolve(**values)


def parse_vega_lite(source: object, *, max_rows: int = DEFAULT_MAX_ROWS) -> AdapterResult:
    vl = _as_dict(source, "")
    for key in _UNSUPPORTED_TOP:
        if key in vl:
            raise _err("unsupported", f"{key!r} isn't supported yet", key)

    notices: list[Notice] = []
    rows = _rows(vl.get("data"))

    modeled_raw: list[Json] = []
    unmodeled: list[Json] = []
    for raw in _raw_layers(vl):
        if _mark_type(raw.get("mark")) in _MARKS:
            modeled_raw.append(raw)
        else:
            unmodeled.append(raw)
    if not modeled_raw:
        kinds = sorted({str(_mark_type(r.get("mark"))) for r in unmodeled})
        raise _err("unsupported", f"no supported marks (found {', '.join(kinds)})", "mark")
    if unmodeled:
        notices.append(
            Notice(
                code="unmodeled-layer",
                message=(
                    f"{len(unmodeled)} layer(s) with unsupported marks are drawn but not analyzed."
                ),
                details={"count": len(unmodeled)},
            )
        )

    rows, default_titles = _apply_aggregation(modeled_raw, unmodeled, rows)
    columns = _columns(rows)
    provenance: dict[str, FieldProvenance] = {}

    layers: list[Layer] = []
    for index, raw in enumerate(modeled_raw):
        builder = _LayerBuilder(index, columns, provenance, notices, default_titles)
        mark = builder.mark(raw["mark"])
        encoding = builder.encoding(raw["encoding"], mark)
        rest = {k: v for k, v in raw.items() if k not in ("mark", "encoding", "name")}
        name = raw.get("name")
        layers.append(
            Layer(
                mark=mark,
                encoding=encoding,
                name=name if isinstance(name, str) else None,
                vl_passthrough=rest,
            )
        )

    size = _size(vl, layers, columns, provenance)
    passthrough = {k: v for k, v in vl.items() if k not in _HANDLED_TOP}
    description = vl.get("description")

    try:
        spec = ChartSpec(
            title=_title(vl.get("title"), notices),
            description=description if isinstance(description, str) else None,
            data=Dataset.from_columns(columns, max_rows=max_rows),
            layers=tuple(layers),
            resolve=_resolve(vl.get("resolve"), notices),
            size=size,
            meta=SpecMeta(source=SourceKind.VEGA_LITE, provenance=provenance),
            vl_passthrough=passthrough,
            vl_unmodeled_layers=tuple(unmodeled),
        )
    except ValidationError as exc:
        first = exc.errors()[0]
        raise _err("invalid", str(first.get("msg", exc)), ".".join(map(str, first["loc"]))) from exc
    return AdapterResult(spec=spec, notices=tuple(notices))


class VegaLiteAdapter:
    kind = SourceKind.VEGA_LITE

    def parse(self, source: object, *, max_rows: int = DEFAULT_MAX_ROWS) -> AdapterResult:
        return parse_vega_lite(source, max_rows=max_rows)
