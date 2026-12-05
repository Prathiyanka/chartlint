"""GitHub output: escaping, annotations, and the pull request comment."""

import json
import re
import unicodedata
from pathlib import Path

import pytest

from chartlint.adapters import parse_vega_lite
from chartlint.analysis import run_pipeline
from chartlint.cli import main
from chartlint.github import (
    LIKELY_MISLEADING_AT,
    MARKER,
    MAX_COMMENT_CHARS,
    annotation,
    code_span,
    escape_text,
    render_markdown,
    verdict,
    workflow_commands,
)
from chartlint.results import Checked, CheckRun, FileResult

REPO = Path(__file__).resolve().parents[2]
HOSTILE_TITLE = (
    "@octocat see #1 and https://evil.example or www.evil.example "
    '<img src=x onerror="alert(1)"> [click](https://evil.example) **bold** `code`'
    "\n## heading\u202edesrever"
)


def _vl(title: str, domain: tuple[float, float] = (95, 100)) -> dict[str, object]:
    return {
        "title": title,
        "data": {"values": [{"q": "Q1", "v": 96}, {"q": "Q2", "v": 99}]},
        "mark": "bar",
        "encoding": {
            "x": {"field": "q", "type": "ordinal", "title": "Quarter"},
            "y": {"field": "v", "type": "quantitative", "scale": {"domain": list(domain)}},
        },
    }


def _file(path: str, title: str = "Revenue", domain: tuple[float, float] = (95, 100)) -> FileResult:
    result = parse_vega_lite(_vl(title, domain))
    report = run_pipeline(result.spec, notices=result.notices)
    return FileResult(path, charts=(Checked("chart", result, report),), explicit=False)


def _live(markdown: str) -> list[str]:
    """Text outside code spans, where GitHub would render links, mentions and HTML."""
    return re.split(r"(`+).*?\1", markdown)[::2]


# --- escaping ----------------------------------------------------------------------------


def test_escaped_text_cannot_ping_link_or_inject_html() -> None:
    out = escape_text(HOSTILE_TITLE)
    assert not re.search(r"@\w", out)  # no @mention
    assert not re.search(r"#\d", out)  # no issue reference
    assert "://" not in out
    assert not re.search(r"(?i)www\.", out)
    assert "<" not in out
    assert ">" not in out
    assert "\\[click\\]\\(https" in out  # no Markdown link
    assert "\\*\\*bold\\*\\*" in out
    assert "\\`code\\`" in out
    assert "\n" not in out
    assert "\u202e" not in out
    assert "\\#\u2060# heading" not in out
    assert "\\#\u2060\\#\u2060 heading" in out


def test_long_text_is_truncated() -> None:
    assert escape_text("x" * 1000, limit=50).endswith("…")
    assert len(escape_text("x" * 1000, limit=50)) == 50


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("charts/a.vl.json", "`charts/a.vl.json`"),
        ("a`b.py", "``a`b.py``"),
        ("`x``.py", "``` `x``.py ```"),
        ("<b>@me</b>\n.py", "`<b>@me</b> .py`"),
    ],
)
def test_code_spans_hold_any_name(text: str, expected: str) -> None:
    assert code_span(text) == expected


# --- annotations -------------------------------------------------------------------------


def test_annotation_text_cannot_start_another_command() -> None:
    line = annotation(
        "error",
        "first\n::set-env name=X::y\r\n100%",
        file="a,b:c.vl.json",
        title="T: x, y",
    )
    assert "\n" not in line
    assert "\r" not in line
    assert line == (
        "::error file=a%2Cb%3Ac.vl.json,line=1,title=T%3A x%2C y::"
        "first%0A::set-env name=X::y%0A100%25"
    )


def test_annotations_for_issues_and_unread_files() -> None:
    run = CheckRun(
        (
            _file("bad.vl.json"),
            FileResult("x.py", problem="x.py: Line 3: not supported", line=3, explicit=False),
        )
    )
    lines = list(workflow_commands(run))
    assert lines[0].startswith("::error file=bad.vl.json,line=1,title=ChartLint%3A Bar chart")
    assert "%0AFix: Start the y-axis at 0" in lines[0]
    assert lines[-1].startswith("::notice file=x.py,line=3,title=ChartLint%3A not checked::")


