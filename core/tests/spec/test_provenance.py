import pytest
from pydantic import ValidationError

from chartlint.spec.chart import ChartSpec, SpecMeta
from chartlint.spec.provenance import EXPLICIT_PROVENANCE, FieldProvenance, ValueSource

ESTIMATED = FieldProvenance(source=ValueSource.ESTIMATED, confidence=0.4)


def _with_provenance(spec: ChartSpec, entries: dict[str, FieldProvenance]) -> ChartSpec:
    return spec.model_copy(update={"meta": SpecMeta(source=spec.meta.source, provenance=entries)})


def test_missing_entry_defaults_to_explicit_full_confidence(bar_spec: ChartSpec) -> None:
    ptr = "/layers/0/encoding/y/scale/domain"
    assert bar_spec.provenance_of(ptr) == EXPLICIT_PROVENANCE
    assert bar_spec.confidence_of(ptr) == 1.0


def test_entry_applies_to_descendants(pie_spec: ChartSpec) -> None:
    assert pie_spec.confidence_of("/data/columns/share/0") == 0.8


def test_longest_prefix_wins(pie_spec: ChartSpec) -> None:
    assert pie_spec.confidence_of("/data/columns/share/2") == 0.5
    assert pie_spec.confidence_of("/data/columns/share") == 0.8


def test_unrelated_and_sibling_paths_are_unaffected(pie_spec: ChartSpec) -> None:
    assert pie_spec.confidence_of("/data/columns/party") == 1.0
    assert pie_spec.confidence_of("/data/columns/sharecount") == 1.0


@pytest.mark.parametrize(
    "pointer",
    [
        "/layers/3/encoding",  # layer doesn't exist
        "/layers/0/encoding/y/scale/domian",  # typo
        "/data/columns/sales/99",  # row out of range
    ],
)
def test_dangling_provenance_is_rejected(bar_spec: ChartSpec, pointer: str) -> None:
    with pytest.raises(ValidationError, match="does not resolve"):
        _with_provenance(bar_spec, {pointer: ESTIMATED})


def test_provenance_on_unset_field_is_rejected(bar_spec: ChartSpec) -> None:
    # x has no scale.domain (None). Provenance for an unknown value is meaningless.
    with pytest.raises(ValidationError, match="unset"):
        _with_provenance(bar_spec, {"/layers/0/encoding/x/scale/domain": ESTIMATED})


@pytest.mark.parametrize("pointer", ["", "/meta/source"])
def test_provenance_must_address_chart_content(bar_spec: ChartSpec, pointer: str) -> None:
    with pytest.raises(ValidationError, match="must address chart content"):
        _with_provenance(bar_spec, {pointer: ESTIMATED})


def test_provenance_can_address_passthrough(bar_spec: ChartSpec) -> None:
    spec = bar_spec.model_copy(update={"vl_passthrough": {"background": "#fff"}})
    spec = _with_provenance(spec, {"/vl_passthrough/background": ESTIMATED})
    assert spec.confidence_of("/vl_passthrough/background") == 0.4
