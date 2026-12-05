"""Choosing files to check: patterns, path lists, limits, and hostile file names."""

import json
import os
from pathlib import Path

import pytest

from chartlint.cli import main
from chartlint.discover import glob_regex, read_path_list, select

TRUNCATED_VL = {
    "title": "Revenue",
    "data": {"values": [{"q": "Q1", "v": 96}, {"q": "Q2", "v": 99}]},
    "mark": "bar",
    "encoding": {
        "x": {"field": "q", "type": "ordinal"},
        "y": {"field": "v", "type": "quantitative", "scale": {"domain": [95, 100]}},
    },
}
HONEST_PY = (
    'import matplotlib.pyplot as plt\nplt.bar(["Q1", "Q2"], [96, 99])\nplt.ylabel("Sales")\n'
)

#: Valid file names on Windows, macOS and Linux that would break a careless shell script.
HOSTILE_NAMES = [
    "$(touch pwned).vl.json",
    "`touch pwned` chart.vl.json",
    "it's; rm -rf ~ & echo.vl.json",
    "spaces   and -dashes.vl.json",
]
if os.name != "nt":  # Windows forbids these characters in file names
    HOSTILE_NAMES += ['"quoted" $HOME.vl.json', "tab\there.vl.json", "new\nline.vl.json"]


@pytest.mark.parametrize(
    ("pattern", "path", "expected"),
    [
        ("**/*.py", "a.py", True),
        ("**/*.py", "src/charts/a.py", True),
        ("*.py", "src/a.py", False),
        ("charts/*.vl.json", "charts/a.vl.json", True),
        ("charts/*.vl.json", "charts/deep/a.vl.json", False),
        ("charts/**", "charts/deep/a.vl.json", True),
        ("./charts/?.json", "charts/a.json", True),
        ("**/*.vl.json", "a.json", False),
        ("[ab].py", "a.py", False),  # brackets are literal, not a character class
        ("**/*.py", "dir/new\nline.py", True),
    ],
)
def test_glob_patterns(pattern: str, path: str, expected: bool) -> None:
    assert bool(glob_regex(pattern).fullmatch(path)) is expected


def test_path_list_reads_plain_lines_and_json_strings() -> None:
    text = 'plain.py\n"with\\nnewline.vl.json"\n\n"not json\n"\\u0024(x).py"\n'
    assert read_path_list(text) == ["plain.py", "with\nnewline.vl.json", "$(x).py"]


def test_listed_paths_never_leave_the_root(tmp_path: Path) -> None:
    listed = ["../outside.py", "/etc/passwd.py", "C:/x.py", "a/../../b.py", "ok/chart.py"]
    assert select(tmp_path, ["**/*.py"], listed, max_files=10).paths == ("ok/chart.py",)


def test_max_files_caps_the_selection(tmp_path: Path) -> None:
    listed = [f"c{i}.vl.json" for i in range(5)]
    selection = select(tmp_path, ["**/*.vl.json"], listed, max_files=3)
    assert selection.paths == ("c0.vl.json", "c1.vl.json", "c2.vl.json")
    assert selection.over_limit == 2


def test_walk_skips_dependencies_and_dot_folders(tmp_path: Path) -> None:
    for folder in ["charts", "node_modules/pkg", ".git", ".venv/lib"]:
        (tmp_path / folder).mkdir(parents=True)
        (tmp_path / folder / "a.vl.json").write_text("{}", encoding="utf-8")
    assert select(tmp_path, ["**/*.vl.json"], None, max_files=10).paths == ("charts/a.vl.json",)


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _check(capsys: pytest.CaptureFixture[str], *args: str) -> tuple[int, str, str]:
    code = main(["check", "--static", *args])
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def test_hostile_file_names_are_just_names(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    for name in HOSTILE_NAMES:
        (repo / name).write_text(json.dumps(TRUNCATED_VL), encoding="utf-8")
    listing = repo / "changed.txt"
    listing.write_text("\n".join(json.dumps(n) for n in HOSTILE_NAMES), encoding="utf-8")
    code, out, _ = _check(capsys, "--paths-from", str(listing), "--fail-on", "never")
    assert code == 0
    for name in HOSTILE_NAMES:
        assert f"{name}, chart: Revenue" in out
    assert not (repo / "pwned").exists()


def test_found_files_that_cant_be_read_are_notes(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (repo / "honest.py").write_text(HONEST_PY, encoding="utf-8")
    (repo / "helpers.py").write_text("def f():\n    return 1\n", encoding="utf-8")
    (repo / "dynamic.py").write_text(
        "import matplotlib.pyplot as plt\nplt.bar(load(), load())\n", encoding="utf-8"
    )
    nested = "import matplotlib.pyplot as plt\nx = " + "(" * 5000 + "1" + ")" * 5000 + "\n"
    (repo / "nested.py").write_text(nested, encoding="utf-8")
    (repo / "big.vl.json").write_text(" " * 2000 + "{}", encoding="utf-8")
    code, out, err = _check(
        capsys, "--include", "**/*.py", "--include", "*.vl.json", "--max-bytes", "1000"
    )
    assert code == 0  # nothing found was misleading; unreadable found files don't fail
    assert err == ""
    assert "honest.py, chart" in out
    assert "helpers.py" not in out  # doesn't import matplotlib: not a chart script
    assert "dynamic.py: not checked, dynamic.py: Line 2" in out
    assert "nested.py: not checked" in out
    assert "big.vl.json: not checked, larger than the 1,000-byte limit" in out


def test_named_files_over_the_limit_are_errors(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (repo / "big.vl.json").write_text(" " * 2000 + "{}", encoding="utf-8")
    code, _, err = _check(capsys, "big.vl.json", "--max-bytes", "1000")
    assert code == 2
    assert "big.vl.json: skipped, larger than the 1,000-byte limit" in err


def test_max_files_note(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    for i in range(3):
        (repo / f"c{i}.vl.json").write_text(json.dumps(TRUNCATED_VL), encoding="utf-8")
    code, out, _ = _check(capsys, "--include", "*.vl.json", "--max-files", "2")
    assert code == 1
    assert "c2.vl.json" not in out
    assert "1 more matching file wasn't checked (the limit is 2 files per run)" in out


def test_symlinks_are_not_followed(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    secret = repo.parent / f"{repo.name}-secret.json"
    secret.write_text('{"token": "s3cret"}', encoding="utf-8")
    try:
        (repo / "chart.vl.json").symlink_to(secret)
    except OSError:
        pytest.skip("creating symlinks needs extra privileges here")
    code, out, _ = _check(capsys, "--include", "*.vl.json")
    assert code == 0
    assert "chart.vl.json: not checked, it's a symbolic link" in out
    assert "s3cret" not in out


def test_nothing_to_check_is_an_error(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["check"]) == 2
    assert "name a file to check" in capsys.readouterr().err
