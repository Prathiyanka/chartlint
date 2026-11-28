"""The static matplotlib parser: the supported subset, clear rejections, and limits."""

from typing import Any

import pytest

from chartlint.adapters import AdapterError, to_vega_lite
from chartlint.adapters.matplotlib_static import MAX_SOURCE_CHARS, parse_matplotlib
from chartlint.spec import ChartSpec, FieldType, MarkType, ScaleType, ValueSource

HEADER = "import matplotlib.pyplot as plt\n"


def spec(code: str) -> ChartSpec:
    return parse_matplotlib(HEADER + code).spec


def rejected(code: str, *, header: bool = True) -> AdapterError:
    with pytest.raises(AdapterError) as info:
        parse_matplotlib((HEADER if header else "") + code)
    return info.value


# --- the supported subset -------------------------------------------------------------


def test_bars_with_limits_labels_and_title() -> None:
    s = spec(
        "fig, ax = plt.subplots(figsize=(6, 4))\n"
        'ax.bar(["Q1", "Q2", "Q3"], [96, 97.5, 99])\n'
        "ax.set_ylim(95, 100)\n"
        'ax.set_xlabel("Quarter")\n'
        'ax.set_ylabel("Revenue ($M)")\n'
        'ax.set_title("Revenue")\n'
    )
    assert s.title == "Revenue"
    (layer,) = s.layers
    x, y = layer.encoding.x, layer.encoding.y
    assert x is not None
    assert y is not None
    assert layer.mark.type is MarkType.BAR
    assert (x.field, x.type) == ("Quarter", FieldType.NOMINAL)
    assert (y.field, y.scale.domain) == ("Revenue ($M)", (95, 100))
    assert s.data.columns == {"Quarter": ("Q1", "Q2", "Q3"), "Revenue ($M)": (96.0, 97.5, 99.0)}
    assert s.provenance_of("/layers/0/encoding/y/scale/domain").source is ValueSource.EXPLICIT
    assert (s.size.width, s.size.height) == pytest.approx((6 * 100 * 0.775, 4 * 100 * 0.77))


def test_autoscale_matches_matplotlib_defaults() -> None:
    bars = spec('plt.bar(["a", "b"], [50, 99])').layers[0].encoding.y
    assert bars is not None
    assert bars.scale.domain == pytest.approx((0, 99 * 1.05))  # sticky at zero, 5% on top
    assert bars.scale.zero is True
    line = spec("plt.plot([1, 2, 3], [10, 20, 30])").layers[0].encoding
    assert line.y is not None
    assert line.x is not None
    assert line.y.scale.domain == pytest.approx((9, 31))
    assert line.x.scale.domain == pytest.approx((0.9, 3.1))
    assert line.y.scale.zero is False
    s = spec("plt.plot([1, 2, 3], [10, 20, 30])")
    assert s.provenance_of("/layers/0/encoding/y/scale/domain").source is ValueSource.INFERRED


def test_variables_bound_to_literals_and_implicit_x() -> None:
    s = spec("sales = [3, 1, 2]\nplt.plot(sales)\n")
    assert s.data.columns["x"] == (0, 1, 2)
    assert s.data.columns["y"] == (3.0, 1.0, 2.0)
    assert spec("plt.plot(range(3), [1, 2, 3])").data.columns["x"] == (0, 1, 2)


def test_whole_number_strings_become_years_on_a_discrete_axis() -> None:
    x = spec('plt.bar(["2010", "2015", "2020"], [1, 2, 3])').layers[0].encoding.x
    assert x is not None
    assert x.type is FieldType.ORDINAL
    s = spec('plt.bar(["2010", "2015", "2020"], [1, 2, 3])')
    assert s.data.columns["x"] == (2010, 2015, 2020)


def test_inversion_one_sided_limits_log_and_hidden_ticks() -> None:
    y = spec("plt.plot([1, 2], [5, 9])\nplt.gca().invert_yaxis()").layers[0].encoding.y
    assert y is not None
    assert y.scale.reverse is True
    assert y.scale.domain == pytest.approx((4.8, 9.2))
    y = spec('plt.bar(["a"], [99])\nplt.ylim(bottom=95)').layers[0].encoding.y
    assert y is not None
    assert y.scale.domain == pytest.approx((95, 99 * 1.05))
    y = spec("plt.plot([1, 2], [10, 1000])\nplt.yscale('log')").layers[0].encoding.y
    assert y is not None
    assert y.scale.type is ScaleType.LOG
    y = spec("plt.plot([1, 2], [1, 2])\nplt.yticks([])").layers[0].encoding.y
    assert y is not None
    assert y.axis is not None
    assert (y.axis.labels, y.axis.ticks) == (False, False)
    y = spec("plt.plot([1, 2], [1, 2])\nplt.tick_params(labelleft=False)").layers[0].encoding.y
    assert y is not None
    assert y.axis is not None
    assert (y.axis.labels, y.axis.ticks) == (False, True)


def test_twin_axes_become_independent_layers() -> None:
    s = spec(
        "fig, ax = plt.subplots()\n"
        'ax.plot([1, 2, 3], [10, 12, 15], label="Revenue")\n'
        "ax2 = ax.twinx()\n"
        'ax2.plot([1, 2, 3], [100, 101, 103], label="Headcount")\n'
    )
    assert s.resolve.y == "independent"
    assert [layer.name for layer in s.layers] == ["Revenue", "Headcount"]
    y0, y1 = (layer.encoding.y for layer in s.layers)
    assert y0 is not None
    assert y1 is not None
    assert (y0.axis and y0.axis.orient, y1.axis and y1.axis.orient) == ("left", "right")
    assert s.layers[1].encoding.x == s.layers[0].encoding.x  # one shared x column


