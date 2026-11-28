"""Area-encoded values: misleading cases, honest cases, edge cases, and fix round-trips."""

from collections.abc import Sequence
from typing import Any, Literal

import pytest

from chartlint.adapters import AdapterError, parse_vega_lite, to_vega_lite
from chartlint.analysis import NotFixable, RuleEngine, discover_rules, run_pipeline
from chartlint.rules import area_encoding
from chartlint.rules.area_encoding import RULE
from chartlint.spec import (
    Axis,
    ChartSpec,
    Dataset,
    Encoding,
    FieldEncoding,
    FieldProvenance,
    FieldType,
    Layer,
    Mark,
    MarkType,
    Severity,
    Size,
    SizeEncoding,
    SourceKind,
    SpecMeta,
    ValueSource,
)
from chartlint.testing import assert_round_trip, fix_one, only_issue

ENGINE = RuleEngine([RULE])
Mapping = Literal["area", "radius", "length"]


def chart(
    sizes: Sequence[float] = (10.0, 20.0, 50.0),
    *,
    mapping: Mapping = "radius",
    size_type: FieldType = FieldType.QUANTITATIVE,
    provenance: dict[str, FieldProvenance] | None = None,
) -> ChartSpec:
    n = len(sizes)
    return ChartSpec(
        data=Dataset(
            columns={
                "gdp": tuple(float(i) for i in range(n)),
                "life": tuple(float(70 + i) for i in range(n)),
                "pop": tuple(sizes),
            }
        ),
        layers=(
            Layer(
                mark=Mark(type=MarkType.POINT),
                encoding=Encoding(
                    x=FieldEncoding(
                        field="gdp", type=FieldType.QUANTITATIVE, axis=Axis(title="GDP")
                    ),
                    y=FieldEncoding(
                        field="life", type=FieldType.QUANTITATIVE, axis=Axis(title="Life")
                    ),
                    size=SizeEncoding(field="pop", type=size_type, mapping=mapping),
                ),
            ),
        ),
        size=Size(width=400, height=300),
        meta=SpecMeta(source=SourceKind.MANUAL, provenance=provenance or {}),
    )


# --- misleading -----------------------------------------------------------------------


def test_radius_mapping_squares_differences() -> None:
    issue = only_issue(ENGINE, chart())
    assert issue.id == "area-encoding:0:size"
    assert issue.strength == pytest.approx(1 - 10 / 50)
    assert issue.severity is Severity.HIGH
    assert issue.title == "Marker radius is proportional to the value, not area"
    assert issue.evidence["true_ratio"] == 5
    assert issue.evidence["apparent_ratio"] == 25
    assert "looks 25× the size of the smallest (10), when it's really 5×" in issue.explanation


def test_length_mapping_is_flagged_too() -> None:
    issue = only_issue(ENGINE, chart(mapping="length"))
    assert issue.title == "Marker side length is proportional to the value, not area"


def test_zero_sized_marks_are_maximal() -> None:
    issue = only_issue(ENGINE, chart((0.0, 5.0, 10.0)))
    assert issue.strength == 1.0
    assert "true_ratio" not in issue.evidence


def test_strength_grows_with_the_spread_of_values() -> None:
    values = [only_issue(ENGINE, chart((lo, 100.0))).strength for lo in (90, 50, 20, 1)]
    assert values == sorted(values)
    assert values[0] == pytest.approx(0.1)


def test_low_confidence_size_lowers_issue_confidence() -> None:
    prov = {"/data/columns/pop": FieldProvenance(source=ValueSource.ESTIMATED, confidence=0.3)}
    assert only_issue(ENGINE, chart(provenance=prov)).confidence == 0.3


# --- honest ---------------------------------------------------------------------------


def test_area_mapping_is_honest(bar_spec: ChartSpec) -> None:
    assert ENGINE.analyze(chart(mapping="area")) == []
    assert ENGINE.analyze(bar_spec) == []


