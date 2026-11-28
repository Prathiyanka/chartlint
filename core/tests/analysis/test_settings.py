"""Settings descriptions: what GET /rules exposes so the UI can generate controls."""

import pytest
from pydantic import Field

from chartlint.analysis import (
    NoSettings,
    RuleSettings,
    SettingsDescriptionError,
    describe_settings,
    discover_rules,
)
from chartlint.rules.extreme_aspect_ratio import ExtremeAspectRatioSettings


class _Example(RuleSettings):
    ratio: float = Field(default=0.5, gt=0, lt=1, description="A ratio.")
    count: int = Field(default=3, ge=1, le=9, description="A count.")
    enabled: bool = Field(default=True, description="A switch.")
    words: tuple[str, ...] = Field(default=("a", "b"), description="Some words.")


def test_kinds_defaults_and_bounds() -> None:
    ratio, count, enabled, words = describe_settings(_Example)
    assert ratio.model_dump() == {
        "name": "ratio",
        "label": "Ratio",
        "kind": "number",
        "default": 0.5,
        "minimum": 0,
        "maximum": 1,
        "exclusive_minimum": True,
        "exclusive_maximum": True,
        "description": "A ratio.",
    }
    assert (count.kind, count.minimum, count.maximum, count.exclusive_minimum) == (
        "integer",
        1,
        9,
        False,
    )
    assert (enabled.kind, enabled.minimum) == ("boolean", None)
    assert (words.kind, words.default) == ("string-list", ["a", "b"])


def test_labels_are_humanized() -> None:
    assert [s.label for s in describe_settings(ExtremeAspectRatioSettings)] == [
        "Min ratio",
        "Max ratio",
        "Severe factor",
    ]


def test_no_settings_describes_nothing() -> None:
    assert describe_settings(NoSettings) == ()


def test_missing_description_is_an_error() -> None:
    class Undocumented(RuleSettings):
        x: float = 1.0

    with pytest.raises(SettingsDescriptionError, match="no description"):
        describe_settings(Undocumented)


def test_unsupported_type_is_an_error() -> None:
    class Odd(RuleSettings):
        x: dict[str, int] = Field(default_factory=dict, description="?")

    with pytest.raises(SettingsDescriptionError, match="unsupported"):
        describe_settings(Odd)


@pytest.mark.parametrize("rule", discover_rules(), ids=lambda r: r.id)
def test_every_builtin_setting_can_become_a_control(rule: object) -> None:
    """Numbers need both bounds so the UI can draw a slider, and defaults must fit them."""
    for info in describe_settings(rule.settings_type):  # type: ignore[attr-defined]
        assert info.description.endswith((".", ")"))
        if info.kind in ("number", "integer"):
            assert info.minimum is not None, info.name
            assert info.maximum is not None, info.name
            assert isinstance(info.default, int | float)
            assert info.minimum <= info.default <= info.maximum
