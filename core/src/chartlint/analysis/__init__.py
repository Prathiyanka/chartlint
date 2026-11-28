"""Analysis: the rule interface, automatic discovery, the rule engine, and the pipeline."""

from chartlint.analysis.engine import Analyzer, RuleEngine, RuleError, SettingsOverride, issue_order
from chartlint.analysis.pipeline import DEFAULT_MAX_ROUNDS, FixRun, apply_fixes, run_pipeline
from chartlint.analysis.registry import RegistryError, discover_rules
from chartlint.analysis.rule import (
    CheckFn,
    FixFn,
    FixResult,
    NoSettings,
    NotFixable,
    Rule,
    RuleSettings,
    SpecEditor,
    issue_id,
)
from chartlint.analysis.settings import (
    SettingInfo,
    SettingKind,
    SettingsDescriptionError,
    describe_settings,
)

__all__ = [
    "DEFAULT_MAX_ROUNDS",
    "Analyzer",
    "CheckFn",
    "FixFn",
    "FixResult",
    "FixRun",
    "NoSettings",
    "NotFixable",
    "RegistryError",
    "Rule",
    "RuleEngine",
    "RuleError",
    "RuleSettings",
    "SettingInfo",
    "SettingKind",
    "SettingsDescriptionError",
    "SettingsOverride",
    "SpecEditor",
    "apply_fixes",
    "describe_settings",
    "discover_rules",
    "issue_id",
    "issue_order",
    "run_pipeline",
]
