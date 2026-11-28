import json
from typing import Any

import pytest

from chartlint.adapters import AdapterError, parse_vega_lite, to_vega_lite
from chartlint.analysis import RuleEngine, run_pipeline
from chartlint.rules.truncated_y_axis import RULE
from chartlint.spec import FieldType, Legend, MarkType, ScaleType, ValueSource

ENGINE = RuleEngine([RULE])
Y_DOMAIN = "/layers/0/encoding/y/scale/domain"


def bar(**overrides: Any) -> dict[str, Any]:
    vl: dict[str, Any] = {
        "data": {
            "values": [
                {"q": "Q1", "sales": 96},
                {"q": "Q2", "sales": 97.5},
                {"q": "Q3", "sales": 99},
            ]
        },
        "mark": "bar",
        "encoding": {
            "x": {"field": "q", "type": "ordinal"},
            "y": {"field": "sales", "type": "quantitative", "scale": {"domain": [95, 100]}},
        },
    }
    return vl | overrides


# --- basic mapping --------------------------------------------------------------------


def test_explicit_domain_is_kept_as_authored() -> None:
    spec = parse_vega_lite(bar()).spec
    y = spec.layers[0].encoding.y
    assert y is not None
    assert spec.layers[0].mark.type is MarkType.BAR
    assert y.scale.domain == (95, 100)
    assert spec.provenance_of(Y_DOMAIN).source is ValueSource.EXPLICIT
    assert y.axis is not None
    assert y.axis.title == "sales"  # Vega-Lite's default title is the field name


def test_default_domain_includes_zero_and_is_marked_default() -> None:
    vl = bar()
    vl["encoding"]["y"].pop("scale")
    spec = parse_vega_lite(vl).spec
    y = spec.layers[0].encoding.y
    assert y is not None
    assert y.scale.domain == (0, 99)
    assert y.scale.zero is True
    assert spec.provenance_of(Y_DOMAIN).source is ValueSource.DEFAULT
    assert ENGINE.analyze(spec) == []


def test_zero_false_infers_a_truncated_domain() -> None:
    vl = bar()
    vl["encoding"]["y"]["scale"] = {"zero": False}
    spec = parse_vega_lite(vl).spec
    y = spec.layers[0].encoding.y
    assert y is not None
    assert y.scale.domain == (96, 99)
    assert spec.provenance_of(Y_DOMAIN).source is ValueSource.INFERRED
    [issue] = ENGINE.analyze(spec)
    assert issue.evidence["domain_source"] == "inferred"


def test_domain_min_is_lowered_into_the_domain() -> None:
    vl = bar()
    vl["encoding"]["y"]["scale"] = {"domainMin": 90}
    y = parse_vega_lite(vl).spec.layers[0].encoding.y
    assert y is not None
    assert y.scale.domain == (90, 99)


def test_log_scale_does_not_default_to_zero() -> None:
    vl = bar()
    vl["encoding"]["y"]["scale"] = {"type": "log"}
    y = parse_vega_lite(vl).spec.layers[0].encoding.y
    assert y is not None
    assert y.scale.type is ScaleType.LOG
    assert y.scale.zero is False
    assert y.scale.domain == (96, 99)


def test_type_is_inferred_when_missing() -> None:
    vl = bar()
    del vl["encoding"]["y"]["type"]
    del vl["encoding"]["x"]["type"]
    spec = parse_vega_lite(vl).spec
    enc = spec.layers[0].encoding
    assert enc.y is not None
    assert enc.x is not None
    assert enc.y.type is FieldType.QUANTITATIVE
    assert enc.x.type is FieldType.NOMINAL
    assert spec.provenance_of("/layers/0/encoding/y/type").source is ValueSource.INFERRED


def test_size_defaults_follow_vega_lite() -> None:
    spec = parse_vega_lite(bar()).spec
    assert (spec.size.width, spec.size.height) == (60, 300)  # 3 bands x 20px step
    assert spec.provenance_of("/size/width").source is ValueSource.DEFAULT
    explicit = parse_vega_lite(bar(width=500, height={"step": 10})).spec
    assert explicit.size.width == 500
    assert explicit.provenance_of("/size/width").source is ValueSource.EXPLICIT


