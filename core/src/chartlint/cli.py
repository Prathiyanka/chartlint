"""``chartlint check``: lint charts from the command line.

    chartlint check my_script.py           # run the script locally, inspect its figures
    chartlint check my_script.py --static  # read it without running it (like the web app)
    chartlint check chart.vl.json          # a Vega-Lite spec

Running a script executes it, on your machine, exactly like ``python my_script.py`` would,
but with matplotlib's non-interactive "Agg" backend and ``plt.show()`` turned into a no-op,
so no windows open. Every figure the script leaves open is inspected. The public web API
never does this; it only parses code (see :mod:`chartlint.adapters.matplotlib_static`).

Exit status: 0 when no issue reaches ``--fail-on`` (default: medium), 1 when one does, and
2 when the input can't be read (missing file, unsupported chart, or the script raised).
"""

from __future__ import annotations

import argparse
import json
import runpy
import sys
import textwrap
from collections.abc import Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, TextIO

from chartlint.adapters import AdapterError, AdapterResult, parse_matplotlib, parse_vega_lite
from chartlint.analysis import run_pipeline
from chartlint.spec import AnalysisReport, Severity

if TYPE_CHECKING:
    from collections.abc import Iterator

SEVERITY_RANK = {Severity.INFO: 0, Severity.LOW: 1, Severity.MEDIUM: 2, Severity.HIGH: 3}
FAIL_ON = {"high": 3, "medium": 2, "low": 1, "never": 99}


class CliError(Exception):
    """A problem reading the input; printed without a traceback, exit status 2."""


@dataclass
class Checked:
    label: str  # e.g. "figure 1" or "figure 2, chart 2"
    result: AdapterResult
    report: AnalysisReport


@contextmanager
def _script_environment(path: Path) -> Iterator[Any]:
    """Agg backend, a no-op ``plt.show``, and the script's directory on ``sys.path``."""
    try:
        import matplotlib
    except ImportError as exc:  # pragma: no cover - depends on the install
        raise CliError(
            "Running scripts needs matplotlib: pip install 'chartlint[matplotlib]'. "
            "Or read the script without running it: chartlint check --static FILE"
        ) from exc
    matplotlib.use("Agg", force=True)
    import matplotlib.pyplot as plt

    plt.close("all")
    original_show, original_argv = plt.show, sys.argv
    plt.show = lambda *args, **kwargs: None
    sys.argv = [str(path)]
    sys.path.insert(0, str(path.parent))
    try:
        yield plt
    finally:
        plt.show = original_show
        sys.argv = original_argv
        if sys.path and sys.path[0] == str(path.parent):
            sys.path.pop(0)


def _run_script(path: Path, max_rows: int) -> list[tuple[str, AdapterResult]]:
    from chartlint.adapters.matplotlib_figure import inspect_figure

    with _script_environment(path) as plt:
        try:
            runpy.run_path(str(path), run_name="__main__")
        except SystemExit as exc:
            if exc.code not in (0, None):
                raise CliError(f"{path.name} exited with status {exc.code}") from exc
        except Exception as exc:
            raise CliError(f"{path.name} raised {type(exc).__name__}: {exc}") from exc
        numbers = plt.get_fignums()
        if not numbers:
            raise CliError(f"{path.name} didn't leave any matplotlib figures open")
        out: list[tuple[str, AdapterResult]] = []
        for number in numbers:
            try:
                results = inspect_figure(plt.figure(number), max_rows=max_rows)
            except AdapterError as exc:
                raise CliError(f"figure {number}: {exc.message}") from exc
            for index, result in enumerate(results, start=1):
                label = f"figure {number}" + (f", chart {index}" if len(results) > 1 else "")
                out.append((label, result))
        plt.close("all")
        return out


