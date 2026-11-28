"""Automatic rule discovery: one module per rule, no central list.

Every public module in the rules package (by default :mod:`chartlint.rules`) must define
a module-level ``RULE``. Modules whose names start with ``_`` hold shared helpers and are
skipped. Discovery is a *pure scan* that returns the rules, with no global mutable registry,
so tests and future plugins can build engines from any set of rules.
"""

from __future__ import annotations

import importlib
import pkgutil
from types import ModuleType
from typing import Any

from chartlint.analysis.rule import Rule

BUILTIN_RULES_PACKAGE = "chartlint.rules"


class RegistryError(RuntimeError):
    """A rule module is malformed, or two rules share an id."""


def discover_rules(package: str | ModuleType = BUILTIN_RULES_PACKAGE) -> tuple[Rule[Any], ...]:
    """Import every rule module in ``package`` and return their ``RULE``s, sorted by id."""
    pkg = importlib.import_module(package) if isinstance(package, str) else package
    if not hasattr(pkg, "__path__"):
        raise RegistryError(f"{pkg.__name__} is not a package")

    rules: dict[str, Rule[Any]] = {}
    for info in pkgutil.iter_modules(pkg.__path__):
        if info.name.startswith("_"):
            continue
        module = importlib.import_module(f"{pkg.__name__}.{info.name}")
        rule = getattr(module, "RULE", None)
        if not isinstance(rule, Rule):
            raise RegistryError(f"{module.__name__} must define a module-level RULE = Rule(...)")
        if rule.id in rules:
            raise RegistryError(f"duplicate rule id {rule.id!r} in {module.__name__}")
        rules[rule.id] = rule
    return tuple(sorted(rules.values(), key=lambda r: r.id))
