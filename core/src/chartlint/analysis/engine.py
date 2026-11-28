"""Analyzers produce issues. The rule engine is the deterministic one.

``Analyzer`` is the extension point for Stage 2: an ML classifier implements the same
protocol and the pipeline merges its issues with the rule engine's.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any, Protocol

from pydantic import ValidationError

from chartlint.analysis.registry import discover_rules
from chartlint.analysis.rule import NotFixable, Rule, RuleSettings, SpecEditor
from chartlint.spec import AppliedFix, ChartSpec, Issue

#: Overrides for one rule: a full settings instance, or a partial mapping of fields.
SettingsOverride = RuleSettings | Mapping[str, Any]


class Analyzer(Protocol):
    @property
    def name(self) -> str: ...

    def analyze(self, spec: ChartSpec) -> list[Issue]: ...


class RuleError(RuntimeError):
    """A rule misbehaved: it raised, returned malformed issues, or produced an invalid fix."""

    def __init__(self, rule_id: str, message: str) -> None:
        super().__init__(f"rule {rule_id!r}: {message}")
        self.rule_id = rule_id


def issue_order(issue: Issue) -> tuple[float, str, str]:
    """The one deterministic order: strongest first, then rule id, then issue id."""
    return (-issue.strength, issue.rule_id, issue.id)


def _resolve_settings(rule: Rule[Any], override: SettingsOverride | None) -> RuleSettings:
    defaults: RuleSettings = rule.defaults
    if override is None:
        return defaults
    settings_type: type[RuleSettings] = rule.settings_type
    if isinstance(override, RuleSettings):
        if not isinstance(override, settings_type):
            raise TypeError(
                f"rule {rule.id!r} takes {settings_type.__name__}, not {type(override).__name__}"
            )
        return override
    # Partial overrides start from the defaults and are fully re-validated.
    return settings_type.model_validate({**defaults.model_dump(), **override})


class RuleEngine:
    """Runs a set of rules (by default, every discovered built-in rule).

    ``settings`` overrides thresholds per rule id. Unknown ids are an error, so a typo in a
    what-if control can't silently do nothing.
    """

    name = "rules"

    def __init__(
        self,
        rules: Iterable[Rule[Any]] | None = None,
        *,
        settings: Mapping[str, SettingsOverride] | None = None,
    ) -> None:
        loaded = tuple(rules) if rules is not None else discover_rules()
        ids = [r.id for r in loaded]
        if len(ids) != len(set(ids)):
            raise ValueError("rule ids must be unique")
        self._rules: dict[str, Rule[Any]] = {r.id: r for r in loaded}
        overrides = dict(settings or {})
        unknown = sorted(overrides.keys() - self._rules.keys())
        if unknown:
            raise ValueError(f"settings given for unknown rules: {unknown}")
        self._settings: dict[str, RuleSettings] = {
            rule_id: _resolve_settings(rule, overrides.get(rule_id))
            for rule_id, rule in self._rules.items()
        }

    @property
    def rules(self) -> tuple[Rule[Any], ...]:
        return tuple(self._rules.values())

    def get(self, rule_id: str) -> Rule[Any] | None:
        return self._rules.get(rule_id)

    def settings_for(self, rule_id: str) -> RuleSettings:
        """The settings this engine runs ``rule_id`` with (defaults plus overrides)."""
        return self._settings[rule_id]

    def with_settings(self, settings: Mapping[str, SettingsOverride]) -> RuleEngine:
        """A new engine with the same rules and these overrides layered on the current ones."""
        merged: dict[str, SettingsOverride] = dict(self._settings)
        for rule_id, override in settings.items():
            if isinstance(override, RuleSettings) or rule_id not in self._settings:
                merged[rule_id] = override
            else:
                merged[rule_id] = {**self._settings[rule_id].model_dump(), **override}
        return RuleEngine(self.rules, settings=merged)

    def analyze(self, spec: ChartSpec) -> list[Issue]:
        """All issues from all rules in :func:`issue_order`. Rule bugs surface as RuleError."""
        issues: list[Issue] = []
        seen: set[str] = set()
        for rule in self._rules.values():
            try:
                found = list(rule.check(spec, self._settings[rule.id]))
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
        return sorted(issues, key=issue_order)

    def fix(self, spec: ChartSpec, issue: Issue) -> tuple[ChartSpec, AppliedFix] | NotFixable:
        """Apply the owning rule's fixer to one issue, or say why it wasn't fixed."""
        rule = self._rules.get(issue.rule_id)
        if rule is None or rule.fix is None or not issue.fixable:
            return NotFixable("No automatic fix is available for this issue.")
        editor = SpecEditor(spec)
        try:
            result = rule.fix(editor, issue, self._settings[rule.id])
        except ValidationError as exc:
            raise RuleError(rule.id, f"fix produced an invalid spec: {exc}") from exc
        except Exception as exc:
            raise RuleError(rule.id, f"fix raised {exc!r}") from exc
        if isinstance(result, NotFixable):
            return result
        if not isinstance(result, str) or not result.strip():
            raise RuleError(rule.id, "fix must return a description or NotFixable")
        if not editor.changes:
            return NotFixable("The fixer found nothing to change.")
        applied = AppliedFix(
            issue_id=issue.id,
            rule_id=rule.id,
            description=result,
            changes=editor.changes,
        )
        return editor.spec, applied
