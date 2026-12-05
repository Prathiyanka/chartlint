"""What one ``chartlint check`` run found, file by file.

The text, JSON and GitHub outputs all read these, so they can't disagree about what was
checked, what couldn't be read, and what was skipped.
"""

from __future__ import annotations

from dataclasses import dataclass

from chartlint.adapters import AdapterResult
from chartlint.spec import AnalysisReport, Severity

SEVERITY_RANK = {Severity.INFO: 0, Severity.LOW: 1, Severity.MEDIUM: 2, Severity.HIGH: 3}
FAIL_ON = {"high": 3, "medium": 2, "low": 1, "never": 99}


@dataclass(frozen=True)
class Checked:
    """One chart and its report. A script can draw several, labeled "figure 2, chart 1"."""

    label: str
    result: AdapterResult
    report: AnalysisReport


@dataclass(frozen=True)
class FileResult:
    """One input file: its charts, or why it wasn't checked.

    ``explicit`` files were named on the command line, so a problem with one is an error.
    Files found by ``--include`` patterns weren't singled out, so a problem is only a note.
    """

    path: str
    charts: tuple[Checked, ...] = ()
    problem: str | None = None  # couldn't be read, and why
    line: int | None = None  # where the problem is, when the reader knows
    skipped: str | None = None  # deliberately not read, e.g. over the size limit
    explicit: bool = True

    @property
    def checked(self) -> bool:
        return self.problem is None and self.skipped is None


@dataclass(frozen=True)
class CheckRun:
    files: tuple[FileResult, ...]
    notes: tuple[str, ...] = ()  # run-level, e.g. "3 more chart files weren't checked"

    @property
    def charts(self) -> tuple[Checked, ...]:
        return tuple(chart for file in self.files for chart in file.charts)

    def worst(self) -> int:
        """The rank of the most severe issue found, or -1 when there are none."""
        ranks = [SEVERITY_RANK[i.severity] for c in self.charts for i in c.report.issues]
        return max(ranks, default=-1)