def _read(path: Path, *, static: bool, max_rows: int) -> list[tuple[str, AdapterResult]]:
    if not path.is_file():
        raise CliError(f"No such file: {path}")
    if path.suffix.lower() == ".json":
        try:
            vl = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise CliError(f"{path.name} isn't valid JSON: {exc}") from exc
        try:
            return [("chart", parse_vega_lite(vl, max_rows=max_rows))]
        except AdapterError as exc:
            raise CliError(f"{path.name}: {exc.message}") from exc
    if path.suffix.lower() != ".py":
        raise CliError(f"Expected a .py script or a Vega-Lite .json file, not {path.name}")
    if static:
        try:
            return [
                ("chart", parse_matplotlib(path.read_text(encoding="utf-8"), max_rows=max_rows))
            ]
        except AdapterError as exc:
            raise CliError(f"{path.name}: {exc.message}") from exc
    return _run_script(path, max_rows)


def _print_text(path: Path, checked: Sequence[Checked], out: TextIO) -> None:
    wrap = textwrap.TextWrapper(width=88, initial_indent="    ", subsequent_indent="    ")
    for item in checked:
        report = item.report
        points = round(report.score.score * 100)
        title = item.result.spec.title
        heading = f"{path.name}, {item.label}" + (f": {title}" if title else "")
        out.write(f"\n{heading}\n  Misleadingness {points}/100\n")
        if not report.issues:
            out.write("  No issues found.\n")
        fixes = {fix.issue_id: fix for fix in report.fixes}
        unfixed = {entry.issue_id: entry for entry in report.unfixed}
        for issue in report.issues:
            out.write(f"\n  [{issue.severity.value}] {issue.title}\n")
            out.write(wrap.fill(issue.explanation) + "\n")
            if issue.id in fixes:
                out.write(f"    Fix: {fixes[issue.id].description}\n")
            elif issue.id in unfixed:
                out.write(f"    Not fixed automatically: {unfixed[issue.id].message}\n")
        for notice in [*item.result.notices, *report.notices]:
            out.write(f"  note: {notice.message}\n")


def _worst(checked: Sequence[Checked]) -> int:
    ranks = [SEVERITY_RANK[i.severity] for c in checked for i in c.report.issues]
    return max(ranks, default=-1)


def check(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    path = Path(args.path)
    try:
        inputs = _read(path, static=args.static, max_rows=args.max_rows)
    except CliError as exc:
        err.write(f"chartlint: {exc}\n")
        return 2
    checked = [
        Checked(label, result, run_pipeline(result.spec, notices=result.notices))
        for label, result in inputs
    ]
    if args.json:
        payload = [{"chart": c.label, "report": c.report.model_dump(mode="json")} for c in checked]
        out.write(json.dumps(payload, indent=2) + "\n")
    else:
        _print_text(path, checked, out)
    return 1 if _worst(checked) >= FAIL_ON[args.fail_on] else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="chartlint", description="Find misleading charts and see the honest version."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    check_cmd = commands.add_parser(
        "check",
        help="check a matplotlib script or a Vega-Lite .json file",
        description=(
            "Check the charts a matplotlib script draws (it is run locally with the Agg "
            "backend), or a Vega-Lite .json spec."
        ),
    )
    check_cmd.add_argument("path", help="a .py script or a Vega-Lite .json file")
    check_cmd.add_argument(
        "--static",
        action="store_true",
        help="read a .py file without running it (only the documented subset of matplotlib)",
    )
    check_cmd.add_argument("--json", action="store_true", help="print the full reports as JSON")
    check_cmd.add_argument(
        "--fail-on",
        choices=list(FAIL_ON),
        default="medium",
        help="exit with status 1 when an issue is at least this severe (default: medium)",
    )
    check_cmd.add_argument("--max-rows", type=int, default=5000, help=argparse.SUPPRESS)
    return parser


def main(argv: Sequence[str] | None = None, *, out: TextIO | None = None) -> int:
    args = build_parser().parse_args(argv)
    if out is None:
        # Explanations use "×" and en dashes; Windows consoles default to a legacy code page.
        for stream in (sys.stdout, sys.stderr):
            reconfigure = getattr(stream, "reconfigure", None)
            if reconfigure is not None and (stream.encoding or "").lower() != "utf-8":
                reconfigure(encoding="utf-8", errors="replace")
    stdout = out or sys.stdout
    if args.command == "check":
        return check(args, stdout, sys.stderr)
    return 2  # pragma: no cover - argparse requires a command


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
