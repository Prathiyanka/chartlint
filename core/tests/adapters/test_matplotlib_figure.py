"""Figure inspection, and its equivalence with the static parser on the same charts.

Each snippet here is trusted test code: it's executed (to build a real Figure) *and*
parsed statically, and both ChartSpecs must match. That pins the parser's simulation of
matplotlib (autoscale margins, sticky zero, inversion, categories, twin axes, plot size)
to what matplotlib actually draws.
"""

import math
from collections.abc import Iterator
from typing import Any

import pytest

matplotlib = pytest.importorskip("matplotlib")
matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402

from chartlint.adapters import AdapterError, parse_matplotlib  # noqa: E402
from chartlint.adapters.matplotlib_figure import inspect_axes, inspect_figure  # noqa: E402
from chartlint.spec import ChartSpec, FieldType  # noqa: E402

HEADER = "import matplotlib.pyplot as plt\n"


@pytest.fixture(autouse=True)
def _close_figures() -> Iterator[None]:
    yield
    plt.close("all")


def figure_spec(code: str) -> ChartSpec:
    namespace: dict[str, Any] = {"__name__": "__snippet__"}
    exec(compile(HEADER + code, "<snippet>", "exec"), namespace)  # trusted test code
    (result,) = inspect_figure(plt.gcf())
    return result.spec


def static_spec(code: str) -> ChartSpec:
    return parse_matplotlib(HEADER + code).spec


def _normalize(value: Any) -> Any:
    if isinstance(value, float):
        return 0.0 if value == 0 else round(value, 9 - math.floor(math.log10(abs(value))))
    if isinstance(value, dict):
        return {k: _normalize(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_normalize(v) for v in value]
    return value


def comparable(spec: ChartSpec) -> Any:
    dump = spec.model_dump(mode="json")
    # Figure inspection can't tell a default figsize from an explicit one.
    dump["meta"]["provenance"] = {
        k: v for k, v in dump["meta"]["provenance"].items() if not k.startswith("/size/")
    }
    return _normalize(dump)


EQUIVALENT = {
    "truncated bars": (
        "fig, ax = plt.subplots(figsize=(6, 4))\n"
        'ax.bar(["Q1", "Q2", "Q3"], [96, 97.5, 99])\n'
        "ax.set_ylim(95, 100)\n"
        'ax.set_ylabel("Revenue ($M)")\n'
        'ax.set_title("Revenue")\n'
    ),
    "autoscaled bars": 'plt.bar(["a", "b", "c"], [50, 75, 99])\n',
    "negative bars": 'plt.bar(["a", "b"], [-5, -20])\n',
    "line, numeric x": "plt.plot([1, 2, 3, 5], [10, 12, 11, 15])\n",
    "line, implicit x": "plt.plot([3, 1, 2])\n",
    "inverted line": 'plt.plot(["a", "b", "c"], [5, 7, 9])\nplt.gca().invert_yaxis()\n',
    "inverted categories": 'plt.bar(["a", "b"], [1, 2])\nplt.gca().invert_xaxis()\n',
    "horizontal bars": (
        'plt.barh(["Support", "Sales", "Billing"], [96, 92, 94])\n'
        "plt.xlim(90, 100)\n"
        'plt.xlabel("Satisfied (%)")\n'
    ),
    "one-sided limit": 'plt.bar(["a", "b"], [97, 99])\nplt.ylim(bottom=95)\n',
    "descending limits": "plt.plot([1, 2], [1, 2])\nplt.ylim(3, 0)\n",
    "log scale": "plt.plot([1, 2, 3], [10, 100, 1000])\nplt.yscale('log')\n",
    "string years": 'plt.bar(["2010", "2015", "2020", "2021"], [3, 4, 6, 7])\n',
    "scatter with sizes": "plt.scatter([1, 2, 3], [4, 5, 6], s=[10, 40, 90])\n",
    "pie": 'plt.pie([30, 10, 60], labels=["A", "B", "C"])\n',
    "wide figure": "plt.figure(figsize=(16, 2))\nplt.plot([1, 2, 3], [1, 4, 9])\n",
    "hidden ticks": 'plt.bar(["a", "b"], [96, 99])\nplt.ylim(95, 100)\nplt.yticks([])\n',
    "hidden tick labels": "plt.plot([1, 2], [1, 2])\nplt.tick_params(labelleft=False)\n",
    "two labelled series": (
        'plt.plot([1, 2, 3], [1, 2, 3], label="A")\nplt.plot([1, 2, 3], [3, 2, 1], label="B")\n'
    ),
    "twin axes": (
        "fig, ax = plt.subplots()\n"
        'ax.plot([1, 2, 3], [10, 12, 15], label="Revenue")\n'
        'ax.set_ylabel("Revenue ($K)")\n'
        "ax2 = ax.twinx()\n"
        'ax2.plot([1, 2, 3], [100, 101, 103], label="Headcount")\n'
        "ax2.set_ylim(99, 104)\n"
    ),
}


@pytest.mark.parametrize("code", EQUIVALENT.values(), ids=EQUIVALENT.keys())
def test_both_adapters_read_the_same_chart(code: str) -> None:
    assert comparable(figure_spec(code)) == comparable(static_spec(code))


# --- what only figure inspection can see ----------------------------------------------


def test_runtime_computed_data_is_read() -> None:
    spec = figure_spec("xs = list(range(5))\nplt.plot(xs, [x * x for x in xs])\n")
    assert spec.data.columns["y"] == (0.0, 1.0, 4.0, 9.0, 16.0)


def test_dates_are_a_continuous_time_axis() -> None:
    import datetime as dt

    fig, ax = plt.subplots()
    ax.plot([dt.date(2020, 1, 1), dt.date(2021, 6, 1)], [1, 2])  # type: ignore[arg-type]
    (result,) = inspect_figure(fig)
    x = result.spec.layers[0].encoding.x
    assert x is not None
    assert x.type is FieldType.TEMPORAL
    assert result.spec.data.columns["x"] == ("2020-01-01", "2021-06-01")


def test_reference_lines_and_text_are_ignored_with_a_notice() -> None:
    fig, ax = plt.subplots()
    ax.plot([1, 2], [1, 2])
    ax.axhline(1.5)
    ax.text(1, 1, "note")
    (result,) = inspect_figure(fig)
    assert len(result.spec.layers) == 1
    messages = " ".join(n.message for n in result.notices)
    assert "reference lines" in messages
    assert "text annotations" in messages


def test_each_subplot_is_its_own_chart() -> None:
    fig, (a, b) = plt.subplots(1, 2)
    a.bar(["x", "y"], [1, 2])
    b.plot([1, 2], [3, 4])
    results = inspect_figure(fig)
    assert [r.spec.layers[0].mark.type.value for r in results] == ["bar", "line"]
    assert inspect_axes(b).spec.layers[0].mark.type.value == "line"
    assert results[0].spec.size.width < 6.4 * 100 * 0.775  # half the figure's width


def test_empty_figures_are_rejected() -> None:
    fig, ax = plt.subplots()
    ax.text(0.5, 0.5, "nothing to see")
    with pytest.raises(AdapterError, match="no bars, lines, points or pies"):
        inspect_figure(fig)


def test_tight_layout_changes_the_plot_size_figure_inspection_reports() -> None:
    fig, ax = plt.subplots(figsize=(8, 4))
    ax.plot([1, 2], [1, 2])
    before = inspect_figure(fig)[0].spec.size
    fig.tight_layout()
    after = inspect_figure(fig)[0].spec.size
    assert after.width > before.width
