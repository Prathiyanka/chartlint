"""Rule interface, engine, and pipeline, exercised with small fake rules."""

from collections.abc import Iterable
from typing import Any

import pytest

from chartlint.analysis import Rule, RuleEngine, RuleError, SpecEditor, issue_id, run_pipeline
from chartlint.spec import ChartSpec, Dataset, Issue, Notice, ValueSource

TITLE = "/title"


def _issue(rule_id: str, **overrides: Any) -> Issue:
    fields: dict[str, Any] = {
        "id": issue_id(rule_id, 0, "y"),
        "rule_id": rule_id,
        "strength": 0.5,
        "title": "t",
        "explanation": "e",
    }
    return Issue(**(fields | overrides))


def _needs_title(spec: ChartSpec) -> Iterable[Issue]:
    if spec.title is None or spec.title.startswith("UNTITLED"):
        yield _issue("needs-title", fixable=True)


def _fix_title(editor: SpecEditor, issue: Issue) -> str | None:
    editor.set(TITLE, "A title")
    return "Add a title"


NEEDS_TITLE = Rule(
    id="needs-title",
    title="Needs a title",
    rationale="Charts without titles are hard to interpret.",
    check=_needs_title,
    fix=_fix_title,
)


def _untitled(spec: ChartSpec) -> ChartSpec:
    return spec.model_copy(update={"title": "UNTITLED chart"})


# --- Rule -----------------------------------------------------------------------------


@pytest.mark.parametrize("bad", ["Truncated", "truncated_y", "-x", "x-", ""])
def test_rule_ids_must_be_kebab_case(bad: str) -> None:
    with pytest.raises(ValueError, match="kebab-case"):
        Rule(id=bad, title="t", rationale="r", check=lambda s: [])


def test_issue_id_convention() -> None:
    assert issue_id("truncated-y-axis", 2, "y") == "truncated-y-axis:2:y"


def test_fixable_reflects_fixer() -> None:
    assert NEEDS_TITLE.fixable
    assert not Rule(id="x", title="t", rationale="r", check=lambda s: []).fixable


# --- SpecEditor -----------------------------------------------------------------------


def test_editor_records_changes_and_marks_provenance(bar_spec: ChartSpec) -> None:
    editor = SpecEditor(bar_spec)
    editor.set(TITLE, "New")
    editor.set(TITLE, "New")  # no-op, not recorded
    assert editor.spec.title == "New"
    assert [c.after for c in editor.changes] == ["New"]
    assert editor.spec.provenance_of(TITLE).source is ValueSource.FIXED
    assert bar_spec.title == "Quarterly sales"  # input untouched


# --- engine ---------------------------------------------------------------------------


def test_engine_runs_rules_and_sorts_by_strength(bar_spec: ChartSpec) -> None:
    weak = Rule(id="weak", title="t", rationale="r", check=lambda s: [_issue("weak", strength=0.1)])
    strong = Rule(
        id="strong", title="t", rationale="r", check=lambda s: [_issue("strong", strength=0.9)]
    )
    issues = RuleEngine([weak, strong]).analyze(bar_spec)
    assert [i.rule_id for i in issues] == ["strong", "weak"]


def test_engine_rejects_duplicate_rules() -> None:
    with pytest.raises(ValueError, match="unique"):
        RuleEngine([NEEDS_TITLE, NEEDS_TITLE])


def _broken(check: Any, *, fixable_rule: bool = False) -> RuleEngine:
    fix = _fix_title if fixable_rule else None
    return RuleEngine([Rule(id="broken", title="t", rationale="r", check=check, fix=fix)])


@pytest.mark.parametrize(
    ("check", "message"),
    [
        (lambda s: 1 / 0, "check raised"),
        (lambda s: [_issue("someone-else")], "issue for rule 'someone-else'"),
        (lambda s: [_issue("broken", analyzer="ml")], "analyzer must be"),
        (lambda s: [_issue("broken", fixable=True)], "no fixer"),
        (lambda s: [_issue("broken"), _issue("broken")], "duplicate issue id"),
    ],
)
def test_engine_surfaces_rule_bugs(bar_spec: ChartSpec, check: Any, message: str) -> None:
    with pytest.raises(RuleError, match=message) as info:
        _broken(check).analyze(bar_spec)
    assert info.value.rule_id == "broken"