@pytest.mark.parametrize("sizes", [(5.0, 5.0, 5.0), (-1.0, 5.0), (0.0, 0.0)])
def test_equal_or_signed_values_are_skipped(sizes: tuple[float, ...]) -> None:
    assert ENGINE.analyze(chart(sizes)) == []


def test_non_quantitative_size_is_skipped() -> None:
    assert ENGINE.analyze(chart(size_type=FieldType.ORDINAL)) == []


def test_rule_has_no_thresholds() -> None:
    assert RULE.defaults == RULE.settings_type()


def test_check_is_pure() -> None:
    spec = chart()
    before = spec.model_dump()
    first = area_encoding.check(spec, RULE.defaults)
    assert area_encoding.check(spec, RULE.defaults) == first
    assert spec.model_dump() == before


# --- fix ------------------------------------------------------------------------------


def test_fix_switches_to_area() -> None:
    spec = chart()
    fixed, applied = fix_one(ENGINE, spec, only_issue(ENGINE, spec))
    assert applied.description == "Scale marker area, not radius, with the value"
    assert [(c.path, c.before, c.after) for c in applied.changes] == [
        ("/layers/0/encoding/size/mapping", "radius", "area")
    ]
    size = fixed.layers[0].encoding.size
    assert size is not None
    assert size.mapping == "area"


@pytest.mark.parametrize("spec", [chart(), chart(mapping="length"), chart((0.0, 3.0))])
def test_fix_then_reanalyze_is_clean(spec: ChartSpec) -> None:
    assert_round_trip(ENGINE, spec)


def test_fix_refuses_a_stale_issue() -> None:
    issue = only_issue(ENGINE, chart())
    assert isinstance(ENGINE.fix(chart(mapping="area"), issue), NotFixable)


# --- Vega-Lite ------------------------------------------------------------------------


def _bubbles(scale: dict[str, Any] | None) -> dict[str, Any]:
    size: dict[str, Any] = {"field": "pop", "type": "quantitative"}
    if scale is not None:
        size["scale"] = scale
    return {
        "data": {"values": [{"g": 1, "l": 70, "pop": 10}, {"g": 2, "l": 75, "pop": 50}]},
        "mark": "point",
        "encoding": {
            "x": {"field": "g", "type": "quantitative"},
            "y": {"field": "l", "type": "quantitative"},
            "size": size,
        },
    }


def test_vega_lite_pow_2_size_scale_is_radius_mapping() -> None:
    spec = parse_vega_lite(_bubbles({"type": "pow", "exponent": 2, "range": ["10", "500"]})).spec
    size = spec.layers[0].encoding.size
    assert size is not None
    assert size.mapping == "radius"
    assert size.scale.range == ("10", "500")  # the rest of the scale is kept
    assert only_issue(ENGINE, spec).strength == pytest.approx(0.8)


def test_vega_lite_default_size_is_area() -> None:
    for scale in (None, {"type": "pow", "exponent": 1}):
        spec = parse_vega_lite(_bubbles(scale)).spec
        size = spec.layers[0].encoding.size
        assert size is not None
        assert size.mapping == "area"


def test_vega_lite_other_pow_exponents_are_unsupported() -> None:
    with pytest.raises(AdapterError, match="exponents 1 and 2"):
        parse_vega_lite(_bubbles({"type": "pow", "exponent": 3}))


def test_vega_lite_round_trip_renders_both_charts_faithfully() -> None:
    vl = _bubbles({"type": "pow", "exponent": 2})
    parsed = parse_vega_lite(vl).spec
    original: Any = to_vega_lite(parsed)
    assert original["layer"][0]["encoding"]["size"]["scale"] == {"type": "pow", "exponent": 2}
    assert to_vega_lite(parse_vega_lite(original).spec) == original  # idempotent

    report = run_pipeline(parsed, engine=ENGINE)
    assert report.corrected is not None
    corrected: Any = to_vega_lite(report.corrected)
    assert "scale" not in corrected["layer"][0]["encoding"]["size"]
    assert ENGINE.analyze(parse_vega_lite(corrected).spec) == []


def test_rule_is_discovered_automatically() -> None:
    assert RULE in discover_rules()
