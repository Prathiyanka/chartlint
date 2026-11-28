import pytest
from pydantic import ValidationError

from chartlint.spec.chart import ChartSpec, Mark, MarkType
from chartlint.spec.data import Dataset
from chartlint.spec.edit import replace_at, replace_many
from chartlint.spec.pointer import PointerError, resolve_pointer
from chartlint.spec.provenance import FieldProvenance, ValueSource

FIXED = FieldProvenance(source=ValueSource.FIXED)
DOMAIN = "/layers/0/encoding/y/scale/domain"


def assert_no_dangling_provenance(spec: ChartSpec) -> None:
    """Independent of the model validator: every entry must point at a real, set value."""
    for pointer in spec.meta.provenance:
        assert resolve_pointer(spec, pointer) is not None, f"dangling provenance: {pointer}"


# --- basic behavior -------------------------------------------------------------------


def test_replace_sets_value_and_records_change(bar_spec: ChartSpec) -> None:
    fixed, change = replace_at(bar_spec, DOMAIN, (0.0, 100.0))
    y = fixed.layers[0].encoding.y
    assert y is not None
    assert y.scale.domain == (0.0, 100.0)
    assert change.model_dump() == {"path": DOMAIN, "before": [95.0, 100.0], "after": [0.0, 100.0]}


def test_original_is_untouched(bar_spec: ChartSpec) -> None:
    snapshot = bar_spec.model_dump()
    replace_at(bar_spec, DOMAIN, (0.0, 100.0))
    assert bar_spec.model_dump() == snapshot


def test_changed_path_is_marked_fixed(bar_spec: ChartSpec) -> None:
    fixed, _ = replace_at(bar_spec, DOMAIN, (0.0, 100.0))
    assert fixed.meta.provenance == {DOMAIN: FIXED}
    assert fixed.provenance_of(DOMAIN).source is ValueSource.FIXED


def test_custom_source_for_what_if_edits(bar_spec: ChartSpec) -> None:
    edited, _ = replace_at(bar_spec, DOMAIN, (50.0, 100.0), source=ValueSource.EXPLICIT)
    assert edited.provenance_of(DOMAIN).source is ValueSource.EXPLICIT


def test_noop_returns_same_spec(bar_spec: ChartSpec) -> None:
    same, change = replace_at(bar_spec, DOMAIN, (95.0, 100.0))
    assert same is bar_spec
    assert change.before == change.after


def test_replace_with_model_value(bar_spec: ChartSpec) -> None:
    fixed, change = replace_at(bar_spec, "/layers/0/mark", Mark(type=MarkType.LINE))
    assert fixed.layers[0].mark.type is MarkType.LINE
    assert isinstance(change.after, dict)
    assert change.after["type"] == "line"


# --- validation on every change -------------------------------------------------------


def test_invalid_result_raises(bar_spec: ChartSpec) -> None:
    with pytest.raises(ValidationError, match="requires channels"):
        replace_at(bar_spec, "/layers/0/mark/type", "arc")


def test_unsetting_required_field_raises(bar_spec: ChartSpec) -> None:
    with pytest.raises(ValidationError):
        replace_at(bar_spec, "/layers/0/encoding/y", None)


def test_missing_path_raises(bar_spec: ChartSpec) -> None:
    with pytest.raises(PointerError):
        replace_at(bar_spec, "/layers/0/encoding/y/scale/domian", 1)


@pytest.mark.parametrize("pointer", ["", "/meta", "/meta/provenance", "/spec_version"])
def test_meta_is_not_editable(bar_spec: ChartSpec, pointer: str) -> None:
    with pytest.raises(ValueError, match="not an editable"):
        replace_at(bar_spec, pointer, None)


# --- provenance maintenance -----------------------------------------------------------


def test_entry_for_changed_field_is_replaced(dual_axis_spec: ChartSpec) -> None:
    ptr = "/layers/1/encoding/y/scale/domain"
    assert dual_axis_spec.provenance_of(ptr).source is ValueSource.INFERRED
    fixed, _ = replace_at(dual_axis_spec, ptr, (0.0, 110.0))
    assert fixed.meta.provenance == {ptr: FIXED}