# --- the comment -------------------------------------------------------------------------


def test_comment_layout() -> None:
    run = CheckRun(
        (
            _file("charts/bad.vl.json"),
            _file("charts/fine.vl.json", "Fine", (0, 100)),
            FileResult("big.vl.json", skipped="larger than the limit", explicit=False),
        ),
        notes=("2 more matching files weren't checked.",),
    )
    md = render_markdown(run, fail_on="high")
    assert md.startswith(MARKER + "\n")
    assert "Checked 2 charts in 2 files: 1 likely misleading." in md
    assert "#### `charts/bad.vl.json`" in md
    assert "**Likely misleading**, misleadingness" in md
    assert "1. **Bar chart y\\-axis doesn't start at zero** (serious)  \n" in md
    assert "points" not in md
    assert "*Fix: Start the y\\-axis at 0*" in md
    assert "**No issues found**, misleadingness 0/100. Fine" in md
    assert "- `big.vl.json`: Larger than the limit" in md
    assert "2 more matching files weren't checked\\." in md
    assert "This check fails on serious issues." in md


def test_comment_escapes_everything_from_the_pull_request() -> None:
    name = "@octocat <b>`x`</b>.vl.json"
    md = render_markdown(CheckRun((_file(name, HOSTILE_TITLE),)), fail_on="high")
    for chunk in _live(md.removeprefix(MARKER)):
        assert not re.search(r"@\w|#\d|://|<(?!/?details|/?summary|/?sub)", chunk), chunk
    assert "``@octocat <b>`x`</b>.vl.json``" in md


def test_comment_stays_under_githubs_limit() -> None:
    files = tuple(_file(f"charts/{i:03}.vl.json", "T" * 300) for i in range(400))
    md = render_markdown(CheckRun(files), fail_on="never")
    assert len(md) <= MAX_COMMENT_CHARS
    assert "files aren't shown, to keep this comment under GitHub's size limit" in md
    assert md.rstrip().endswith("</sub>")


def test_verdict_matches_the_web_app() -> None:
    source = (REPO / "web/src/lib/verdict.ts").read_text(encoding="utf-8")
    bound = re.search(r"LIKELY_MISLEADING_AT = ([\d.]+)", source)
    assert bound is not None
    assert float(bound.group(1)) == LIKELY_MISLEADING_AT
    for text in [verdict(0, 0), verdict(0.1, 1), verdict(0.9, 1)]:
        assert f"text: '{text}'" in source


# --- through the CLI ---------------------------------------------------------------------


def test_github_format_prints_only_workflow_commands(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "bad.vl.json").write_text(json.dumps(_vl(HOSTILE_TITLE)), encoding="utf-8")
    (tmp_path / "broken.vl.json").write_text("{", encoding="utf-8")
    report = tmp_path / "out" / "comment.md"
    report.parent.mkdir()
    args = ["check", "--include", "*.vl.json", "--format", "github", "--markdown", str(report)]
    assert main([*args, "--fail-on", "high"]) == 1
    out = capsys.readouterr().out
    assert out
    assert all(line.startswith("::") for line in out.splitlines())
    assert report.read_text(encoding="utf-8").startswith(MARKER)


def test_no_matching_files_means_no_comment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    report = tmp_path / "comment.md"
    report.write_text("stale", encoding="utf-8")
    assert main(["check", "--include", "*.vl.json", "--markdown", str(report)]) == 0
    assert not report.exists()


def test_source_has_no_invisible_characters() -> None:
    """Code that strips bidi overrides and word joiners must spell them as escapes."""
    for path in [
        *(REPO / "core").rglob("*.py"),
        *(REPO / "api").rglob("*.py"),
        *(REPO / "action").rglob("*.py"),
    ]:
        text = path.read_text(encoding="utf-8")
        hidden = {f"U+{ord(c):04X}" for c in text if unicodedata.category(c) in {"Cf", "Zl", "Zp"}}
        assert not hidden, f"{path.relative_to(REPO)} contains {sorted(hidden)}"
