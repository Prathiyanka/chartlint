"""GitHub output for ``chartlint check``: a pull request comment and workflow annotations.

Everything shown here can come from the pull request's author: file names, chart titles,
field names inside explanations, and the parser's quotes of their code. So every piece of
text is escaped for where it goes:

- **Comment Markdown.** File names go in code spans, where GitHub renders nothing. Other
  text is HTML-escaped and backslash-escaped, and the patterns GitHub would turn into
  something live get a word joiner (U+2060) that breaks them without changing how they
  read: ``@mentions`` (which notify people), ``#123`` references (which notify other
  threads), and bare URLs. Control and bidirectional-override characters are replaced,
  so text can't break the layout or display reversed.
- **Annotations.** Workflow commands are one line each; ``%``, CR and LF are encoded
  (plus ``:`` and ``,`` in properties), so text can't end a command early or start one.
"""

from __future__ import annotations

import html
import re
from collections.abc import Iterator
from pathlib import PurePosixPath

from chartlint.results import Checked, CheckRun, FileResult
from chartlint.spec import SEVERITY_THRESHOLDS, Severity

#: The comment starts with this, so the action can find and update only its own comment.
MARKER = "<!-- chartlint-report -->"

#: GitHub rejects comments over 65,536 characters; leave room for the footer.
MAX_COMMENT_CHARS = 60_000
MAX_TEXT_CHARS = 400

SEVERITY_WORD = {
    Severity.HIGH: "serious",
    Severity.MEDIUM: "moderate",
    Severity.LOW: "minor",
    Severity.INFO: "note",
}
ANNOTATION_LEVEL = {
    Severity.HIGH: "error",
    Severity.MEDIUM: "warning",
    Severity.LOW: "notice",
    Severity.INFO: "notice",
}
FAILS_ON = {
    "high": "serious issues",
    "medium": "moderate or serious issues",
    "low": "any issue rated minor or worse",
}

#: Same bound and wording as the web app (web/src/lib/verdict.ts): never "honest" or "true".
LIKELY_MISLEADING_AT = next(b for b, s in SEVERITY_THRESHOLDS if s is Severity.MEDIUM)

_JOINER = "\u2060"
# C0/C1 controls, line and paragraph separators, and bidi embeddings/overrides/isolates.
_UNSAFE = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029\u202a-\u202e\u2066-\u2069]+")
_MD_PUNCTUATION = re.compile(r"([\\`*_{}\[\]()#+\-.!|~])")


def verdict(score: float, issue_count: int) -> str:
    if issue_count == 0:
        return "No issues found"
    return "Likely misleading" if score >= LIKELY_MISLEADING_AT else "Some concerns"