def test_title_description_and_passthrough() -> None:
    vl = bar(
        title={"text": "Sales", "fontSize": 20},
        description="Quarterly",
        config={"view": {"stroke": None}},
    )
    vl["mark"] = {"type": "bar", "cornerRadius": 3, "color": "#4c78a8"}
    vl["encoding"]["y"]["axis"] = {"labelAngle": 0, "title": "Sales ($M)"}
    vl["encoding"]["tooltip"] = [{"field": "sales"}]
    result = parse_vega_lite(vl)
    spec = result.spec
    assert spec.title == "Sales"
    assert [n.code for n in result.notices] == ["dropped-property"]
    assert spec.vl_passthrough == {"config": {"view": {"stroke": None}}}
    assert spec.layers[0].mark.color == "#4c78a8"
    assert spec.layers[0].mark.vl_passthrough == {"cornerRadius": 3}
    y = spec.layers[0].encoding.y
    assert y is not None
    assert y.axis is not None
    assert (y.axis.title, y.axis.vl_passthrough) == ("Sales ($M)", {"labelAngle": 0})
    assert spec.layers[0].encoding.vl_passthrough == {"tooltip": [{"field": "sales"}]}


# --- aggregation (on full data, before sampling) --------------------------------------


def test_aggregation_stores_drawn_values() -> None:
    rows = [{"region": r, "sales": 1.0} for r in ("N", "S", "N", "E", "N")]
    vl = {
        "data": {"values": rows},
        "mark": "bar",
        "encoding": {
            "x": {"field": "region", "type": "nominal"},
            "y": {"aggregate": "sum", "field": "sales", "type": "quantitative"},
        },
    }
    spec = parse_vega_lite(vl).spec
    assert spec.data.columns == {"region": ("N", "S", "E"), "sum_sales": (3.0, 1.0, 1.0)}
    y = spec.layers[0].encoding.y
    assert y is not None
    assert (y.field, y.aggregate) == ("sum_sales", None)
    assert y.axis is not None
    assert y.axis.title == "Sum of sales"


def test_aggregation_happens_before_sampling() -> None:
    rows = [{"region": f"R{i % 3}", "sales": 1.0} for i in range(9000)]
    vl = {
        "data": {"values": rows},
        "mark": "bar",
        "encoding": {
            "x": {"field": "region", "type": "nominal"},
            "y": {"aggregate": "sum", "field": "sales"},
        },
    }
    spec = parse_vega_lite(vl, max_rows=2).spec
    # 3 drawn bars > cap of 2, so the *drawn values* get sampled, but each sum used all rows.
    assert spec.data.is_sampled
    numeric = spec.data.stats["sum_sales"].numeric
    assert numeric is not None
    assert (numeric.min, numeric.max, numeric.sum) == (3000, 3000, 9000)


@pytest.mark.parametrize(
    ("aggregate", "expected"),
    [("mean", (2.0, 10.0)), ("median", (2.0, 10.0)), ("max", (3.0, 10.0)), ("min", (1.0, 10.0))],
)
def test_other_aggregates(aggregate: str, expected: tuple[float, float]) -> None:
    rows = [{"g": "a", "v": 1}, {"g": "a", "v": 2}, {"g": "a", "v": 3}, {"g": "b", "v": 10}]
    vl = {
        "data": {"values": rows},
        "mark": "bar",
        "encoding": {"x": {"field": "g"}, "y": {"aggregate": aggregate, "field": "v"}},
    }
    assert parse_vega_lite(vl).spec.data.columns[f"{aggregate}_v"] == expected


def test_count_without_field() -> None:
    rows = [{"g": "a"}, {"g": "a"}, {"g": "b"}]
    vl = {
        "data": {"values": rows},
        "mark": "bar",
        "encoding": {"x": {"field": "g"}, "y": {"aggregate": "count"}},
    }
    spec = parse_vega_lite(vl).spec
    assert spec.data.columns["count"] == (2, 1)
    y = spec.layers[0].encoding.y
    assert y is not None
    assert y.axis is not None
    assert y.axis.title == "Count of Records"


# --- layers ---------------------------------------------------------------------------


def test_layers_inherit_encoding_and_resolve_dual_y() -> None:
    vl = {
        "data": {
            "values": [{"t": "2020-01-01", "a": 1, "b": 100}, {"t": "2021-01-01", "a": 2, "b": 105}]
        },
        "encoding": {"x": {"field": "t", "type": "temporal"}},
        "layer": [
            {"mark": "line", "encoding": {"y": {"field": "a", "type": "quantitative"}}},
            {"mark": "line", "encoding": {"y": {"field": "b", "type": "quantitative"}}},
        ],
        "resolve": {"scale": {"y": "independent"}},
    }
    spec = parse_vega_lite(vl).spec
    assert len(spec.layers) == 2
    assert spec.has_dual_y
    assert all(layer.encoding.x is not None for layer in spec.layers)


