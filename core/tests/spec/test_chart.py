from typing import Any

import pytest
from pydantic import ValidationError

from chartlint.spec.chart import (
    Axis,
    ChartSpec,
    Encoding,
    FieldEncoding,
    FieldType,
    Layer,
    Legend,
    Mark,
    MarkType,
    Resolve,
    Scale,
    Size,
)

# --- round-trip and immutability ------------------------------------------------------


def test_json_round_trip(any_spec: ChartSpec) -> None:
    assert ChartSpec.model_validate_json(any_spec.model_dump_json()) == any_spec


def test_specs_are_frozen(bar_spec: ChartSpec) -> None:
    with pytest.raises(ValidationError):
        bar_spec.title = "changed"  # type: ignore[misc]


def test_unknown_keys_are_rejected(bar_spec: ChartSpec) -> None:
    payload = bar_spec.model_dump(mode="json")
    payload["layers"][0]["encoding"]["y"]["scael"] = {}
    with pytest.raises(ValidationError, match="scael"):
        ChartSpec.model_validate(payload)


def test_unsupported_spec_version_rejected(bar_spec: ChartSpec) -> None:
    payload = bar_spec.model_dump(mode="json") | {"spec_version": "9.9"}
    with pytest.raises(ValidationError, match="spec_version"):
        ChartSpec.model_validate(payload)


def test_aspect_ratio(bar_spec: ChartSpec) -> None:
    assert bar_spec.size.aspect_ratio == pytest.approx(4 / 3)


@pytest.mark.parametrize("dims", [(0, 100), (100, -1)])
def test_size_must_be_positive(dims: tuple[float, float]) -> None:
    with pytest.raises(ValidationError):
        Size(width=dims[0], height=dims[1])


# --- required-field checks on every change --------------------------------------------


def _q(field: str) -> FieldEncoding:
    return FieldEncoding(field=field, type=FieldType.QUANTITATIVE)


@pytest.mark.parametrize("mark", [MarkType.BAR, MarkType.LINE, MarkType.AREA, MarkType.POINT])
def test_cartesian_marks_need_x_and_y(mark: MarkType) -> None:
    with pytest.raises(ValidationError, match=r"requires channels \['y'\]"):
        Layer(mark=Mark(type=mark), encoding=Encoding(x=_q("a")))


def test_arc_needs_theta_and_rejects_x_y() -> None:
    with pytest.raises(ValidationError, match=r"requires channels \['theta'\]"):
        Layer(mark=Mark(type=MarkType.ARC), encoding=Encoding())
    with pytest.raises(ValidationError, match="cannot use channels"):
        Layer(mark=Mark(type=MarkType.ARC), encoding=Encoding(theta=_q("a"), x=_q("b")))


def test_cartesian_rejects_theta() -> None:
    with pytest.raises(ValidationError, match=r"cannot use channels \['theta'\]"):
        Layer(mark=Mark(type=MarkType.BAR), encoding=Encoding(x=_q("a"), y=_q("b"), theta=_q("c")))


def test_model_copy_revalidates_a_chart_type_switch(bar_spec: ChartSpec) -> None:
    """The what-if 'chart type' switch must fail loudly when the result is invalid."""
    layer = bar_spec.layers[0]
    with pytest.raises(ValidationError, match="requires channels"):
        layer.model_copy(update={"mark": Mark(type=MarkType.ARC)})


def test_model_copy_with_valid_update(bar_spec: ChartSpec) -> None:
    line = bar_spec.layers[0].model_copy(update={"mark": Mark(type=MarkType.LINE)})
    spec = bar_spec.model_copy(update={"layers": (line,)})
    assert spec.layers[0].mark.type is MarkType.LINE
    assert bar_spec.layers[0].mark.type is MarkType.BAR  # original untouched


def test_model_copy_without_update_is_plain_copy(bar_spec: ChartSpec) -> None:
    assert bar_spec.model_copy() == bar_spec


def test_unknown_field_reference_rejected(bar_spec: ChartSpec) -> None:
    enc = bar_spec.layers[0].encoding.model_copy(update={"y": _q("profit")})
    layer = bar_spec.layers[0].model_copy(update={"encoding": enc})
    with pytest.raises(ValidationError, match="unknown field 'profit'"):
        bar_spec.model_copy(update={"layers": (layer,)})


