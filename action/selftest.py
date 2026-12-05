"""Checks the report the action wrote in .github/workflows/action-selftest.yml.

Usage: python3 action/selftest.py REPORT STATUS
Standard library only: it runs on the runner's system Python, outside the action.
"""

import re
import sys
from pathlib import Path

MARKER = "<!-- chartlint-report -->"


def live_text(markdown: str) -> str:
    """Text outside code spans, where GitHub would render links, mentions and HTML."""
    return "".join(re.split(r"(`+).*?\1", markdown, flags=re.DOTALL)[::2])


def main(report_path: str, status: str) -> None:
    report = Path(report_path).read_text(encoding="utf-8")
    failures: list[str] = []

    def expect(condition: bool, message: str) -> None:
        if not condition:
            failures.append(message)

    expect(report.startswith(MARKER + "\n"), "the report starts with the hidden marker")
    expect(status == "0", f"fail-on: never exits 0 (got {status})")
    expect(not any(Path().rglob("pwned")), "no file name ran as a command")

    # Every chart was read, including the hostile names (each a copy of truncated.vl.json).
    expect(report.count("**Likely misleading**") >= 8, "the misleading copies were all checked")
    expect("**No issues found**" in report, "the honest chart was checked")
    expect("Sign\\-ups keep climbing" in report, "the static matplotlib chart was checked")
    for fragment in ["$(touch pwned)", "`touch pwned`", '"; touch pwned; "', "new line.vl.json"]:
        expect(fragment in report, f"the file name with {fragment!r} is shown")

    # Not checked: reported, not failed. helpers.py isn't a chart, so it isn't mentioned.
    expect("Larger than the 1,000,000\\-byte limit" in report, "the huge file was skipped")
    expect("needs_running.py`: Line 4: the comprehension" in report, "unsupported code noted")
    expect("chartlint check needs\\_running\\.py" in report, "the note names the CLI command")
    expect("`selftest/nested.py`" in report, "the deeply nested file was noted")
    expect("helpers.py" not in report, "non-chart .py files are skipped quietly")

    # Nothing from the pull request can render as a mention, reference, link or HTML.
    live = live_text(report.removeprefix(MARKER))
    for pattern, what in [
        (r"@\w", "@mention"),
        (r"#\d", "issue reference"),
        (r"://|(?i:www\.)", "bare link"),
        (r"<(?!/?(details|summary|sub)>)", "HTML tag"),
        (r"\]\(", "Markdown link"),
        ("\u202e", "bidi override"),
    ]:
        expect(not re.search(pattern, live), f"no {what} outside code spans")

    if failures:
        print("Self-test failed:", *failures, sep="\n- ")
        sys.exit(1)
    print("Self-test passed.")


if __name__ == "__main__":
    main(*sys.argv[1:3])
