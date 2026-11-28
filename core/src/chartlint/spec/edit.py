"""The one sanctioned way to change a ChartSpec: :func:`replace_at`.

Fixers and what-if controls must edit specs through this function so that:

1. the whole spec is re-validated (required channels, field references, dual-y rules),
2. provenance stays truthful: entries at or under the changed path are dropped (they
   describe the old value), and the path is recorded as ``fixed``,
3. every edit yields a :class:`Change` record for the UI ("y-axis start: 95 → 0").
"""

from __future__ import annotations

from collections.abc import Mapping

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
    updated, (change,) = replace_many(spec, {pointer: value}, source=source)
    return updated, change


def replace_many(
    spec: ChartSpec,
    edits: Mapping[JsonPointer, object],
    *,
    source: ValueSource = ValueSource.FIXED,
) -> tuple[ChartSpec, tuple[Change, ...]]:
    """Apply several edits at once, validating only the final spec.

    Use it when no single edit is valid on its own, e.g. replacing the data and the
    layers that reference it together. Pointers must not overlap (one inside another).
    Provenance and change records work exactly as in :func:`replace_at`, with one
    ``Change`` per pointer, in the order given. No-op edits are returned with
    ``before == after`` and leave provenance alone.
    """
    pointers = list(edits)
    for i, a in enumerate(pointers):
        tokens = split_pointer(a)
        if not tokens or tokens[0] in _NOT_EDITABLE:
            raise ValueError(f"{a!r} is not an editable chart path")
        for b in pointers[i + 1 :]:
            if is_within(a, b) or is_within(b, a):
                raise ValueError(f"edits {a!r} and {b!r} overlap")

    befores = {p: to_jsonable_python(resolve_pointer(spec, p)) for p in pointers}
    changed = [p for p in pointers if befores[p] != to_jsonable_python(edits[p])]
    if not changed:
        return spec, tuple(Change(path=p, before=befores[p], after=befores[p]) for p in pointers)

    tree: object = spec.model_dump()
    provenance = dict(spec.meta.provenance)
    for pointer in changed:
        tree = set_at(tree, split_pointer(pointer), edits[pointer])
        provenance = {k: v for k, v in provenance.items() if not is_within(k, pointer)}
        if edits[pointer] is not None:
            provenance[pointer] = FieldProvenance(source=source)
    assert isinstance(tree, dict)
    tree["meta"] = {**tree["meta"], "provenance": provenance}

    updated = ChartSpec.model_validate(tree)
    return updated, tuple(
        Change(path=p, before=befores[p], after=to_jsonable_python(resolve_pointer(updated, p)))
        for p in pointers
    )
