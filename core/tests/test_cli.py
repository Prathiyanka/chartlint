"""The ``chartlint check`` command."""

import json
from collections.abc import Callable
from pathlib import Path

import pytest

from chartlint.cli import main

pytest.importorskip("matplotlib")

TRUNCATED = """\
import matplotlib.pyplot as plt

quarters = ["Q1", "Q2", "Q3"]
sales = [96, 97.5, 99]
fig, ax = plt.subplots()
ax.bar(quarters, sales)
ax.set_ylim(95, 100)
ax.set_ylabel("Sales")
ax.set_title("Quarterly sales")
plt.show()
"""

COMPUTED = """\
import matplotlib.pyplot as plt

values = [96 + i * 1.5 for i in range(3)]  # computed: only running the script sees it
plt.bar(["Q1", "Q2", "Q3"], values)
plt.ylim(95, 100)
plt.ylabel("Sales")
"""

HONEST = """\
import matplotlib.pyplot as plt
plt.bar(["Q1", "Q2"], [96, 99])
plt.ylabel("Sales")
"""


@pytest.fixture
def run(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Callable[..., tuple[int, str, str]]:
    def _run(name: str, content: str, *args: str) -> tuple[int, str, str]:
        path = tmp_path / name
        path.write_text(content, encoding="utf-8")
        code = main(["check", str(path), *args])
        captured = capsys.readouterr()
        return code, captured.out, captured.err

    return _run


Run = Callable[..., tuple[int, str, str]]


def test_running_a_script_reports_its_issues(run: Run, tmp_path: Path) -> None:
    code, out, _ = run("chart.py", TRUNCATED)
    assert code == 1
    assert "chart.py, figure 1: Quarterly sales" in out
    assert "[high] Bar chart y-axis doesn't start at zero" in out
    assert "Fix: Start the y-axis at 0" in out


def test_runtime_values_need_the_script_to_run(run: Run, tmp_path: Path) -> None:
    code, out, _ = run("computed.py", COMPUTED)
    assert code == 1
    assert "doesn't start at zero" in out
    code, _, err = run("computed.py", COMPUTED, "--static")
    assert code == 2
    assert "can't be read without running the script" in err
    assert "run `chartlint check computed.py` on your machine" in err
    assert "web version" not in err


def test_static_mode_never_runs_the_script(run: Run, tmp_path: Path) -> None:
    sentinel = tmp_path / "ran.txt"
    script = TRUNCATED + f"open({str(sentinel)!r}, 'w').write('ran')\n"
    code, _, err = run("chart.py", script, "--static")
    assert code == 2
    assert "Line 11" in err
    assert not sentinel.exists()


def test_honest_chart_exits_zero(run: Run, tmp_path: Path) -> None:
    code, out, _ = run("honest.py", HONEST)
    assert code == 0
    assert "No issues found." in out


def test_fail_on_threshold(run: Run, tmp_path: Path) -> None:
    assert run("chart.py", TRUNCATED, "--fail-on", "never")[0] == 0
    no_title = HONEST.replace('plt.ylabel("Sales")\n', "")
    assert run("low.py", no_title)[0] == 0  # a missing title is low severity
    assert run("low.py", no_title, "--fail-on", "low")[0] == 1


def test_json_output(run: Run, tmp_path: Path) -> None:
    code, out, _ = run("chart.py", TRUNCATED, "--json")
    assert code == 1
    (entry,) = json.loads(out)
    assert entry["chart"] == "figure 1"
    assert [i["rule_id"] for i in entry["report"]["issues"]] == ["truncated-y-axis"]


def test_every_figure_and_subplot_is_checked(run: Run, tmp_path: Path) -> None:
    script = (
        "import matplotlib.pyplot as plt\n"
        "fig, (a, b) = plt.subplots(1, 2)\n"
        'a.bar(["x"], [1]); a.set_ylabel("A")\n'
        'b.plot([1, 2], [3, 4]); b.set_ylabel("B")\n'
        "plt.figure()\n"
        'plt.pie([1, 2], labels=["p", "q"])\n'
    )
    _, out, _ = run("many.py", script)
    assert "figure 1, chart 1" in out
    assert "figure 1, chart 2" in out
    assert "figure 2" in out


def test_vega_lite_json_files(run: Run, tmp_path: Path) -> None:
    vl = {
        "data": {"values": [{"q": "Q1", "v": 96}, {"q": "Q2", "v": 99}]},
        "mark": "bar",
        "encoding": {
            "x": {"field": "q", "type": "ordinal"},
            "y": {"field": "v", "type": "quantitative", "scale": {"domain": [95, 100]}},
        },
    }
    code, out, _ = run("chart.json", json.dumps(vl))
    assert code == 1
    assert "doesn't start at zero" in out


@pytest.mark.parametrize(
    ("name", "content", "message"),
    [
        ("boom.py", "raise ValueError('bad data')\n", "raised ValueError: bad data"),
        ("empty.py", "x = 1\n", "didn't leave any matplotlib figures open"),
        ("quit.py", "import sys\nsys.exit(3)\n", "exited with status 3"),
        ("notes.txt", "hello", "Expected a .py script"),
        ("bad.json", "{not json", "isn't valid JSON"),
    ],
)
def test_unreadable_input_exits_two(run: Run, name: str, content: str, message: str) -> None:
    code, _, err = run(name, content)
    assert code == 2
    assert message in err


def test_missing_file(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["check", str(tmp_path / "nope.py")]) == 2
    assert "No such file" in capsys.readouterr().err


def test_several_files_in_one_run(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / "bad.py").write_text(TRUNCATED, encoding="utf-8")
    (tmp_path / "good.py").write_text(HONEST, encoding="utf-8")
    paths = [str(tmp_path / "bad.py"), str(tmp_path / "good.py")]
    assert main(["check", *paths, "--static"]) == 1
    out = capsys.readouterr().out
    assert "bad.py, chart: Quarterly sales" in out
    assert "good.py, chart" in out
    assert main(["check", *paths, "--static", "--json"]) == 1
    entries = json.loads(capsys.readouterr().out)
    assert [Path(e["file"]).name for e in entries] == ["bad.py", "good.py"]


def test_one_unreadable_file_still_reports_the_others(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "bad.py").write_text(TRUNCATED, encoding="utf-8")
    code = main(["check", str(tmp_path / "missing.py"), str(tmp_path / "bad.py"), "--static"])
    captured = capsys.readouterr()
    assert code == 2  # a file named on the command line couldn't be read
    assert "No such file" in captured.err
    assert "doesn't start at zero" in captured.out


@pytest.mark.parametrize("depth", [65, 5_000, 100_000])
def test_deeply_nested_json_is_an_error_not_a_crash(run: Run, depth: int) -> None:
    # Whether json.loads itself gives up depends on the platform; the answer mustn't.
    deep = '{"a": ' * depth + "1" + "}" * depth
    spec = '{"mark": "bar", "data": {"values": [' + deep + "]}}"
    code, _, err = run("deep.json", spec)
    assert code == 2
    assert "nested too deeply" in err


def test_ordinary_nesting_is_fine(run: Run) -> None:
    deep = '{"a": ' * 20 + "1" + "}" * 20
    spec = '{"mark": "bar", "data": {"values": [{"x": "a", "y": 1, "n": ' + deep + "}]}}"
    _, _, err = run("ok.json", spec)  # other complaints are fine; depth is not one
    assert "nested too deeply" not in err