def _clean(text: str, limit: int = MAX_TEXT_CHARS) -> str:
    text = " ".join(_UNSAFE.sub(" ", text).split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def escape_text(text: str, limit: int = MAX_TEXT_CHARS) -> str:
    """Untrusted text as inert Markdown: it reads the same and can't link, ping or format."""
    text = _clean(text, limit)
    text = text.replace("@", "@" + _JOINER).replace("#", "#" + _JOINER)
    text = re.sub(r"://", ":" + _JOINER + "//", text)
    text = re.sub(r"(?i)\bwww\.", lambda m: m.group(0)[:3] + _JOINER + ".", text)
    text = html.escape(text, quote=False)
    return _MD_PUNCTUATION.sub(r"\\\1", text)


def code_span(text: str, limit: int = MAX_TEXT_CHARS) -> str:
    """Untrusted text in a code span, with a fence longer than any backtick run inside."""
    text = _clean(text, limit)
    longest = max((len(run) for run in re.findall(r"`+", text)), default=0)
    fence = "`" * (longest + 1)
    pad = " " if text.startswith("`") or text.endswith("`") or not text else ""
    return f"{fence}{pad}{text}{pad}{fence}"


# ---------------------------------------------------------------------------------------
# Annotations
# ---------------------------------------------------------------------------------------


def _command_data(text: str) -> str:
    return text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def _command_property(text: str) -> str:
    return _command_data(text).replace(":", "%3A").replace(",", "%2C")


def annotation(
    level: str, message: str, *, file: str, line: int | None = None, title: str | None = None
) -> str:
    """One ``::level file=…,line=…,title=…::message`` workflow command."""
    props = [f"file={_command_property(file)}", f"line={line or 1}"]
    if title:
        props.append(f"title={_command_property(_clean(title))}")
    body = "\n".join(_clean(part, 2000) for part in message.split("\n"))
    return f"::{level} {','.join(props)}::{_command_data(body)}"


def workflow_commands(run: CheckRun) -> Iterator[str]:
    for file in run.files:
        if not file.checked:
            reason = file.problem or file.skipped or ""
            yield annotation(
                "notice", reason, file=file.path, line=file.line, title="ChartLint: not checked"
            )
            continue
        for chart in file.charts:
            fixes = {fix.issue_id: fix.description for fix in chart.report.fixes}
            for issue in chart.report.issues:
                message = issue.explanation
                if issue.id in fixes:
                    message += f"\nFix: {fixes[issue.id]}"
                yield annotation(
                    ANNOTATION_LEVEL[issue.severity],
                    message,
                    file=file.path,
                    title=f"ChartLint: {issue.title}",
                )


# ---------------------------------------------------------------------------------------
# Pull request comment
# ---------------------------------------------------------------------------------------


def _chart_section(chart: Checked, *, several: bool) -> list[str]:
    report = chart.report
    points = round(report.score.score * 100)
    title = chart.result.spec.title
    lines: list[str] = []
    label = f"{escape_text(chart.label)}: " if several else ""
    heading = f"**{verdict(report.score.score, len(report.issues))}**, misleadingness {points}/100"
    lines.append(label + heading + (f". {escape_text(title)}" if title else ""))
    lines.append("")
    fixes = {fix.issue_id: fix for fix in report.fixes}
    unfixed = {entry.issue_id: entry for entry in report.unfixed}
    # Severity only, not each note's share of the score: when one note is certain on its
    # own, it takes all 100 points, and "serious, 0 points" would read as a contradiction.
    for number, issue in enumerate(report.issues, start=1):
        severity = SEVERITY_WORD[issue.severity]
        lines.append(f"{number}. **{escape_text(issue.title)}** ({severity})  ")
        lines.append(f"   {escape_text(issue.explanation, 1200)}  ")
        if issue.id in fixes:
            lines.append(f"   *Fix: {escape_text(fixes[issue.id].description)}*")
        elif issue.id in unfixed:
            lines.append(f"   *Not fixed automatically: {escape_text(unfixed[issue.id].message)}*")
    if report.issues:
        lines.append("")
    return lines


def _file_section(file: FileResult) -> str:
    lines = [f"#### {code_span(file.path)}", ""]
    several = len(file.charts) > 1
    for chart in file.charts:
        lines += _chart_section(chart, several=several)
    return "\n".join(lines).rstrip() + "\n"


def _why_unread(file: FileResult) -> str:
    """The reason, without the "name.py: " prefix the CLI's own messages carry."""
    reason = file.problem or file.skipped or ""
    name = PurePosixPath(file.path.replace("\\", "/")).name
    reason = reason.removeprefix(f"{name}: ")
    return reason[:1].upper() + reason[1:]


def _summary(run: CheckRun) -> str:
    checked = [f for f in run.files if f.checked]
    charts = run.charts
    if not charts:
        return "No charts could be checked."
    verdicts = [verdict(c.report.score.score, len(c.report.issues)) for c in charts]
    count = f"{len(charts)} chart" + ("s" if len(charts) != 1 else "")
    where = f" in {len(checked)} files" if len(checked) > 1 else ""
    likely = verdicts.count("Likely misleading")
    concerns = verdicts.count("Some concerns")
    if not likely and not concerns:
        return f"Checked {count}{where}. No issues found."
    parts = []
    if likely:
        parts.append(f"{likely} likely misleading")
    if concerns:
        parts.append(f"{concerns} with some concerns")
    return f"Checked {count}{where}: {' and '.join(parts)}."


def render_markdown(run: CheckRun, *, fail_on: str) -> str:
    """The pull request comment (also used as the job summary). Starts with ``MARKER``."""
    head = [MARKER, "### ChartLint", "", _summary(run), ""]
    sections = [_file_section(f) for f in run.files if f.checked]
    footer: list[str] = []
    unread = [f for f in run.files if not f.checked]
    if unread or run.notes:
        footer += [
            "<details><summary>Not checked</summary>",
            "",
            *[f"- {code_span(f.path)}: {escape_text(_why_unread(f))}" for f in unread],
            *[f"- {escape_text(note)}" for note in run.notes],
            "",
            "</details>",
            "",
        ]
    rule = (
        f"This check fails on {FAILS_ON[fail_on]}."
        if fail_on in FAILS_ON
        else "This check reports issues but never fails."
    )
    footer.append(
        f"<sub>ChartLint reads charts without running any code from this pull request. {rule}</sub>"
    )

    body = "\n".join(head)
    tail = "\n" + "\n".join(footer) + "\n"
    shown = 0
    for section in sections:
        if len(body) + len(section) + len(tail) + 200 > MAX_COMMENT_CHARS:
            break
        body += "\n" + section
        shown += 1
    if shown < len(sections):
        hidden = len(sections) - shown
        files = "file isn't" if hidden == 1 else "files aren't"
        body += (
            f"\n*{hidden} more {files} shown, to keep this comment under GitHub's size "
            "limit. The annotations list every issue.*\n"
        )
    return body + tail
