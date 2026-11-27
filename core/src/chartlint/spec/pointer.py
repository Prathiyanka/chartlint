"""RFC 6901 JSON Pointers over schema models.

Pointers address fields by their Python and JSON name (they're the same, since there are
no aliases), e.g. ``"/layers/0/encoding/y/scale/domain"``. They're used for provenance
keys and for the ``Change`` records fixers emit.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from pydantic import BaseModel

JsonPointer = str


class PointerError(LookupError):
    """The pointer is malformed or doesn't resolve."""


def split_pointer(pointer: JsonPointer) -> tuple[str, ...]:
    if pointer == "":
        return ()
    if not pointer.startswith("/"):
        raise PointerError(f"JSON pointer must start with '/': {pointer!r}")
    return tuple(t.replace("~1", "/").replace("~0", "~") for t in pointer[1:].split("/"))


def join_pointer(*tokens: str | int) -> JsonPointer:
    return "".join("/" + str(t).replace("~", "~0").replace("/", "~1") for t in tokens)


def is_within(pointer: JsonPointer, ancestor: JsonPointer) -> bool:
    """True if ``pointer`` equals ``ancestor`` or lies underneath it."""
    a, p = split_pointer(ancestor), split_pointer(pointer)
    return p[: len(a)] == a


def _step(node: object, token: str, pointer: JsonPointer) -> object:
    if isinstance(node, BaseModel):
        if token in type(node).model_fields:
            return getattr(node, token)
    elif isinstance(node, Mapping):
        if token in node:
            return node[token]
    elif (
        isinstance(node, Sequence)
        and not isinstance(node, str | bytes)
        and token.isdigit()
        and int(token) < len(node)
    ):
        return node[int(token)]
    raise PointerError(f"{pointer!r} does not resolve (stopped at {token!r})")


def resolve_pointer(root: object, pointer: JsonPointer) -> object:
    """Return the value at ``pointer`` inside a model, dict, or list/tuple tree."""
    node = root
    for token in split_pointer(pointer):
        node = _step(node, token, pointer)
    return node


def set_at(tree: object, tokens: Sequence[str], value: object) -> object:
    """Return a copy of a plain dict/list/tuple ``tree`` with ``value`` placed at ``tokens``.

    The path must already exist. Only the containers along the path are copied.
    """
    if not tokens:
        return value
    head, rest = tokens[0], tokens[1:]
    if isinstance(tree, dict):
        if head not in tree:
            raise PointerError(f"no key {head!r}")
        return {**tree, head: set_at(tree[head], rest, value)}
    if isinstance(tree, list | tuple):
        if not head.isdigit() or int(head) >= len(tree):
            raise PointerError(f"no index {head!r}")
        items = list(tree)
        items[int(head)] = set_at(items[int(head)], rest, value)
        return type(tree)(items)
    raise PointerError(f"cannot descend into {type(tree).__name__} at {head!r}")
