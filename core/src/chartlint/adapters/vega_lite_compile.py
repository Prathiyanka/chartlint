"""ChartSpec → Vega-Lite, for rendering.

Computed values (``default`` or ``inferred`` provenance) are left out, so Vega-Lite computes
them exactly as it did for the original chart, "nice" rounding included. Authored values
(``explicit``) and corrected values (``fixed``) are always written out. So the original chart
renders the way its author saw it, and the corrected chart renders exactly what the fixer
decided. Passthrough properties are merged back unchanged.
"""

from __future__ import annotations

from typing import Any

from pydantic import JsonValue
from pydantic_core import to_jsonable_python

from chartlint.spec import Axis, ChartSpec, FieldEncoding, Layer, SizeEncoding, ValueSource
from chartlint.spec.pointer import join_pointer

SCHEMA_URL = "https://vega.github.io/schema/vega-lite/v6.json"
_AUTHORED = frozenset({ValueSource.EXPLICIT, ValueSource.FIXED})


def _authored(spec: ChartSpec, pointer: str) -> bool:
    return spec.provenance_of(pointer).source in _AUTHORED


def _axis(axis: Axis) -> dict[str, Any]:
    out: dict[str, Any] = {**axis.vl_passthrough, "title": axis.title}
    if axis.orient is not None:
        out["orient"] = axis.orient
    out.update(labels=axis.labels, ticks=axis.ticks, grid=axis.grid)
    return out


def _field(spec: ChartSpec, layer: int, channel: str, enc: FieldEncoding) -> dict[str, Any]:
    out: dict[str, Any] = {**enc.vl_passthrough, "field": enc.field, "type": enc.type.value}
    if enc.aggregate is not None:
        out["aggregate"] = enc.aggregate
    scale = enc.scale
    if scale.categories is not None:
        out["sort"] = list(scale.categories)

    vl_scale: dict[str, Any] = dict(scale.vl_passthrough)
    if scale.type is not None:
        vl_scale["type"] = scale.type.value
    domain_ptr = join_pointer("layers", layer, "encoding", channel, "scale", "domain")
    if scale.domain is not None and _authored(spec, domain_ptr):
        vl_scale["domain"] = list(scale.domain)
    if scale.zero is not None:
        vl_scale["zero"] = scale.zero
    if scale.reverse:
        vl_scale["reverse"] = True
    if scale.range is not None:
        vl_scale["range"] = list(scale.range)
    if isinstance(enc, SizeEncoding) and enc.mapping != "area" and scale.type is None:
        # Vega-Lite sizes by area. Squaring makes the radius (or side) proportional instead,
        # so the chart renders the way it was really drawn.
        vl_scale.update(type="pow", exponent=2)
    if vl_scale:
        out["scale"] = vl_scale

    if enc.axis is not None:
        out["axis"] = _axis(enc.axis)
    if enc.legend is not None:
        legend = enc.legend
        out["legend"] = {**legend.vl_passthrough, "title": legend.title} if legend.visible else None
    return out


def _layer(spec: ChartSpec, index: int, layer: Layer) -> dict[str, Any]:
    mark: dict[str, Any] = {**layer.mark.vl_passthrough, "type": layer.mark.type.value}
    if layer.mark.color is not None:
        mark["color"] = layer.mark.color
    if layer.mark.inner_radius is not None:
        mark["innerRadius"] = layer.mark.inner_radius
    encoding: dict[str, Any] = dict(layer.encoding.vl_passthrough)
    for channel, enc in layer.encoding.channels().items():
        encoding[channel] = _field(spec, index, channel, enc)
    out: dict[str, Any] = {**layer.vl_passthrough, "mark": mark, "encoding": encoding}
    if layer.name is not None:
        out["name"] = layer.name
    return out


def to_vega_lite(spec: ChartSpec) -> dict[str, JsonValue]:
    columns = spec.data.columns
    rows = [{name: values[i] for name, values in columns.items()} for i in range(spec.data.n_rows)]

    out: dict[str, Any] = {"$schema": SCHEMA_URL, **spec.vl_passthrough}
    if spec.title is not None:
        out["title"] = spec.title
    if spec.description is not None:
        out["description"] = spec.description
    out["data"] = {"values": rows}
    for key in ("width", "height"):
        if _authored(spec, f"/size/{key}"):
            out[key] = getattr(spec.size, key)
    out["layer"] = [_layer(spec, i, layer) for i, layer in enumerate(spec.layers)]
    out["layer"].extend(dict(u) for u in spec.vl_unmodeled_layers)
    independent = {
        axis: "independent" for axis in ("x", "y") if getattr(spec.resolve, axis) == "independent"
    }
    if independent:
        out["resolve"] = {"scale": independent}
    result = to_jsonable_python(out)
    assert isinstance(result, dict)
    return result