def test_unmodeled_layers_are_kept_with_a_notice() -> None:
    vl = bar()
    vl = {
        "data": vl["data"],
        "encoding": vl["encoding"],
        "layer": [{"mark": "bar"}, {"mark": "text", "encoding": {"text": {"field": "sales"}}}],
    }
    result = parse_vega_lite(vl)
    assert len(result.spec.layers) == 1
    assert len(result.spec.vl_unmodeled_layers) == 1
    unmodeled: dict[str, Any] = dict(result.spec.vl_unmodeled_layers[0])
    assert unmodeled["mark"] == "text"
    assert "x" in unmodeled["encoding"]  # inherited encoding is kept for rendering
    assert [n.code for n in result.notices] == ["unmodeled-layer"]


# --- rejected input -------------------------------------------------------------------


def _with(path: str, value: Any) -> dict[str, Any]:
    vl = bar()
    node: Any = vl
    *parents, last = path.split(".")
    for key in parents:
        node = node[key]
    node[last] = value
    return vl


def _stacked() -> dict[str, Any]:
    """Bars colored by a second category, which Vega-Lite stacks."""
    vl = bar()
    for row, region in zip(vl["data"]["values"], ("N", "S", "N"), strict=True):
        row["region"] = region
    vl["encoding"]["color"] = {"field": "region", "type": "nominal"}
    return vl


@pytest.mark.parametrize(
    ("vl", "match"),
    [
        pytest.param([], "expected an object", id="not-an-object"),
        pytest.param(bar(data={"url": "https://example.com/x.csv"}), "url data", id="url-data"),
        pytest.param(bar(data=None), "inline data", id="no-data"),
        pytest.param(bar(transform=[{"filter": "datum.x > 1"}]), "transform", id="transform"),
        pytest.param(bar(facet={"field": "q"}), "facet", id="facet"),
        pytest.param(_with("encoding.x.bin", True), "bin", id="bin"),
        pytest.param(_with("encoding.x.timeUnit", "year"), "timeUnit", id="time-unit"),
        pytest.param(_with("encoding.y2", {"field": "sales"}), "y2", id="ranged-channel"),
        pytest.param(_with("encoding.y.field", "profit"), "not in the data", id="unknown-field"),
        pytest.param(_with("encoding.y.field", "a.b"), "nested field", id="nested-field"),
        pytest.param(_with("encoding.y.scale", None), "scale: null", id="null-scale"),
        pytest.param(_with("encoding.y.scale.type", "symlog"), "symlog", id="scale-type"),
        pytest.param(_stacked(), "stacked", id="stacked-bars"),
        pytest.param(bar(mark="text"), "no supported marks", id="unsupported-mark"),
        pytest.param(bar(width="container"), "width", id="container-width"),
        pytest.param(
            _with("data.values", [{"q": {"nested": 1}}]), "nested value", id="nested-value"
        ),
    ],
)
def test_unsupported_input_raises_clear_errors(vl: Any, match: str) -> None:
    with pytest.raises(AdapterError, match=match):
        parse_vega_lite(vl)


def test_unstacked_colored_bars_are_allowed() -> None:
    vl = _stacked()
    vl["encoding"]["y"]["stack"] = None
    assert parse_vega_lite(vl).spec.layers[0].encoding.color is not None


def test_coloring_by_the_category_field_is_not_stacking() -> None:
    vl = _with("encoding.color", {"field": "q", "type": "nominal"})
    assert parse_vega_lite(vl).spec.layers[0].encoding.color is not None


def test_legend_title_and_properties_are_modeled() -> None:
    vl = _with(
        "encoding.color",
        {"field": "q", "type": "nominal", "title": "Quarter", "legend": {"orient": "bottom"}},
    )
    color = parse_vega_lite(vl).spec.layers[0].encoding.color
    assert color is not None
    assert color.legend == Legend(title="Quarter", vl_passthrough={"orient": "bottom"})
    compiled: Any = to_vega_lite(parse_vega_lite(vl).spec)
    assert compiled["layer"][0]["encoding"]["color"]["legend"] == {
        "orient": "bottom",
        "title": "Quarter",
    }