def test_fix_returns_new_spec_and_record(bar_spec: ChartSpec) -> None:
    spec = _untitled(bar_spec)
    engine = RuleEngine([NEEDS_TITLE])
    [issue] = engine.analyze(spec)
    result = engine.fix(spec, issue)
    assert result is not None
    fixed, applied = result
    assert fixed.title == "A title"
    assert applied.issue_id == issue.id
    assert applied.description == "Add a title"
    assert [c.path for c in applied.changes] == [TITLE]


def test_fixer_returning_none_or_changing_nothing_is_not_a_fix(bar_spec: ChartSpec) -> None:
    spec = _untitled(bar_spec)
    for fixer in (lambda e, i: None, lambda e, i: "claimed but did nothing"):
        engine = RuleEngine(
            [Rule(id="needs-title", title="t", rationale="r", check=_needs_title, fix=fixer)]
        )
        assert engine.fix(spec, engine.analyze(spec)[0]) is None


def test_invalid_fix_is_a_rule_error(bar_spec: ChartSpec) -> None:
    def bad_fix(editor: SpecEditor, issue: Issue) -> str:
        editor.set("/layers/0/mark/type", "arc")  # bar → arc without theta is invalid
        return "oops"

    engine = RuleEngine(
        [Rule(id="needs-title", title="t", rationale="r", check=_needs_title, fix=bad_fix)]
    )
    spec = _untitled(bar_spec)
    with pytest.raises(RuleError, match="invalid spec"):
        engine.fix(spec, engine.analyze(spec)[0])


def test_unfixable_issue_is_skipped(bar_spec: ChartSpec) -> None:
    engine = RuleEngine([NEEDS_TITLE])
    assert engine.fix(bar_spec, _issue("needs-title", fixable=False)) is None
    assert engine.fix(bar_spec, _issue("unknown-rule", fixable=True)) is None


# --- pipeline -------------------------------------------------------------------------


def test_pipeline_reports_issues_fix_and_score(bar_spec: ChartSpec) -> None:
    report = run_pipeline(_untitled(bar_spec), engine=RuleEngine([NEEDS_TITLE]))
    assert [i.id for i in report.issues] == ["needs-title:0:y"]
    assert report.corrected is not None
    assert report.corrected.title == "A title"
    assert [f.issue_id for f in report.fixes] == ["needs-title:0:y"]
    assert report.score.score == pytest.approx(0.5)


def test_pipeline_honest_chart_has_no_corrected_spec(bar_spec: ChartSpec) -> None:
    report = run_pipeline(bar_spec, engine=RuleEngine([NEEDS_TITLE]))
    assert report.issues == ()
    assert report.corrected is None
    assert report.score.score == 0.0


def test_pipeline_skips_issues_resolved_by_an_earlier_fix(bar_spec: ChartSpec) -> None:
    """Two issues with one root cause: fixing the first resolves both, so one fix."""

    def two_issues(spec: ChartSpec) -> Iterable[Issue]:
        if spec.title is not None and spec.title.startswith("UNTITLED"):
            yield _issue("needs-title", id="needs-title:0:y", strength=0.9, fixable=True)
            yield _issue("needs-title", id="needs-title:0:x", strength=0.3, fixable=True)

    rule = Rule(id="needs-title", title="t", rationale="r", check=two_issues, fix=_fix_title)
    report = run_pipeline(_untitled(bar_spec), engine=RuleEngine([rule]))
    assert len(report.issues) == 2
    assert [f.issue_id for f in report.fixes] == ["needs-title:0:y"]


def test_pipeline_merges_extra_analyzers(bar_spec: ChartSpec) -> None:
    class FakeClassifier:
        name = "ml-classifier"

        def analyze(self, spec: ChartSpec) -> list[Issue]:
            return [_issue("ml-suspicious", analyzer="ml-classifier", strength=0.2)]

    report = run_pipeline(bar_spec, engine=RuleEngine([]), extra_analyzers=[FakeClassifier()])
    assert [i.analyzer for i in report.issues] == ["ml-classifier"]
    assert report.fixes == ()


def test_pipeline_passes_notices_and_adds_sampling_notice(bar_spec: ChartSpec) -> None:
    big = Dataset.from_columns({"quarter": [f"Q{i}" for i in range(6000)], "sales": [1.0] * 6000})
    spec = bar_spec.model_copy(update={"data": big})
    adapter_notice = Notice(code="unmodeled-layer", message="A text layer was not analyzed.")
    report = run_pipeline(spec, engine=RuleEngine([]), notices=[adapter_notice])
    assert [n.code for n in report.notices] == ["unmodeled-layer", "data-sampled"]