def test_cannot_mix_polar_and_cartesian(bar_spec: ChartSpec, pie_spec: ChartSpec) -> None:
    data = bar_spec.data.model_copy(
        update={"columns": {**bar_spec.data.columns, "share": (1.0, 2.0, 3.0)}}
    )
    pie_layer = pie_spec.layers[0].model_copy(update={"encoding": Encoding(theta=_q("share"))})
    with pytest.raises(ValidationError, match="cannot mix polar"):
        bar_spec.model_copy(update={"data": data, "layers": (bar_spec.layers[0], pie_layer)})


# --- dual y-axes ----------------------------------------------------------------------


def test_dual_axis_spec(dual_axis_spec: ChartSpec) -> None:
    assert dual_axis_spec.has_dual_y
    orients = [
        layer.encoding.y.axis.orient
        for layer in dual_axis_spec.layers
        if layer.encoding.y and layer.encoding.y.axis
    ]
    assert orients == ["left", "right"]


def test_independent_y_needs_two_y_layers(bar_spec: ChartSpec) -> None:
    with pytest.raises(ValidationError, match="at least 2 layers"):
        bar_spec.model_copy(update={"resolve": Resolve(y="independent")})


def test_single_layer_is_not_dual(bar_spec: ChartSpec) -> None:
    assert not bar_spec.has_dual_y


# --- Vega-Lite passthrough ------------------------------------------------------------


def test_passthrough_round_trips(bar_spec: ChartSpec) -> None:
    y = bar_spec.layers[0].encoding.y
    assert y is not None
    y2 = y.model_copy(
        update={
            "scale": y.scale.model_copy(update={"vl_passthrough": {"nice": True}}),
            "axis": Axis(title="Sales", vl_passthrough={"labelAngle": -45, "format": "$,.0f"}),
            "vl_passthrough": {"stack": None},
        }
    )
    layer = bar_spec.layers[0].model_copy(
        update={
            "encoding": bar_spec.layers[0].encoding.model_copy(
                update={"y": y2, "vl_passthrough": {"tooltip": [{"field": "sales"}]}}
            ),
            "mark": Mark(type=MarkType.BAR, vl_passthrough={"cornerRadius": 4}),
        }
    )
    spec = bar_spec.model_copy(
        update={
            "layers": (layer,),
            "vl_passthrough": {"config": {"view": {"stroke": None}}, "background": "#fff"},
            "vl_unmodeled_layers": ({"mark": "text", "encoding": {"text": {"value": "Q3 high"}}},),
        }
    )
    assert ChartSpec.model_validate_json(spec.model_dump_json()) == spec


@pytest.mark.parametrize(
    ("model", "key"),
    [
        (Scale, "domainMin"),
        (Scale, "domain"),
        (Scale, "zero"),
        (Axis, "title"),
        (Mark, "innerRadius"),
    ],
)
def test_passthrough_cannot_carry_semantic_keys(model: type[Any], key: str) -> None:
    kwargs: dict[str, Any] = {"vl_passthrough": {key: 1}}
    if model is Mark:
        kwargs["type"] = MarkType.ARC
    with pytest.raises(ValidationError, match="cannot carry"):
        model(**kwargs)


@pytest.mark.parametrize("key", ["bin", "timeUnit", "sort", "title"])
def test_field_passthrough_cannot_carry_transform_keys(key: str) -> None:
    with pytest.raises(ValidationError, match="cannot carry"):
        FieldEncoding(field="a", type=FieldType.NOMINAL, vl_passthrough={key: True})


def test_encoding_passthrough_cannot_carry_ranged_channels() -> None:
    with pytest.raises(ValidationError, match="cannot carry"):
        Encoding(vl_passthrough={"y2": {"field": "low"}})


def test_layer_passthrough_cannot_carry_data_or_transforms(bar_spec: ChartSpec) -> None:
    with pytest.raises(ValidationError, match="cannot carry"):
        bar_spec.layers[0].model_copy(update={"vl_passthrough": {"transform": []}})


def test_spec_passthrough_cannot_carry_facets(bar_spec: ChartSpec) -> None:
    with pytest.raises(ValidationError, match="cannot carry"):
        bar_spec.model_copy(update={"vl_passthrough": {"facet": {"field": "region"}}})


def test_guides_belong_to_their_channels() -> None:
    with pytest.raises(ValidationError, match="can't have an axis"):
        Encoding(color=FieldEncoding(field="c", type=FieldType.NOMINAL, axis=Axis()))
    with pytest.raises(ValidationError, match="can't have a legend"):
        Encoding(x=FieldEncoding(field="c", type=FieldType.NOMINAL, legend=Legend()))
    assert Encoding(color=FieldEncoding(field="c", type=FieldType.NOMINAL, legend=Legend()))
