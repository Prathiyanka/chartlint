"""Rule interface, engine, and pipeline, exercised with small fake rules."""

from collections.abc import Callable, Iterable
from typing import Any

import pytest
from pydantic import ValidationError

from chartlint.analysis import (
    NoSettings,
    NotFixable,
    Rule,
    RuleEngine,
    RuleError,
    RuleSettings,
    SpecEditor,
    issue_id,
    run_pipeline,
)
from chartlint.spec import ChartSpec, Dataset, Issue, Notice, UnfixedReason, ValueSource
from chartlint.testing import fix_one

TITLE = "/title"
DESCRIPTION = "/description"


def _issue(rule_id: str, **overrides: Any) -> Issue:
    fields: dict[str, Any] = {
        "id": issue_id(rule_id, 0, "y"),
        "rule_id": rule_id,
        "strength": 0.5,
        "title": "t",
        "explanation": "e",
    }
    return Issue(**(fields | overrides))


def _rule(
    rule_id: str,
    check: Callable[[ChartSpec, NoSettings], Iterable[Issue]],
    fix: Callable[[SpecEditor, Issue, NoSettings], str | NotFixable] | None = None,
) -> Rule[NoSettings]:
    return Rule(id=rule_id, title="t", rationale="r", check=check, fix=fix)


def _needs_title(spec: ChartSpec, settings: NoSettings) -> Iterable[Issue]:
    if spec.title is None or spec.title.startswith("UNTITLED"):
        yield _issue("needs-title", fixable=True)


def _fix_title(editor: SpecEditor, issue: Issue, settings: NoSettings) -> str | NotFixable:
    editor.set(TITLE, "A title")
    return "Add a title"


NEEDS_TITLE = _rule("needs-title", _needs_title, _fix_title)


def _untitled(spec: ChartSpec) -> ChartSpec:
    return spec.model_copy(update={"title": "UNTITLED chart"})


# --- Rule -----------------------------------------------------------------------------


@pytest.mark.parametrize("bad", ["Truncated", "truncated_y", "-x", "x-", ""])
def test_rule_ids_must_be_kebab_case(bad: str) -> None:
    with pytest.raises(ValueError, match="kebab-case"):
        _rule(bad, lambda s, c: [])


def test_issue_id_convention() -> None:
    assert issue_id("truncated-y-axis", 2, "y") == "truncated-y-axis:2:y"


def test_fixable_reflects_fixer() -> None:
    assert NEEDS_TITLE.fixable
    assert not _rule("x", lambda s, c: []).fixable


def test_rule_without_thresholds_gets_no_settings() -> None:
    assert NEEDS_TITLE.defaults == NoSettings()
    assert NEEDS_TITLE.settings_type is NoSettings


def test_not_fixable_needs_a_reason() -> None:
    with pytest.raises(ValueError, match="reason"):
        NotFixable("  ")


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


def test_engine_orders_by_strength_then_rule_id(bar_spec: ChartSpec) -> None:
    def make(rule_id: str, strength: float) -> Rule[NoSettings]:
        return _rule(rule_id, lambda s, c: [_issue(rule_id, strength=strength)])

    rules = [make("weak", 0.1), make("zeta", 0.9), make("alpha", 0.9)]
    issues = RuleEngine(rules).analyze(bar_spec)
    assert [i.rule_id for i in issues] == ["alpha", "zeta", "weak"]
    # The order doesn't depend on the order the rules were registered in.
    assert RuleEngine(list(reversed(rules))).analyze(bar_spec) == issues


def test_engine_rejects_duplicate_rules() -> None:
    with pytest.raises(ValueError, match="unique"):
        RuleEngine([NEEDS_TITLE, NEEDS_TITLE])


def _broken(check: Any, *, fixable_rule: bool = False) -> RuleEngine:
    return RuleEngine([_rule("broken", check, _fix_title if fixable_rule else None)])


