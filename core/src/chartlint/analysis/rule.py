"""The rule interface: a pure check function, an optional fixer, and typed settings.

A rule module defines a module-level ``RULE = Rule(...)``. The registry discovers it
automatically (see :mod:`chartlint.analysis.registry`), so there's no central list to edit.

* ``check(spec, settings) -> Iterable[Issue]`` must be a **pure function of its inputs**.
  No I/O, no global state, and the same spec and settings always give the same issues.
* ``fix(editor, issue, settings) -> str | NotFixable`` gets a :class:`SpecEditor`, **not**
  a spec it could return. Its only way to change anything is ``editor.set(pointer,
  value)``, which goes through :func:`~chartlint.spec.replace_at`. So every fix is
  re-validated, keeps provenance truthful, and produces ``Change`` records. The fixer
  returns a short description ("Start the y-axis at 0"), or :class:`NotFixable` with a
  reason when it can't fix this instance. The issue then stays in the report as unfixed.
* ``settings`` is the rule's thresholds as a frozen :class:`RuleSettings` model. The
  rule declares its defaults, and an engine can override them, so tests and what-if
  controls can move a threshold without touching rule code.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field

from chartlint.spec import (
    Change,
    ChartSpec,
    Issue,
    JsonPointer,
    ValueSource,
    replace_at,
    replace_many,
)
from chartlint.spec._base import StrictModel

_RULE_ID = re.compile(r"^[a-z][a-z0-9]*(-[a-z0-9]+)*$")


class RuleSettings(StrictModel):
    """Base class for a rule's thresholds. Frozen and strict, like every schema model."""


class NoSettings(RuleSettings):
    """For rules without thresholds."""


@dataclass(frozen=True, slots=True)
class NotFixable:
    """A fixer's way of declining: this instance can't be fixed automatically."""

    reason: str  # shown to the user, e.g. "The slices have no category field to plot."

    def __post_init__(self) -> None:
        if not self.reason.strip():
            raise ValueError("NotFixable needs a reason")


class SpecEditor:
    """Accumulates validated edits to a spec. The only write path available to fixers."""

    def __init__(self, spec: ChartSpec) -> None:
        self._spec = spec
        self._changes: list[Change] = []

    @property
    def spec(self) -> ChartSpec:
        """The spec with all edits so far applied."""
        return self._spec

    @property
    def changes(self) -> tuple[Change, ...]:
        return tuple(self._changes)

    def set(self, pointer: JsonPointer, value: object) -> None:
        """Set ``value`` at ``pointer``. No-ops are not recorded as changes."""
        self._spec, change = replace_at(self._spec, pointer, value, source=ValueSource.FIXED)
        if change.before != change.after:
            self._changes.append(change)

    def set_many(self, edits: Mapping[JsonPointer, object]) -> None:
        """Set several values at once, validating only the result. Pointers can't overlap."""
        self._spec, changes = replace_many(self._spec, edits, source=ValueSource.FIXED)
        self._changes.extend(c for c in changes if c.before != c.after)


type FixResult = str | NotFixable
type CheckFn[S: RuleSettings] = Callable[[ChartSpec, S], Iterable[Issue]]
type FixFn[S: RuleSettings] = Callable[[SpecEditor, Issue, S], FixResult]


def _no_settings() -> NoSettings:
    return NoSettings()


@dataclass(frozen=True, slots=True)
class Rule[S: RuleSettings]:
    id: str  # kebab-case, e.g. "truncated-y-axis"
    title: str  # short name for lists, e.g. "Truncated y-axis"
    rationale: str  # one or two sentences on *why* this misleads
    check: CheckFn[S]
    fix: FixFn[S] | None = None
    # The rule's default thresholds. Rules without thresholds leave this as NoSettings.
    defaults: S = field(default_factory=_no_settings)  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if not _RULE_ID.match(self.id):
            raise ValueError(f"rule id must be kebab-case: {self.id!r}")
        if not isinstance(self.defaults, RuleSettings):
            raise TypeError(f"rule {self.id!r}: defaults must be a RuleSettings instance")

    @property
    def fixable(self) -> bool:
        return self.fix is not None

    @property
    def settings_type(self) -> type[S]:
        return type(self.defaults)


def issue_id(rule_id: str, layer: int, channel: str) -> str:
    """The stable issue-id convention: ``"{rule_id}:{layer}:{channel}"``.

    ``channel`` is an encoding channel ("y") or, for chart-level issues, a short part
    name ("view", "slices").
    """
    return f"{rule_id}:{layer}:{channel}"
