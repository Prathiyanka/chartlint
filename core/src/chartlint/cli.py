"""``chartlint check``: lint charts from the command line.

    chartlint check my_script.py           # run the script locally, inspect its figures
    chartlint check my_script.py --static  # read it without running it (like the web app)
    chartlint check chart.vl.json          # a Vega-Lite spec
    chartlint check a.py b.vl.json         # several files at once
    chartlint check --static --include '**/*.vl.json' --include 'charts/**/*.py'
    chartlint check --static --paths-from changed.txt   # e.g. a pull request's files

Running a script executes it, on your machine, exactly like ``python my_script.py`` would,
but with matplotlib's non-interactive "Agg" backend and ``plt.show()`` turned into a no-op,
so no windows open. Every figure the script leaves open is inspected. The public web API
never does this; it only parses code (see :mod:`chartlint.adapters.matplotlib_static`).

Exit status: 0 when no issue reaches ``--fail-on`` (default: medium), 1 when one does, and
2 when an input can't be read (missing file, unsupported chart, or the script raised).
"""

from __future__ import annotations

import argparse
import json
import re
import runpy
import sys
import textwrap
from collections.abc import Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Any, TextIO

from chartlint.adapters import AdapterError, AdapterResult, parse_matplotlib, parse_vega_lite
from chartlint.analysis import run_pipeline
from chartlint.discover import DEFAULT_INCLUDE, imports_matplotlib, read_path_list, select
from chartlint.github import render_markdown, workflow_commands
from chartlint.results import FAIL_ON, Checked, CheckRun, FileResult

if TYPE_CHECKING:
    from collections.abc import Iterator


class CliError(Exception):
    """A problem reading the input; printed without a traceback, exit status 2."""

    def __init__(self, message: str, *, line: int | None = None) -> None:
        super().__init__(message)
        self.line = line


class SkippedFileError(Exception):
    """A file deliberately left unread, e.g. over the size limit. The message says why."""


#: How much of a found .py file is read to decide whether it's a chart script.
SNIFF_BYTES = 64 * 1024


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


#: Vega-Lite specs are a few levels deep; this leaves plenty of room for real ones.
MAX_JSON_DEPTH = 64


def _depth(value: object) -> int:
    """Nesting depth of parsed JSON, computed without recursion."""
    deepest, stack = 0, [(value, 1)]
    while stack:
        item, depth = stack.pop()
        if isinstance(item, dict | list):
            deepest = max(deepest, depth)
            children = item.values() if isinstance(item, dict) else item
            stack.extend((child, depth + 1) for child in children)
    return deepest


def _text(path: Path, max_bytes: int) -> str:
    """The file's text, refusing files over ``max_bytes`` before reading them."""
    if path.stat().st_size > max_bytes:
        raise SkippedFileError(f"larger than the {max_bytes:,}-byte limit")
    try:
        return path.read_bytes().decode("utf-8")
    except UnicodeDecodeError as exc:
        raise CliError(f"{path.name} isn't UTF-8 text") from exc


def _read(
    path: Path, *, static: bool, max_rows: int, max_bytes: int
) -> list[tuple[str, AdapterResult]]:
    if not path.is_file():
        raise CliError(f"No such file: {path}")
    if path.suffix.lower() == ".json":
        try:
            vl = json.loads(_text(path, max_bytes))
        except json.JSONDecodeError as exc:
            raise CliError(f"{path.name} isn't valid JSON: {exc}", line=exc.lineno) from exc
        except RecursionError as exc:
            raise CliError(f"{path.name} is nested too deeply to read") from exc
        # Whether json.loads gives up on deep nesting depends on the platform's stack, so
        # check depth explicitly: later steps recurse too, and must never crash the run.
        if _depth(vl) > MAX_JSON_DEPTH:
            raise CliError(f"{path.name} is nested too deeply to read")
        try:
            return [("chart", parse_vega_lite(vl, max_rows=max_rows))]
        except AdapterError as exc:
            raise CliError(f"{path.name}: {exc.message}") from exc
    if path.suffix.lower() != ".py":
        raise CliError(f"Expected a .py script or a Vega-Lite .json file, not {path.name}")
    if static:
        try:
            return [("chart", parse_matplotlib(_text(path, max_bytes), max_rows=max_rows))]
        except AdapterError as exc:
            message = _static_message(exc, path.name)
            raise CliError(f"{path.name}: {message}", line=_line_of(exc)) from exc
    return _run_script(path, max_rows)


def _static_message(exc: AdapterError, name: str) -> str:
    """The parser words "unsupported" for the web app; say it the CLI's way here."""
    match = re.match(r"(.*?) isn't supported in the web version\b", exc.message, re.DOTALL)
    if exc.code != "unsupported" or not match:
        return exc.message
    return (
        f"{match.group(1)} can't be read without running the script. "
        f"To check it, run `chartlint check {name}` on your machine."
    )


def _line_of(exc: AdapterError) -> int | None:
    """The static parser locates errors as ``path="line 12"``."""
    match = re.fullmatch(r"line (\d+)", exc.path)
    return int(match.group(1)) if match else None


def _print_text(file: FileResult, out: TextIO) -> None:
    wrap = textwrap.TextWrapper(width=88, initial_indent="    ", subsequent_indent="    ")
    for item in file.charts:
        report = item.report
        points = round(report.score.score * 100)
        title = item.result.spec.title
        heading = f"{file.path}, {item.label}" + (f": {title}" if title else "")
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


