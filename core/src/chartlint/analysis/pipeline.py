"""The shared pipeline: analyze, fix, and report.

Fixing works one issue per round, and every round re-analyzes the current spec:

1. **Order.** The target is the strongest remaining issue from the *original* analysis,
   with ties broken by rule id, then issue id. So the same input always gives the same
   fixes in the same order.
2. **Resolved issues drop out.** An issue that an earlier fix already resolved simply
   isn't found any more, so it isn't "fixed" twice.
3. **Each fix is checked.** After a fix, the spec is re-analyzed. If the target is still
   there, the fix was *ineffective*. If an issue that an earlier round fixed has come
   back, two fixes are undoing each other: a *conflict*. Either way the fix is reverted.
   A conflict also stops the loop, because continuing would only cycle.
4. **Bounded.** At most ``max_rounds`` fix attempts run. Issues still live after that are
   reported as unfixed instead of being silently dropped.

A fixer can also decline (``NotFixable``). Every fixable issue without a fix gets an
``UnfixedIssue`` entry with its reason, unless an earlier fix resolved it.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from chartlint.analysis.engine import Analyzer, RuleEngine, issue_order
from chartlint.analysis.rule import NotFixable
from chartlint.spec import (
    AnalysisReport,
    AppliedFix,
    ChartSpec,
    Issue,
    Notice,
    UnfixedIssue,
    UnfixedReason,
)

DEFAULT_MAX_ROUNDS = 20


@dataclass(frozen=True, slots=True)
class FixRun:
    corrected: ChartSpec
    fixes: tuple[AppliedFix, ...]
    unfixed: tuple[UnfixedIssue, ...]


def _unfixed(issue: Issue, reason: UnfixedReason, message: str) -> UnfixedIssue:
    return UnfixedIssue(issue_id=issue.id, rule_id=issue.rule_id, reason=reason, message=message)


def apply_fixes(
    spec: ChartSpec,
    issues: Sequence[Issue],
    engine: RuleEngine,
    *,
    max_rounds: int = DEFAULT_MAX_ROUNDS,
) -> FixRun:
    if max_rounds < 0:
        raise ValueError("max_rounds must be >= 0")
    current = spec
    fixes: list[AppliedFix] = []
    unfixed: list[UnfixedIssue] = []
    pending = {issue.id for issue in issues if issue.fixable}
    fixed: set[str] = set()
    live_now = engine.analyze(current)
    rounds = 0

    while pending:
        live = sorted((i for i in live_now if i.id in pending), key=issue_order)
        if not live:
            break  # the rest were resolved by earlier fixes
        if rounds >= max_rounds:
            message = f"Stopped after {max_rounds} fix rounds."
            unfixed.extend(_unfixed(i, UnfixedReason.ROUND_LIMIT, message) for i in live)
            break
        rounds += 1
        target = live[0]
        pending.discard(target.id)

        outcome = engine.fix(current, target)
        if isinstance(outcome, NotFixable):
            unfixed.append(_unfixed(target, UnfixedReason.DECLINED, outcome.reason))
            continue

        candidate, applied = outcome
        after = engine.analyze(candidate)
        after_ids = {i.id for i in after}
        returned = sorted(fixed & after_ids)
        if returned:
            message = (
                f"This fix brought back {', '.join(returned)}, which an earlier fix "
                "resolved, so it was undone and fixing stopped."
            )
            unfixed.append(_unfixed(target, UnfixedReason.CONFLICT, message))
            stop_message = "Fixing stopped early because two fixes conflicted."
            unfixed.extend(
                _unfixed(i, UnfixedReason.STOPPED, stop_message)
                for i in live[1:]
                if i.id in pending
            )
            break
        if target.id in after_ids:
            message = "The fix didn't resolve the issue, so it was undone."
            unfixed.append(_unfixed(target, UnfixedReason.INEFFECTIVE, message))
            continue

        current, live_now = candidate, after
        fixed.add(target.id)
        fixes.append(applied)

    return FixRun(corrected=current, fixes=tuple(fixes), unfixed=tuple(unfixed))


def run_pipeline(
    spec: ChartSpec,
    *,
    engine: RuleEngine | None = None,
    extra_analyzers: Sequence[Analyzer] = (),
    notices: Sequence[Notice] = (),
    max_rounds: int = DEFAULT_MAX_ROUNDS,
) -> AnalysisReport:
    """Analyze ``spec`` with the rule engine (plus any extra analyzers) and fix what it can.

    ``notices`` come from the adapter. A data-sampled notice is added automatically.
    """
    engine = engine or RuleEngine()
    issues = engine.analyze(spec)
    for analyzer in extra_analyzers:
        issues.extend(analyzer.analyze(spec))
    issues.sort(key=issue_order)

    run = apply_fixes(spec, issues, engine, max_rounds=max_rounds)

    all_notices = list(notices)
    sampling = spec.data.sampling_notice()
    if sampling is not None:
        all_notices.append(sampling)

    return AnalysisReport(
        issues=tuple(issues),
        corrected=run.corrected if run.fixes else None,
        fixes=run.fixes,
        unfixed=run.unfixed,
        notices=tuple(all_notices),
    )
