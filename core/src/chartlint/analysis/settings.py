"""Machine-readable descriptions of rule settings, so a UI can generate controls for them.

Each field of a rule's :class:`~chartlint.analysis.RuleSettings` becomes a
:class:`SettingInfo` with its kind, default, bounds and description. Bounds come from the
field's own ``Field(ge=..., lt=...)`` constraints, so the description can't drift from the
validation that actually runs. Cross-field checks (e.g. ``min_ratio < max_ratio``) can't
be expressed per field; the server still rejects such combinations with a clear error.
"""

from __future__ import annotations

import re
from typing import Any, Literal, get_args, get_origin

import annotated_types
from pydantic import JsonValue
from pydantic.fields import FieldInfo
from pydantic_core import to_jsonable_python

from chartlint.analysis.rule import RuleSettings
from chartlint.spec._base import StrictModel

SettingKind = Literal["number", "integer", "boolean", "string-list"]


class SettingInfo(StrictModel):
    name: str  # the field name, used as the override key
    label: str  # "Max slices"
    kind: SettingKind
    default: JsonValue
    minimum: float | None = None
    maximum: float | None = None
    exclusive_minimum: bool = False  # True when the bound itself isn't allowed (gt / lt)
    exclusive_maximum: bool = False
    description: str


class SettingsDescriptionError(TypeError):
    """A settings field can't be described (unsupported type or missing description)."""


def _kind(annotation: Any) -> SettingKind:
    if annotation is bool:
        return "boolean"
    if annotation is int:
        return "integer"
    if annotation is float:
        return "number"
    if get_origin(annotation) is tuple and get_args(annotation) == (str, ...):
        return "string-list"
    raise SettingsDescriptionError(f"unsupported settings type {annotation!r}")


def _label(name: str) -> str:
    words = re.sub(r"_+", " ", name).strip()
    return words[:1].upper() + words[1:]


def _bounds(info: FieldInfo) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for meta in info.metadata:
        if isinstance(meta, annotated_types.Ge):
            out["minimum"] = float(meta.ge)  # type: ignore[arg-type]
        elif isinstance(meta, annotated_types.Gt):
            out.update(minimum=float(meta.gt), exclusive_minimum=True)  # type: ignore[arg-type]
        elif isinstance(meta, annotated_types.Le):
            out["maximum"] = float(meta.le)  # type: ignore[arg-type]
        elif isinstance(meta, annotated_types.Lt):
            out.update(maximum=float(meta.lt), exclusive_maximum=True)  # type: ignore[arg-type]
    return out


def describe_settings(settings_type: type[RuleSettings]) -> tuple[SettingInfo, ...]:
    """Describe every field of ``settings_type``, in declaration order."""
    defaults = settings_type()
    out: list[SettingInfo] = []
    for name, info in settings_type.model_fields.items():
        if not info.description:
            raise SettingsDescriptionError(f"{settings_type.__name__}.{name} has no description")
        kind = _kind(info.annotation)
        out.append(
            SettingInfo(
                name=name,
                label=_label(name),
                kind=kind,
                default=to_jsonable_python(getattr(defaults, name)),
                description=info.description,
                **(_bounds(info) if kind in ("number", "integer") else {}),
            )
        )
    return tuple(out)