def test_legend_title_defaults_to_the_field_and_can_be_hidden() -> None:
    color = parse_vega_lite(_with("encoding.color", {"field": "q", "type": "nominal"})).spec
    assert color.layers[0].encoding.color.legend == Legend(title="q")  # type: ignore[union-attr]
    hidden = _with("encoding.color", {"field": "q", "type": "nominal", "legend": None})
    spec = parse_vega_lite(hidden).spec
    assert spec.layers[0].encoding.color.legend == Legend(title=None, visible=False)  # type: ignore[union-attr]
    compiled: Any = to_vega_lite(spec)
    assert compiled["layer"][0]["encoding"]["color"]["legend"] is None
    assert to_vega_lite(parse_vega_lite(compiled).spec) == compiled  # idempotent


def test_aggregation_with_multiple_layers_is_rejected() -> None:
    vl = {
        "data": {"values": [{"g": "a", "v": 1}]},
        "layer": [
            {
                "mark": "bar",
                "encoding": {"x": {"field": "g"}, "y": {"aggregate": "sum", "field": "v"}},
            },
            {"mark": "point", "encoding": {"x": {"field": "g"}, "y": {"field": "v"}}},
        ],
    }
    with pytest.raises(AdapterError, match="single-layer"):
        parse_vega_lite(vl)


# --- compiler -------------------------------------------------------------------------


def _y_scale(compiled: dict[str, Any]) -> dict[str, Any]:
    scale: dict[str, Any] = compiled["layer"][0]["encoding"]["y"]["scale"]
    return scale


def test_compiler_keeps_authored_values_and_omits_computed_ones() -> None:
    explicit = to_vega_lite(parse_vega_lite(bar()).spec)
    assert _y_scale(explicit)["domain"] == [95, 100]

    vl = bar()
    vl["encoding"]["y"]["scale"] = {"zero": False}
    computed = to_vega_lite(parse_vega_lite(vl).spec)
    scale = _y_scale(computed)
    assert "domain" not in scale
    assert scale["zero"] is False
    assert "width" not in computed  # default size → let Vega-Lite size it


def test_compiled_corrected_spec_has_explicit_zero_baseline() -> None:
    report = run_pipeline(parse_vega_lite(bar()).spec, engine=ENGINE)
    assert report.corrected is not None
    scale = _y_scale(to_vega_lite(report.corrected))
    assert scale["domain"] == [0, 100]
    assert scale["zero"] is True


EXAMPLES = [
    bar(),
    bar(title="T", width=400, config={"axis": {"labelFontSize": 12}}),
    _with("encoding.y.scale", {"zero": False}),
    {
        "data": {"values": [{"region": r, "sales": i} for i, r in enumerate("NSENW")]},
        "mark": {"type": "bar", "cornerRadius": 2},
        "encoding": {
            "x": {"field": "region", "sort": ["W", "N", "S", "E"]},
            "y": {"aggregate": "sum", "field": "sales"},
        },
    },
    {
        "data": {"values": [{"p": "A", "s": 45}, {"p": "B", "s": 55}]},
        "mark": {"type": "arc", "innerRadius": 40},
        "encoding": {
            "theta": {"field": "s", "type": "quantitative"},
            "color": {"field": "p", "type": "nominal"},
        },
    },
]


@pytest.mark.parametrize("vl", EXAMPLES)
def test_compile_is_idempotent_and_json_serializable(vl: dict[str, Any]) -> None:
    once = to_vega_lite(parse_vega_lite(vl).spec)
    twice = to_vega_lite(parse_vega_lite(once).spec)
    assert once == twice
    json.dumps(once)


@pytest.mark.parametrize("stack", [True, "zero"])
def test_pie_theta_may_say_it_is_stacked(stack: object) -> None:
    vl = {
        "data": {"values": [{"p": "A", "s": 45}, {"p": "B", "s": 55}]},
        "mark": "arc",
        "encoding": {
            "theta": {"field": "s", "type": "quantitative", "stack": stack},
            "color": {"field": "p", "type": "nominal"},
        },
    }
    theta = parse_vega_lite(vl).spec.layers[0].encoding.theta
    assert theta is not None
    assert "stack" not in theta.vl_passthrough


def test_pie_theta_cannot_be_normalized() -> None:
    vl = {
        "data": {"values": [{"p": "A", "s": 45}]},
        "mark": "arc",
        "encoding": {"theta": {"field": "s", "type": "quantitative", "stack": "normalize"}},
    }
    with pytest.raises(AdapterError, match="stacking"):
        parse_vega_lite(vl)