def _check_file(path: str, args: argparse.Namespace, *, explicit: bool) -> FileResult | None:
    """Check one file. Returns None for a found .py file that isn't a chart script."""
    file = Path(path)
    if not explicit:
        # Found files come from a pull request's author: a symlink could point anywhere.
        if file.is_symlink():
            return FileResult(path, skipped="it's a symbolic link", explicit=False)
        if file.suffix.lower() == ".py" and file.is_file():
            with file.open("rb") as handle:
                if not imports_matplotlib(handle.read(SNIFF_BYTES)):
                    return None
    try:
        inputs = _read(file, static=args.static, max_rows=args.max_rows, max_bytes=args.max_bytes)
        charts = tuple(
            Checked(label, result, run_pipeline(result.spec, notices=result.notices))
            for label, result in inputs
        )
    except SkippedFileError as exc:
        return FileResult(path, skipped=str(exc), explicit=explicit)
    except CliError as exc:
        return FileResult(path, problem=str(exc), line=exc.line, explicit=explicit)
    except (RecursionError, MemoryError) as exc:
        # One pathological file must not take down a run over many.
        problem = f"{file.name} is too large or deeply nested to check ({type(exc).__name__})"
        return FileResult(path, problem=problem, explicit=explicit)
    return FileResult(path, charts=charts, explicit=explicit)


def _gather(args: argparse.Namespace) -> CheckRun:
    targets = [(path, True) for path in args.paths]
    notes: list[str] = []
    if args.include or args.paths_from:
        listed = None
        if args.paths_from:
            try:
                listed = read_path_list(Path(args.paths_from).read_text(encoding="utf-8"))
            except OSError as exc:
                raise CliError(f"Can't read the path list {args.paths_from}: {exc}") from exc
        found = select(
            Path.cwd(), args.include or DEFAULT_INCLUDE, listed, max_files=args.max_files
        )
        targets += [(path, False) for path in found.paths]
        if found.over_limit:
            notes.append(
                f"{found.over_limit} more matching "
                + ("file wasn't" if found.over_limit == 1 else "files weren't")
                + f" checked (the limit is {args.max_files} files per run)."
            )
    files = (_check_file(path, args, explicit=explicit) for path, explicit in targets)
    return CheckRun(tuple(f for f in files if f is not None), tuple(notes))


def check(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    if not args.paths and not (args.include or args.paths_from):
        err.write("chartlint: name a file to check, or pick files with --include\n")
        return 2
    try:
        run = _gather(args)
    except CliError as exc:
        err.write(f"chartlint: {exc}\n")
        return 2
    if args.markdown:
        if run.files or run.notes:
            Path(args.markdown).write_text(
                render_markdown(run, fail_on=args.fail_on), encoding="utf-8", newline="\n"
            )
        else:
            Path(args.markdown).unlink(missing_ok=True)  # nothing matched: no comment
    fmt = "json" if args.json else args.format
    if fmt == "github":
        # Only escaped workflow commands reach the log: the runner reads commands from any
        # output line, and names and messages here can come from a pull request.
        for line in workflow_commands(run):
            out.write(line + "\n")
    else:
        for file in run.files:
            if file.problem is not None and file.explicit:
                err.write(f"chartlint: {file.problem}\n")
            elif file.skipped is not None and file.explicit:
                err.write(f"chartlint: {file.path}: skipped, {file.skipped}\n")
    if fmt == "json":
        payload = [
            {"file": file.path, "chart": c.label, "report": c.report.model_dump(mode="json")}
            for file in run.files
            for c in file.charts
        ]
        out.write(json.dumps(payload, indent=2) + "\n")
    elif fmt == "text":
        for file in run.files:
            _print_text(file, out)
            if not file.explicit and not file.checked:
                out.write(f"\n{file.path}: not checked, {file.problem or file.skipped}\n")
        for note in run.notes:
            out.write(f"\nnote: {note}\n")
    if any(file.explicit and not file.checked for file in run.files):
        return 2
    return 1 if run.worst() >= FAIL_ON[args.fail_on] else 0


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
    check_cmd.add_argument(
        "paths", nargs="*", metavar="PATH", help="a .py script or a Vega-Lite .json file"
    )
    found = check_cmd.add_argument_group(
        "finding files",
        "Pick files by pattern instead of (or as well as) naming them. A found file that "
        "can't be read is reported but doesn't change the exit status, and a found .py "
        "file that doesn't import matplotlib is skipped.",
    )
    found.add_argument(
        "--include",
        action="append",
        metavar="GLOB",
        help="check files matching this pattern, like '**/*.vl.json' (repeatable; "
        f"default with --paths-from: {', '.join(DEFAULT_INCLUDE)})",
    )
    found.add_argument(
        "--paths-from",
        metavar="FILE",
        help="match the patterns against the paths listed in FILE (one per line, or a JSON "
        "string per line) instead of the files under the current folder",
    )
    found.add_argument(
        "--max-files",
        type=int,
        default=100,
        help="check at most this many found files (default: 100)",
    )
    check_cmd.add_argument(
        "--max-bytes",
        type=int,
        default=1_000_000,
        help="skip .json files, and .py files read with --static, over this size "
        "(default: 1,000,000)",
    )
    check_cmd.add_argument(
        "--static",
        action="store_true",
        help="read a .py file without running it (only the documented subset of matplotlib)",
    )
    check_cmd.add_argument(
        "--format",
        choices=["text", "json", "github"],
        default="text",
        help="text (default), json (the full reports), or github (workflow annotations)",
    )
    check_cmd.add_argument("--json", action="store_true", help="same as --format json")
    check_cmd.add_argument(
        "--markdown",
        metavar="FILE",
        help="also write a Markdown report (the GitHub Action's pull request comment) to FILE",
    )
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
