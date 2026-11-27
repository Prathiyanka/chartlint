"""The shared pipeline: analyze, fix, and report.

Fixing works one issue at a time. Each round re-analyzes the current spec and fixes the
strongest remaining issue from the *original* analysis. Re-analyzing means each fixer
sees fresh evidence for the spec it's editing, and an issue that an earlier fix already
resolved simply disappears instead of being "fixed" twice. The loop ends after at most
one attempt per original fixable issue.
"""

from __future__ import annotations

from collections.abc import Sequence

from chartlint.analysis.engine import Analyzer, RuleEngine
from chartlint.spec import AnalysisReport, AppliedFix, ChartSpec, Issue, Notice


def apply_fixes(
    spec: ChartSpec, issues: Sequence[Issue], engine: RuleEngine
) -> tuple[ChartSpec, tuple[AppliedFix, ...]]:
    current = spec
    fixes: list[AppliedFix] = []
    pending = {issue.id for issue in issues if issue.fixable}
    while pending:
        live = [issue for issue in engine.analyze(current) if issue.id in pending]
        if not live:
            break  # remaining issues were resolved by earlier fixes
        target = max(live, key=lambda i: (i.strength, i.id))
        pending.discard(target.id)
        result = engine.fix(current, target)
        if result is not None:
            current, applied = result
            fixes.append(applied)
    return current, tuple(fixes)


def run_pipeline(
    spec: ChartSpec,
    *,
    engine: RuleEngine | None = None,
    extra_analyzers: Sequence[Analyzer] = (),
    notices: Sequence[Notice] = (),
) -> AnalysisReport:
    """Analyze ``spec`` with the rule engine (plus any extra analyzers) and fix what it can.

    ``notices`` come from the adapter. A data-sampled notice is added automatically.
    """
    engine = engine or RuleEngine()
    issues = engine.analyze(spec)
    for analyzer in extra_analyzers:
        issues.extend(analyzer.analyze(spec))

    corrected, fixes = apply_fixes(spec, issues, engine)

    all_notices = list(notices)
    sampling = spec.data.sampling_notice()
    if sampling is not None:
        all_notices.append(sampling)

    return AnalysisReport(
        issues=tuple(issues),
        corrected=corrected if fixes else None,
        fixes=fixes,
        notices=tuple(all_notices),
    )
