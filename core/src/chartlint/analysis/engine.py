"""Analyzers produce issues. The rule engine is the deterministic one.

``Analyzer`` is the extension point for Stage 2: an ML classifier implements the same
protocol and the pipeline merges its issues with the rule engine's.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Protocol

from pydantic import ValidationError

from chartlint.analysis.registry import discover_rules
from chartlint.analysis.rule import Rule, SpecEditor
from chartlint.spec import AppliedFix, ChartSpec, Issue


class Analyzer(Protocol):
    @property
    def name(self) -> str: ...

    def analyze(self, spec: ChartSpec) -> list[Issue]: ...


class RuleError(RuntimeError):
    """A rule misbehaved: it raised, returned malformed issues, or produced an invalid fix."""

    def __init__(self, rule_id: str, message: str) -> None:
        super().__init__(f"rule {rule_id!r}: {message}")
        self.rule_id = rule_id


class RuleEngine:
    """Runs a set of rules (by default, every discovered built-in rule)."""

    name = "rules"

    def __init__(self, rules: Iterable[Rule] | None = None) -> None:
        loaded = tuple(rules) if rules is not None else discover_rules()
        ids = [r.id for r in loaded]
        if len(ids) != len(set(ids)):
            raise ValueError("rule ids must be unique")
        self._rules = {r.id: r for r in loaded}

    @property
    def rules(self) -> tuple[Rule, ...]:
        return tuple(self._rules.values())

    def get(self, rule_id: str) -> Rule | None:
        return self._rules.get(rule_id)

    def analyze(self, spec: ChartSpec) -> list[Issue]:
        """All issues from all rules, strongest first. Rule bugs surface as RuleError."""
        issues: list[Issue] = []
        seen: set[str] = set()
        for rule in self._rules.values():
            try:
                found = list(rule.check(spec))
            except Exception as exc:
                raise RuleError(rule.id, f"check raised {exc!r}") from exc
            for issue in found:
                if issue.rule_id != rule.id:
                    raise RuleError(rule.id, f"returned an issue for rule {issue.rule_id!r}")
                if issue.analyzer != self.name:
                    raise RuleError(rule.id, f"issue analyzer must be {self.name!r}")
                if issue.fixable and not rule.fixable:
                    raise RuleError(rule.id, "marked an issue fixable but has no fixer")
                if issue.id in seen:
                    raise RuleError(rule.id, f"duplicate issue id {issue.id!r}")
                seen.add(issue.id)
                issues.append(issue)
        return sorted(issues, key=lambda i: -i.strength)

    def fix(self, spec: ChartSpec, issue: Issue) -> tuple[ChartSpec, AppliedFix] | None:
        """Apply the owning rule's fixer to one issue. None if it isn't fixable here."""
        rule = self._rules.get(issue.rule_id)
        if rule is None or rule.fix is None or not issue.fixable:
            return None
        editor = SpecEditor(spec)
        try:
            description = rule.fix(editor, issue)
        except ValidationError as exc:
            raise RuleError(rule.id, f"fix produced an invalid spec: {exc}") from exc
        except Exception as exc:
            raise RuleError(rule.id, f"fix raised {exc!r}") from exc
        if description is None or not editor.changes:
            return None
        applied = AppliedFix(
            issue_id=issue.id,
            rule_id=rule.id,
            description=description,
            changes=editor.changes,
        )
        return editor.spec, applied