@pytest.mark.parametrize(
    ("check", "message"),
    [
        (lambda s, c: 1 / 0, "check raised"),
        (lambda s, c: [_issue("someone-else")], "issue for rule 'someone-else'"),
        (lambda s, c: [_issue("broken", analyzer="ml")], "analyzer must be"),
        (lambda s, c: [_issue("broken", fixable=True)], "no fixer"),
        (lambda s, c: [_issue("broken"), _issue("broken")], "duplicate issue id"),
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
    fixed, applied = fix_one(engine, spec, issue)
    assert fixed.title == "A title"
    assert applied.issue_id == issue.id
    assert applied.description == "Add a title"
    assert [c.path for c in applied.changes] == [TITLE]


def test_fixer_can_decline_with_a_reason(bar_spec: ChartSpec) -> None:
    spec = _untitled(bar_spec)
    engine = RuleEngine([_rule("needs-title", _needs_title, lambda e, i, c: NotFixable("nope"))])
    assert engine.fix(spec, engine.analyze(spec)[0]) == NotFixable("nope")


def test_fixer_changing_nothing_is_declined(bar_spec: ChartSpec) -> None:
    spec = _untitled(bar_spec)
    engine = RuleEngine([_rule("needs-title", _needs_title, lambda e, i, c: "did nothing")])
    outcome = engine.fix(spec, engine.analyze(spec)[0])
    assert isinstance(outcome, NotFixable)
    assert "nothing to change" in outcome.reason


def test_fixer_returning_garbage_is_a_rule_error(bar_spec: ChartSpec) -> None:
    spec = _untitled(bar_spec)
    fixer: Any = lambda e, i, c: None  # noqa: E731 - the old, removed protocol
    engine = RuleEngine([_rule("needs-title", _needs_title, fixer)])
    with pytest.raises(RuleError, match="description or NotFixable"):
        engine.fix(spec, engine.analyze(spec)[0])


def test_invalid_fix_is_a_rule_error(bar_spec: ChartSpec) -> None:
    def bad_fix(editor: SpecEditor, issue: Issue, settings: NoSettings) -> str:
        editor.set("/layers/0/mark/type", "arc")  # bar → arc without theta is invalid
        return "oops"

    engine = RuleEngine([_rule("needs-title", _needs_title, bad_fix)])
    spec = _untitled(bar_spec)
    with pytest.raises(RuleError, match="invalid spec"):
        engine.fix(spec, engine.analyze(spec)[0])


def test_unfixable_issue_is_declined(bar_spec: ChartSpec) -> None:
    engine = RuleEngine([NEEDS_TITLE])
    assert isinstance(engine.fix(bar_spec, _issue("needs-title", fixable=False)), NotFixable)
    assert isinstance(engine.fix(bar_spec, _issue("unknown-rule", fixable=True)), NotFixable)


# --- settings -------------------------------------------------------------------------


class LimitSettings(RuleSettings):
    max_words: int = 3
    strict: bool = False


def _long_title(spec: ChartSpec, settings: LimitSettings) -> Iterable[Issue]:
    words = len((spec.title or "").split())
    if words > settings.max_words:
        yield _issue("long-title", strength=0.4, evidence={"limit": settings.max_words})


LONG_TITLE = Rule(
    id="long-title", title="t", rationale="r", check=_long_title, defaults=LimitSettings()
)


def test_rules_get_their_default_settings(bar_spec: ChartSpec) -> None:
    spec = bar_spec.model_copy(update={"title": "one two three four"})
    [issue] = RuleEngine([LONG_TITLE]).analyze(spec)
    assert issue.evidence["limit"] == 3


def test_settings_can_be_overridden_partially(bar_spec: ChartSpec) -> None:
    spec = bar_spec.model_copy(update={"title": "one two three four"})
    engine = RuleEngine([LONG_TITLE], settings={"long-title": {"max_words": 10}})
    assert engine.analyze(spec) == []
    assert engine.settings_for("long-title") == LimitSettings(max_words=10)


def test_settings_can_be_a_full_instance() -> None:
    engine = RuleEngine([LONG_TITLE], settings={"long-title": LimitSettings(strict=True)})
    assert engine.settings_for("long-title") == LimitSettings(strict=True)


def test_with_settings_layers_overrides_without_touching_the_original() -> None:
    base = RuleEngine([LONG_TITLE], settings={"long-title": {"strict": True}})
    tweaked = base.with_settings({"long-title": {"max_words": 7}})
    assert tweaked.settings_for("long-title") == LimitSettings(max_words=7, strict=True)
    assert base.settings_for("long-title") == LimitSettings(strict=True)


def test_bad_settings_are_rejected() -> None:
    with pytest.raises(ValueError, match="unknown rules"):
        RuleEngine([LONG_TITLE], settings={"no-such-rule": {}})
    with pytest.raises(ValidationError):
        RuleEngine([LONG_TITLE], settings={"long-title": {"max_wordz": 1}})
    with pytest.raises(ValidationError):
        RuleEngine([LONG_TITLE], settings={"long-title": {"max_words": "many"}})
    with pytest.raises(TypeError, match="takes LimitSettings"):
        RuleEngine([LONG_TITLE], settings={"long-title": NoSettings()})


def test_settings_are_frozen() -> None:
    with pytest.raises(ValidationError):
        LONG_TITLE.defaults.max_words = 5  # type: ignore[misc]


# --- pipeline -------------------------------------------------------------------------


def test_pipeline_reports_issues_fix_and_score(bar_spec: ChartSpec) -> None:
    report = run_pipeline(_untitled(bar_spec), engine=RuleEngine([NEEDS_TITLE]))
    assert [i.id for i in report.issues] == ["needs-title:0:y"]
    assert report.corrected is not None
    assert report.corrected.title == "A title"
    assert [f.issue_id for f in report.fixes] == ["needs-title:0:y"]
    assert report.unfixed == ()
    assert report.score.score == pytest.approx(0.5)


def test_pipeline_honest_chart_has_no_corrected_spec(bar_spec: ChartSpec) -> None:
    report = run_pipeline(bar_spec, engine=RuleEngine([NEEDS_TITLE]))
    assert report.issues == ()
    assert report.corrected is None
    assert report.score.score == 0.0


def test_pipeline_skips_issues_resolved_by_an_earlier_fix(bar_spec: ChartSpec) -> None:
    """Two issues with one root cause: fixing the first resolves both, so one fix."""

    def two_issues(spec: ChartSpec, settings: NoSettings) -> Iterable[Issue]:
        if spec.title is not None and spec.title.startswith("UNTITLED"):
            yield _issue("needs-title", id="needs-title:0:y", strength=0.9, fixable=True)
            yield _issue("needs-title", id="needs-title:0:x", strength=0.3, fixable=True)

    report = run_pipeline(
        _untitled(bar_spec), engine=RuleEngine([_rule("needs-title", two_issues, _fix_title)])
    )
    assert len(report.issues) == 2
    assert [f.issue_id for f in report.fixes] == ["needs-title:0:y"]
    assert report.unfixed == ()  # resolved, not unfixed


def test_declined_issue_stays_in_the_report_as_unfixed(bar_spec: ChartSpec) -> None:
    declines = _rule(
        "needs-title", _needs_title, lambda e, i, c: NotFixable("Titles need a human.")
    )
    report = run_pipeline(_untitled(bar_spec), engine=RuleEngine([declines]))
    assert [i.id for i in report.issues] == ["needs-title:0:y"]
    assert report.fixes == ()
    assert report.corrected is None
    [entry] = report.unfixed
    assert (entry.issue_id, entry.reason, entry.message) == (
        "needs-title:0:y",
        UnfixedReason.DECLINED,
        "Titles need a human.",
    )
    assert report.score.score == pytest.approx(0.5)  # still counts against the chart


def test_conflicting_fixes_are_reverted_and_stop_the_loop(bar_spec: ChartSpec) -> None:
    """Fixing "a" raises nothing new, but fixing "b" brings "a" back: they undo each other."""

    def check(spec: ChartSpec, settings: NoSettings) -> Iterable[Issue]:
        if spec.title == "A":
            yield _issue("flips", id="flips:0:a", strength=0.9, fixable=True)
        if spec.title in ("A", "B"):
            yield _issue("flips", id="flips:0:b", strength=0.6, fixable=True)
        if spec.description is None:
            yield _issue("flips", id="flips:0:c", strength=0.1, fixable=True)

    def fix(editor: SpecEditor, issue: Issue, settings: NoSettings) -> str:
        part = issue.id.rsplit(":", 1)[1]
        if part == "c":
            editor.set(DESCRIPTION, "Described")
        else:
            editor.set(TITLE, "B" if part == "a" else "A")
        return f"Fix {part}"

    spec = bar_spec.model_copy(update={"title": "A", "description": None})
    report = run_pipeline(spec, engine=RuleEngine([_rule("flips", check, fix)]))
    assert [f.issue_id for f in report.fixes] == ["flips:0:a"]
    assert [(u.issue_id, u.reason) for u in report.unfixed] == [
        ("flips:0:b", UnfixedReason.CONFLICT),
        ("flips:0:c", UnfixedReason.STOPPED),
    ]
    assert "flips:0:a" in report.unfixed[0].message
    assert report.corrected is not None
    assert report.corrected.title == "B"  # the conflicting fix was undone
    assert report.corrected.description is None  # never reached


def test_ineffective_fix_is_reverted_and_the_loop_continues(bar_spec: ChartSpec) -> None:
    def two(spec: ChartSpec, settings: NoSettings) -> Iterable[Issue]:
        if spec.description is None:
            yield _issue("two", id="two:0:sticky", strength=0.9, fixable=True)
        if spec.title != "Done":
            yield _issue("two", id="two:0:title", strength=0.4, fixable=True)

    def fix(editor: SpecEditor, issue: Issue, settings: NoSettings) -> str:
        editor.set(TITLE, "Done" if issue.id.endswith("title") else "Wrong field")
        return "Fix"

    spec = bar_spec.model_copy(update={"description": None})
    report = run_pipeline(spec, engine=RuleEngine([_rule("two", two, fix)]))
    assert [(u.issue_id, u.reason) for u in report.unfixed] == [
        ("two:0:sticky", UnfixedReason.INEFFECTIVE)
    ]
    assert [f.issue_id for f in report.fixes] == ["two:0:title"]
    assert report.corrected is not None
    assert report.corrected.title == "Done"


def _many_issues(count: int) -> Rule[NoSettings]:
    """``count`` independent issues. Fixing issue n appends n to the title."""

    def check(spec: ChartSpec, settings: NoSettings) -> Iterable[Issue]:
        done = set((spec.title or "").split(","))
        for n in range(count):
            if str(n) not in done:
                yield _issue("many", id=f"many:0:{n}", strength=0.5, fixable=True)

    def fix(editor: SpecEditor, issue: Issue, settings: NoSettings) -> str:
        n = issue.id.rsplit(":", 1)[1]
        editor.set(TITLE, ",".join(filter(None, [editor.spec.title or "", n])))
        return f"Fix {n}"

    return _rule("many", check, fix)


def test_round_limit_caps_fix_attempts_and_reports_the_rest(bar_spec: ChartSpec) -> None:
    spec = bar_spec.model_copy(update={"title": None})
    engine = RuleEngine([_many_issues(5)])
    report = run_pipeline(spec, engine=engine, max_rounds=2)
    # Equal strengths and one rule, so issue id breaks the tie: 0 then 1.
    assert [f.issue_id for f in report.fixes] == ["many:0:0", "many:0:1"]
    assert [(u.issue_id, u.reason) for u in report.unfixed] == [
        (f"many:0:{n}", UnfixedReason.ROUND_LIMIT) for n in (2, 3, 4)
    ]

    unlimited = run_pipeline(spec, engine=engine)
    assert len(unlimited.fixes) == 5
    assert unlimited.unfixed == ()


def test_zero_rounds_fixes_nothing_and_negative_is_an_error(bar_spec: ChartSpec) -> None:
    spec = _untitled(bar_spec)
    report = run_pipeline(spec, engine=RuleEngine([NEEDS_TITLE]), max_rounds=0)
    assert report.fixes == ()
    assert [u.reason for u in report.unfixed] == [UnfixedReason.ROUND_LIMIT]
    with pytest.raises(ValueError, match="max_rounds"):
        run_pipeline(spec, engine=RuleEngine([NEEDS_TITLE]), max_rounds=-1)


def test_fix_order_is_strength_then_rule_id(bar_spec: ChartSpec) -> None:
    """Every fix appends its rule id to the title, which records the order they ran in."""

    def appender(rule_id: str, strength: float) -> Rule[NoSettings]:
        def check(spec: ChartSpec, settings: NoSettings) -> Iterable[Issue]:
            if rule_id not in (spec.title or "").split():
                yield _issue(rule_id, strength=strength, fixable=True)

        def fix(editor: SpecEditor, issue: Issue, settings: NoSettings) -> str:
            editor.set(TITLE, f"{editor.spec.title or ''} {rule_id}".strip())
            return "Append"

        return _rule(rule_id, check, fix)

    rules = [appender("bravo", 0.6), appender("charlie", 0.9), appender("alpha", 0.6)]
    spec = bar_spec.model_copy(update={"title": None})
    for ordering in (rules, list(reversed(rules))):
        report = run_pipeline(spec, engine=RuleEngine(ordering))
        assert [f.rule_id for f in report.fixes] == ["charlie", "alpha", "bravo"]
        assert report.corrected is not None
        assert report.corrected.title == "charlie alpha bravo"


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
