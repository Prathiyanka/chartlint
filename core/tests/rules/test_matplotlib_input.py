"""Every rule triggers on matplotlib input, through both adapters where both can see it.

Area encoding is the one exception: the static parser reads ``s=[v ** 2 for v in pop]``
symbolically and knows the radius tracks the value. A live Figure only holds the squared
sizes, which matplotlib draws as areas, so figure inspection can't tell. The test pins
that limitation down rather than hiding it.
"""

from collections.abc import Iterator
from typing import Any

import pytest

from chartlint.adapters import parse_matplotlib, parse_vega_lite, to_vega_lite
from chartlint.analysis import RuleEngine, discover_rules, run_pipeline
from chartlint.spec import ChartSpec

matplotlib = pytest.importorskip("matplotlib")
matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402

from chartlint.adapters.matplotlib_figure import inspect_figure  # noqa: E402

ENGINE = RuleEngine()
HEADER = "import matplotlib.pyplot as plt\n"

CASES: dict[str, str] = {
    "truncated-y-axis": (
        'plt.bar(["Q1", "Q2", "Q3"], [96, 97.5, 99])\nplt.ylim(95, 100)\nplt.ylabel("Revenue")\n'
    ),
    "truncated-x-axis": (
        'plt.barh(["Support", "Sales"], [96, 92])\nplt.xlim(90, 100)\nplt.xlabel("Satisfied (%)")\n'
    ),
    "inverted-axis": (
        'plt.plot([1, 2, 3], [12, 19, 31])\nplt.ylabel("Incidents")\nplt.gca().invert_yaxis()\n'
    ),
    "missing-axis-labels": 'plt.bar(["a", "b"], [96, 99])\nplt.ylim(95, 100)\nplt.yticks([])\n',
    "extreme-aspect-ratio": (
        "plt.figure(figsize=(16, 2))\nplt.plot([1, 2, 3, 4], [1, 4, 9, 16])\nplt.ylabel('Users')\n"
    ),
    "pie-chart": (
        "plt.pie([31, 22, 14, 9, 8, 6, 4, 3, 3], "
        'labels=["A", "B", "C", "D", "E", "F", "G", "H", "I"])\n'
    ),
    "uneven-time-intervals": (
        'plt.plot(["1990", "2000", "2010", "2020", "2021"], [120, 170, 220, 330, 360])\n'
        'plt.ylabel("Price")\n'
    ),
    "dual-axis-mismatch": (
        "fig, ax = plt.subplots()\n"
        'ax.plot([1, 2, 3], [26, 32, 38], label="Spend")\n'
        'ax.set_ylabel("Spend")\n'
        "ax2 = ax.twinx()\n"
        'ax2.plot([1, 2, 3], [501.5, 503, 504.5], label="Revenue")\n'
        'ax2.set_ylabel("Revenue")\n'
        "ax2.set_ylim(501, 505)\n"
        "ax.set_ylim(0, 40)\n"
    ),
    "area-encoding": (
        "pop = [1, 2, 4]\n"
        "plt.scatter([1, 2, 3], [2, 3, 1], s=[50 * p ** 2 for p in pop])\n"
        'plt.xlabel("Longitude")\nplt.ylabel("Latitude")\n'
    ),
}
STATIC_ONLY = {"area-encoding"}


@pytest.fixture(autouse=True)
def _close_figures() -> Iterator[None]:
    yield
    plt.close("all")


def static(code: str) -> ChartSpec:
    return parse_matplotlib(HEADER + code).spec


def figure(code: str) -> ChartSpec:
    exec(compile(HEADER + code, "<case>", "exec"), {"__name__": "__case__"})  # trusted
    return inspect_figure(plt.gcf())[0].spec


def rule_ids(spec: ChartSpec) -> set[str]:
    return {issue.rule_id for issue in ENGINE.analyze(spec)}


def test_every_rule_has_a_matplotlib_case() -> None:
    assert set(CASES) == {rule.id for rule in discover_rules()}


@pytest.mark.parametrize("rule_id", CASES)
def test_rule_triggers_on_parsed_code(rule_id: str) -> None:
    assert rule_id in rule_ids(static(CASES[rule_id]))


@pytest.mark.parametrize("rule_id", sorted(set(CASES) - STATIC_ONLY))
def test_rule_triggers_on_an_inspected_figure(rule_id: str) -> None:
    assert rule_id in rule_ids(figure(CASES[rule_id]))


def test_figure_inspection_cannot_see_radius_scaled_sizes() -> None:
    spec = figure(CASES["area-encoding"])
    size = spec.layers[0].encoding.size
    assert size is not None
    assert size.mapping == "area"  # matplotlib's s is an area; the squaring is invisible
    assert "area-encoding" not in rule_ids(spec)


@pytest.mark.parametrize("rule_id", CASES)
def test_fixes_apply_and_the_corrected_chart_renders_clean(rule_id: str) -> None:
    report = run_pipeline(static(CASES[rule_id]), engine=ENGINE)
    assert rule_id in {f.rule_id for f in report.fixes}
    assert report.corrected is not None
    compiled: Any = to_vega_lite(report.corrected)
    reparsed = parse_vega_lite(compiled).spec
    assert rule_id not in rule_ids(reparsed)
