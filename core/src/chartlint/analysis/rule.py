"""The rule interface: a pure check function, plus an optional fixer.

A rule module defines a module-level ``RULE = Rule(...)``. The registry discovers it
automatically (see :mod:`chartlint.analysis.registry`), so there's no central list to edit.

* ``check(spec) -> Iterable[Issue]`` must be a **pure function of the spec**. No I/O, no
  global state, and the same spec always gives the same issues.
* ``fix(editor, issue) -> str | None`` gets a :class:`SpecEditor`, **not** a spec it could
  return. Its only way to change anything is ``editor.set(pointer, value)``, which goes
  through :func:`~chartlint.spec.replace_at`. So every fix is re-validated, keeps
  provenance truthful, and produces ``Change`` records. The fixer returns a short
  description ("Start the y-axis at 0"), or ``None`` if it can't fix this instance.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from chartlint.spec import Change, ChartSpec, Issue, JsonPointer, ValueSource, replace_at

_RULE_ID = re.compile(r"^[a-z][a-z0-9]*(-[a-z0-9]+)*$")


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


CheckFn = Callable[[ChartSpec], Iterable[Issue]]
FixFn = Callable[[SpecEditor, Issue], str | None]


@dataclass(frozen=True, slots=True)
class Rule:
    id: str  # kebab-case, e.g. "truncated-y-axis"
    title: str  # short name for lists, e.g. "Truncated y-axis"
    rationale: str  # one or two sentences on *why* this misleads
    check: CheckFn
    fix: FixFn | None = None

    def __post_init__(self) -> None:
        if not _RULE_ID.match(self.id):
            raise ValueError(f"rule id must be kebab-case: {self.id!r}")

    @property
    def fixable(self) -> bool:
        return self.fix is not None


def issue_id(rule_id: str, layer: int, channel: str) -> str:
    """The stable issue-id convention: ``"{rule_id}:{layer}:{channel}"``."""
    return f"{rule_id}:{layer}:{channel}"
