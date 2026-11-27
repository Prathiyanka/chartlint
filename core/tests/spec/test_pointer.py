import pytest

from chartlint.spec.pointer import (
    PointerError,
    is_within,
    join_pointer,
    resolve_pointer,
    set_at,
    split_pointer,
)


@pytest.mark.parametrize(
    ("pointer", "tokens"),
    [
        ("", ()),
        ("/a", ("a",)),
        ("/layers/0/encoding", ("layers", "0", "encoding")),
        ("/a~1b/c~0d", ("a/b", "c~d")),
    ],
)
def test_split_and_join_round_trip(pointer: str, tokens: tuple[str, ...]) -> None:
    assert split_pointer(pointer) == tokens
    assert join_pointer(*tokens) == pointer


def test_split_rejects_relative_pointer() -> None:
    with pytest.raises(PointerError):
        split_pointer("layers/0")


def test_resolve_walks_dicts_and_sequences() -> None:
    tree = {"a": [{"b": 1}, {"b": (2, 3)}]}
    assert resolve_pointer(tree, "/a/1/b/0") == 2
    assert resolve_pointer(tree, "") is tree


@pytest.mark.parametrize("pointer", ["/missing", "/a/9", "/a/x", "/a/0/b/0"])
def test_resolve_raises_for_missing_paths(pointer: str) -> None:
    with pytest.raises(PointerError):
        resolve_pointer({"a": [{"b": 1}]}, pointer)


def test_is_within() -> None:
    assert is_within("/layers/0/encoding", "/layers")
    assert is_within("/layers", "/layers")
    assert not is_within("/layers", "/layers/0")
    assert not is_within("/layersx", "/layers")


def test_set_at_copies_only_the_path() -> None:
    sibling = {"keep": True}
    tree = {"a": ({"b": 1}, sibling)}
    out = set_at(tree, ("a", "0", "b"), 2)
    assert out == {"a": ({"b": 2}, {"keep": True})}
    assert tree == {"a": ({"b": 1}, {"keep": True})}  # original untouched
    assert isinstance(out, dict)
    assert out["a"][1] is sibling  # untouched branches are shared, not copied


def test_set_at_rejects_missing_path() -> None:
    with pytest.raises(PointerError):
        set_at({"a": 1}, ("b",), 2)