def test_pie_is_read_as_shares() -> None:
    s = spec('plt.pie([30, 10, 60], labels=["A", "B", "C"])')
    assert s.layers[0].mark.type is MarkType.ARC
    assert s.data.columns == {"share": (30.0, 10.0, 60.0), "label": ("A", "B", "C")}
    assert spec("plt.pie([1, 1, 2])").data.columns["share"] == (25.0, 25.0, 50.0)


def test_scatter_sizes_literal_and_symbolic() -> None:
    size = spec("plt.scatter([1, 2], [3, 4], s=[10, 40])").layers[0].encoding.size
    assert size is not None
    assert size.mapping == "area"
    s = spec("pop = [1, 4]\nplt.scatter([1, 2], [3, 4], s=[3 * p ** 2 for p in pop])")
    size = s.layers[0].encoding.size
    assert size is not None
    assert size.mapping == "radius"
    assert s.data.columns["size"] == (1.0, 4.0)  # the values, not the squared sizes
    s = spec("pop = [1, 4]\nsizes = [p * 20 for p in pop]\nplt.scatter([1, 2], [3, 4], s=sizes)")
    size = s.layers[0].encoding.size
    assert size is not None
    assert size.mapping == "area"


def test_styling_and_output_calls_are_accepted_and_ignored() -> None:
    s = spec(
        "import matplotlib\n"
        'matplotlib.use("Agg")\n'
        'plt.plot([1, 2], [3, 4], color="red", marker="o", linewidth=2)\n'
        "plt.grid(True)\n"
        "plt.legend()\n"
        "plt.tight_layout()\n"
        'plt.savefig("out.png")\n'
        "plt.show()\n"
    )
    assert len(s.layers) == 1


def test_other_import_spellings() -> None:
    code = 'from matplotlib import pyplot as p\np.bar(["a"], [1])'
    assert parse_matplotlib(code).spec.layers
    code = 'import matplotlib.pyplot\nmatplotlib.pyplot.bar(["a"], [1])'
    assert parse_matplotlib(code).spec.layers


def test_output_compiles_to_vega_lite() -> None:
    vl: Any = to_vega_lite(spec('plt.bar(["a", "b"], [96, 99])\nplt.ylim(95, 100)'))
    assert vl["layer"][0]["encoding"]["y"]["scale"]["domain"] == [95, 100]


# --- rejections -----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("code", "what"),
    [
        ("import numpy as np\n", "importing `numpy`"),
        ("for v in [1, 2]:\n    plt.plot([v], [v])\n", "a loop"),
        ("if True:\n    plt.plot([1], [1])\n", "a conditional"),
        ("def f():\n    pass\n", "a function definition"),
        ("data = open('d.csv').read()\n", "computed value"),
        ("y = [1, 2]\ny += [3]\n", "updating a variable"),
        ("n = 3\nplt.plot([n * 2, 1])\n", "the computed value `[n * 2, 1]`"),
        ("plt.plot(sales)\n", "the variable `sales`"),
        ("plt.plot([1, 2], [3, 4], [5, 6])\n", "several series in one call"),
        ('plt.bar(["a"], [1], bottom=[2])\n', "keyword `bottom=`"),
        ("fig, axs = plt.subplots(2, 1)\n", "several subplots"),
        ("plt.hist([1, 2, 3])\n", "plt.hist"),
        ("plt.xticks([1, 2])\n", "setting tick positions"),
        ("plt.yscale('symlog')\n", "only linear and log"),
        ("plt.pie([1, 2], normalize=False)\n", "unnormalized pie"),
    ],
)
def test_unsupported_code_is_rejected_with_a_cli_hint(code: str, what: str) -> None:
    error = rejected(code)
    assert error.code == "unsupported"
    assert what in error.message
    assert "chartlint check script.py" in error.message
    assert error.path.startswith("line ")


def test_rejections_name_the_line() -> None:
    error = rejected('plt.bar(["a"], [1])\nimport pandas\n')
    assert error.path == "line 3"
    assert error.message.startswith("Line 3:")


def test_code_that_draws_nothing() -> None:
    assert "doesn't draw a chart" in rejected("x = [1, 2]\n").message


def test_syntax_errors_are_invalid_input() -> None:
    error = rejected("plt.bar([1, 2]\n")
    assert error.code == "invalid"
    assert "syntax error" in error.message


def test_mismatched_lengths_and_mixed_series() -> None:
    assert "different lengths" in rejected("plt.plot([1, 2], [1, 2, 3])").message
    error = rejected("plt.plot([1, 2], [1, 2])\nplt.plot([1, 2, 3], [1, 2, 3])")
    assert "different numbers of points" in error.message


def test_size_limits_guard_the_parser() -> None:
    error = rejected("#" * (MAX_SOURCE_CHARS + 1), header=False)
    assert "over 200,000 characters" in error.message
    assert "more than" in rejected("plt.plot(range(10000000))").message
    deep = "x = " + "[" * 5000 + "]" * 5000
    assert rejected(deep).code in ("invalid", "unsupported")
