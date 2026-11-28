import importlib
import pkgutil
import textwrap
import uuid
from pathlib import Path

import pytest

import chartlint.rules
from chartlint.analysis import RegistryError, Rule, discover_rules

RULE_TEMPLATE = """
from chartlint.analysis import Rule
RULE = Rule(id="{rule_id}", title="t", rationale="r", check=lambda spec, settings: [])
"""


def make_package(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, files: dict[str, str]) -> str:
    name = f"fake_rules_{uuid.uuid4().hex[:8]}"  # unique, so imports never collide
    pkg = tmp_path / name
    pkg.mkdir()
    (pkg / "__init__.py").write_text("")
    for filename, body in files.items():
        (pkg / filename).write_text(textwrap.dedent(body))
    monkeypatch.syspath_prepend(str(tmp_path))
    return name


def test_discovers_one_rule_per_module_sorted_by_id(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    name = make_package(
        tmp_path,
        monkeypatch,
        {
            "zeta.py": RULE_TEMPLATE.format(rule_id="zeta-rule"),
            "alpha.py": RULE_TEMPLATE.format(rule_id="alpha-rule"),
            "_helpers.py": "SHARED = 1\n",  # skipped: no RULE needed
        },
    )
    assert [r.id for r in discover_rules(name)] == ["alpha-rule", "zeta-rule"]


def test_module_without_rule_is_an_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    name = make_package(tmp_path, monkeypatch, {"forgot.py": "x = 1\n"})
    with pytest.raises(RegistryError, match="must define a module-level RULE"):
        discover_rules(name)


def test_duplicate_ids_are_an_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    name = make_package(
        tmp_path,
        monkeypatch,
        {
            "a.py": RULE_TEMPLATE.format(rule_id="same"),
            "b.py": RULE_TEMPLATE.format(rule_id="same"),
        },
    )
    with pytest.raises(RegistryError, match="duplicate rule id"):
        discover_rules(name)


def test_non_package_is_an_error() -> None:
    with pytest.raises(RegistryError, match="not a package"):
        discover_rules("chartlint.analysis.rule")


def test_builtin_rules_are_discoverable() -> None:
    rules = discover_rules()
    assert all(r.id for r in rules)


def test_every_builtin_rule_module_exports_a_rule_with_a_unique_id() -> None:
    """Checked directly, without discover_rules, so a discovery bug can't hide a bad module."""
    modules = [m.name for m in pkgutil.iter_modules(chartlint.rules.__path__)]
    public = [name for name in modules if not name.startswith("_")]
    assert public, "expected at least one built-in rule module"
    ids = []
    for name in public:
        module = importlib.import_module(f"chartlint.rules.{name}")
        rule = getattr(module, "RULE", None)
        assert isinstance(rule, Rule), f"chartlint.rules.{name} must define RULE = Rule(...)"
        ids.append(rule.id)
    assert len(ids) == len(set(ids)), f"duplicate rule ids: {sorted(ids)}"
    assert sorted(ids) == [r.id for r in discover_rules()]
