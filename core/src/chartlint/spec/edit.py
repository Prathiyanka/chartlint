"""The one sanctioned way to change a ChartSpec: :func:`replace_at`.

Fixers and what-if controls must edit specs through this function so that:

1. the whole spec is re-validated (required channels, field references, dual-y rules),
2. provenance stays truthful: entries at or under the changed path are dropped (they
   describe the old value), and the path is recorded as ``fixed``,
3. every edit yields a :class:`Change` record for the UI ("y-axis start: 95 → 0").
"""

from __future__ import annotations

from pydantic import JsonValue
from pydantic_core import to_jsonable_python

from chartlint.spec._base import StrictModel
from chartlint.spec.chart import ChartSpec
from chartlint.spec.pointer import JsonPointer, is_within, resolve_pointer, set_at, split_pointer
from chartlint.spec.provenance import FieldProvenance, ValueSource

_NOT_EDITABLE = frozenset({"meta", "spec_version"})


class Change(StrictModel):
    path: JsonPointer
    before: JsonValue
    after: JsonValue


def replace_at(
    spec: ChartSpec,
    pointer: JsonPointer,
    value: object,
    *,
    source: ValueSource = ValueSource.FIXED,
) -> tuple[ChartSpec, Change]:
    """Return a new spec with ``value`` at ``pointer``, plus the change record.

    ``value`` may be a plain value, a schema model, or ``None`` to unset an optional
    field. A no-op (same value) returns the original spec unchanged. Raises
    ``PointerError`` if the path doesn't exist, and ``ValidationError`` if the result
    is invalid. The input spec is never modified.
    """
    tokens = split_pointer(pointer)
    if not tokens or tokens[0] in _NOT_EDITABLE:
        raise ValueError(f"{pointer!r} is not an editable chart path")

    before = to_jsonable_python(resolve_pointer(spec, pointer))
    if before == to_jsonable_python(value):
        return spec, Change(path=pointer, before=before, after=before)

    tree = set_at(spec.model_dump(), tokens, value)
    assert isinstance(tree, dict)

    provenance = {k: v for k, v in spec.meta.provenance.items() if not is_within(k, pointer)}
    if value is not None:
        provenance[pointer] = FieldProvenance(source=source)
    tree["meta"] = {**tree["meta"], "provenance": provenance}

    updated = ChartSpec.model_validate(tree)
    after = to_jsonable_python(resolve_pointer(updated, pointer))
    return updated, Change(path=pointer, before=before, after=after)
