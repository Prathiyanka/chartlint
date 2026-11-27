"""Analysis: the rule interface, automatic discovery, the rule engine, and the pipeline."""

from chartlint.analysis.engine import Analyzer, RuleEngine, RuleError
from chartlint.analysis.pipeline import apply_fixes, run_pipeline
from chartlint.analysis.registry import RegistryError, discover_rules
from chartlint.analysis.rule import CheckFn, FixFn, Rule, SpecEditor, issue_id

__all__ = [
    "Analyzer",
    "CheckFn",
    "FixFn",
    "RegistryError",
    "Rule",
    "RuleEngine",
    "RuleError",
    "SpecEditor",
    "apply_fixes",
    "discover_rules",
    "issue_id",
    "run_pipeline",
]