def test_entries_under_changed_subtree_are_dropped(pie_spec: ChartSpec) -> None:
    # Both '/data/columns/share' and '/data/columns/share/2' describe the old values.
    fixed, _ = replace_at(pie_spec, "/data/columns/share", (40.0, 35.0, 25.0))
    assert fixed.meta.provenance == {"/data/columns/share": FIXED}


def test_ancestor_entries_survive_a_descendant_change(pie_spec: ChartSpec) -> None:
    fixed, _ = replace_at(pie_spec, "/data/columns/share/0", 35.0)
    assert fixed.provenance_of("/data/columns/share/1").confidence == 0.8  # still estimated
    assert fixed.provenance_of("/data/columns/share/0").source is ValueSource.FIXED
    assert fixed.provenance_of("/data/columns/share/2").confidence == 0.5


def test_unsetting_a_field_removes_its_entry(dual_axis_spec: ChartSpec) -> None:
    ptr = "/layers/1/encoding/y/scale/domain"
    fixed, change = replace_at(dual_axis_spec, ptr, None)
    assert fixed.meta.provenance == {}
    assert change.after is None


def test_removing_a_layer_drops_its_provenance(dual_axis_spec: ChartSpec) -> None:
    # Collapsing a dual-axis chart to one layer must not leave '/layers/1/...' behind.
    single = (dual_axis_spec.layers[0],)
    fixed, _ = replace_at(dual_axis_spec, "/resolve/y", "shared")
    fixed, _ = replace_at(fixed, "/layers", single)
    assert len(fixed.layers) == 1
    assert "/layers/1/encoding/y/scale/domain" not in fixed.meta.provenance
    assert_no_dangling_provenance(fixed)


@pytest.mark.parametrize(
    ("pointer", "value"),
    [
        ("/layers/0/encoding/y/scale/domain", (0.0, 120.0)),
        ("/layers/1/encoding/y/scale/domain", None),
        ("/layers/1/encoding/y/scale", {"domain": None}),
        ("/resolve/y", "shared"),
    ],
)
def test_fixed_specs_never_have_dangling_provenance(
    dual_axis_spec: ChartSpec, pointer: str, value: object
) -> None:
    fixed, _ = replace_at(dual_axis_spec, pointer, value)
    assert_no_dangling_provenance(fixed)


def test_dropping_a_dual_axis_layers_y_is_rejected(dual_axis_spec: ChartSpec) -> None:
    # A line layer can't lose y; the required-channel check rejects it first.
    with pytest.raises(ValidationError, match=r"line mark requires channels \['y'\]"):
        replace_at(dual_axis_spec, "/layers/1/encoding/y", None)


# --- replace_many ---------------------------------------------------------------------


def test_replace_many_validates_only_the_result(bar_spec: ChartSpec) -> None:
    y = bar_spec.layers[0].encoding.y
    x = bar_spec.layers[0].encoding.x
    assert x is not None
    assert y is not None
    renamed = bar_spec.layers[0].model_copy(
        update={
            "encoding": bar_spec.layers[0].encoding.model_copy(
                update={"y": y.model_copy(update={"field": "value"})}
            )
        }
    )
    data = Dataset(columns={x.field: bar_spec.data.columns[x.field], "value": (1.0, 2.0, 3.0)})
    with pytest.raises(ValidationError):  # either edit alone breaks the field reference
        replace_at(bar_spec, "/data", data)
    edited, changes = replace_many(bar_spec, {"/data": data, "/layers": (renamed,)})
    assert [c.path for c in changes] == ["/data", "/layers"]
    assert edited.provenance_of("/data/columns/value") == FIXED
    assert edited.provenance_of("/layers/0/encoding/y/field") == FIXED
    assert_no_dangling_provenance(edited)


def test_replace_many_rejects_overlapping_pointers(bar_spec: ChartSpec) -> None:
    with pytest.raises(ValueError, match="overlap"):
        replace_many(bar_spec, {"/layers/0": bar_spec.layers[0], DOMAIN: (0.0, 1.0)})


def test_replace_many_no_op_keeps_the_spec(bar_spec: ChartSpec) -> None:
    edited, changes = replace_many(bar_spec, {DOMAIN: (95.0, 100.0)})
    assert edited is bar_spec
    assert changes[0].before == changes[0].after
