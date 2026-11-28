"""Helpers for testing rules: fix one issue, or run the fix-then-reanalyze round trip.

They're part of the library so that rule authors outside this repo get the same checks.
"""

from __future__ import annotations

from chartlint.analysis import NotFixable, RuleEngine, run_pipeline
from chartlint.spec import AppliedFix, ChartSpec, Issue


def fix_one(engine: RuleEngine, spec: ChartSpec, issue: Issue) -> tuple[ChartSpec, AppliedFix]:
    """Apply the fix for ``issue``. Fails the test if the fixer declines."""
    outcome = engine.fix(spec, issue)
    if isinstance(outcome, NotFixable):
        raise AssertionError(f"fixer declined {issue.id}: {outcome.reason}")
    return outcome


def only_issue(engine: RuleEngine, spec: ChartSpec) -> Issue:
    """The single issue ``engine`` finds in ``spec``. Fails the test otherwise."""
    issues = engine.analyze(spec)
    if len(issues) != 1:
        raise AssertionError(f"expected exactly one issue, found {[i.id for i in issues]}")
    return issues[0]


def assert_round_trip(engine: RuleEngine, spec: ChartSpec) -> ChartSpec:
    """Run the pipeline, then assert every issue it found was fixed and re-analysis is clean.

    Returns the corrected spec.
    """
    report = run_pipeline(spec, engine=engine)
    if not report.issues:
        raise AssertionError("the chart has no issues to fix")
    if report.unfixed:
        raise AssertionError(f"unfixed: {[(u.issue_id, u.reason.value) for u in report.unfixed]}")
    if report.corrected is None:
        raise AssertionError("the pipeline made no fixes")
    remaining = engine.analyze(report.corrected)
    if remaining:
        raise AssertionError(f"issues remain after fixing: {[i.id for i in remaining]}")
    return report.corrected
