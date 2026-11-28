"""Truncated y-axis: misleading cases, honest cases, edge cases, and fix round-trips."""

from collections.abc import Sequence

import pytest

from chartlint.analysis import NotFixable, RuleEngine, discover_rules, run_pipeline
from chartlint.rules import truncated_y_axis
from chartlint.rules.truncated_y_axis import RULE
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
    Scale,
    ScaleType,
    Severity,
    Size,
    SourceKind,
    SpecMeta,
    ValueSource,
)
from chartlint.testing import fix_one, only_issue

DOMAIN = "/layers/0/encoding/y/scale/domain"
ENGINE = RuleEngine([RULE])


def chart(
    values: Sequence[float | None],
    domain: tuple[float, float] | None,
    *,
    mark: MarkType = MarkType.BAR,
    scale_type: ScaleType | None = None,
    y_type: FieldType = FieldType.QUANTITATIVE,
    provenance: dict[str, FieldProvenance] | None = None,
) -> ChartSpec:
    cats = tuple(f"c{i}" for i in range(len(values)))
    return ChartSpec(
        data=Dataset(columns={"cat": cats, "v": tuple(values)}),
        layers=(
            Layer(
                mark=Mark(type=mark),
                encoding=Encoding(
                    x=FieldEncoding(field="cat", type=FieldType.ORDINAL),
                    y=FieldEncoding(
                        field="v",
                        type=y_type,
                        scale=Scale(type=scale_type, domain=domain),
                        axis=Axis(title="Value"),
                    ),
                ),
            ),
        ),
        size=Size(width=300, height=300),
        meta=SpecMeta(source=SourceKind.MANUAL, provenance=provenance or {}),
    )


# --- misleading -----------------------------------------------------------------------


def test_classic_truncated_bar_chart() -> None:
    [issue] = ENGINE.analyze(chart([96, 97.5, 99], (95, 100)))
    assert issue.id == "truncated-y-axis:0:y"
    assert issue.strength == pytest.approx(95 / 99)
    assert issue.severity is Severity.HIGH
    assert issue.fixable
    assert issue.evidence["baseline"] == 95
    assert issue.evidence["lie_factor"] == pytest.approx(99 / 4, abs=1e-3)
    assert "about 24.8× larger" in issue.explanation
    kinds = [r.kind for r in issue.regions]
    assert kinds == ["axis", "data_range"]
    hidden = issue.regions[1]
    assert (hidden.start, hidden.end) == (0, 95)  # type: ignore[union-attr]


def test_area_charts_are_checked_too() -> None:
    [issue] = ENGINE.analyze(chart([50, 60, 70], (40, 80), mark=MarkType.AREA))
    assert issue.title == "Area chart y-axis doesn't start at zero"
    assert "Areas are measured" in issue.explanation


def test_all_negative_data_axis_must_reach_zero() -> None:
    [issue] = ENGINE.analyze(chart([-99, -97, -96], (-100, -95)))
    assert issue.strength == pytest.approx(95 / 99)
    assert issue.evidence["baseline"] == -95
    hidden = issue.regions[1]
    assert (hidden.start, hidden.end) == (-95, 0)  # type: ignore[union-attr]


def test_domain_entirely_beyond_data_is_maximal() -> None:
    [issue] = ENGINE.analyze(chart([10, 20], (50, 100)))
    assert issue.strength == 1.0
    assert "lie_factor" not in issue.evidence
    assert "doesn't include 0" in issue.explanation


def test_slight_truncation_is_reported_as_info() -> None:
    [issue] = ENGINE.analyze(chart([60, 80, 100], (5, 100)))
    assert issue.strength == pytest.approx(0.05)
    assert issue.severity is Severity.INFO


def test_each_bar_layer_is_checked() -> None:
    base = chart([96, 98], (95, 100))
    data = Dataset(columns={"cat": ("c0", "c1"), "v": (96.0, 98.0), "w": (50.0, 60.0)})
    second = base.layers[0].model_copy(
        update={
            "encoding": base.layers[0].encoding.model_copy(
                update={
                    "y": FieldEncoding(
                        field="w", type=FieldType.QUANTITATIVE, scale=Scale(domain=(40, 70))
                    )
                }
            )
        }
    )
    spec = base.model_copy(update={"data": data, "layers": (base.layers[0], second)})
    ids = sorted(i.id for i in ENGINE.analyze(spec))
    assert ids == ["truncated-y-axis:0:y", "truncated-y-axis:1:y"]


def test_low_confidence_domain_lowers_issue_confidence() -> None:
    estimated = FieldProvenance(source=ValueSource.ESTIMATED, confidence=0.6)
    [issue] = ENGINE.analyze(chart([96, 99], (95, 100), provenance={DOMAIN: estimated}))
    assert issue.confidence == 0.6
    assert issue.evidence["domain_source"] == "estimated"


def test_low_confidence_data_lowers_issue_confidence() -> None:
    estimated = FieldProvenance(source=ValueSource.ESTIMATED, confidence=0.7)
    [issue] = ENGINE.analyze(chart([96, 99], (95, 100), provenance={"/data/columns/v": estimated}))
    assert issue.confidence == 0.7


def test_nulls_are_ignored() -> None:
    [issue] = ENGINE.analyze(chart([96, None, 99], (95, 100)))
    assert issue.evidence["data_min"] == 96


# --- honest ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("values", "domain", "kwargs"),
    [
        pytest.param([96, 99], (0, 100), {}, id="starts-at-zero"),
        pytest.param([-10, 5, 10], (-10, 10), {}, id="crosses-zero"),
        pytest.param([-99, -96], (-100, 0), {}, id="all-negative-reaching-zero"),
        pytest.param([96, 99], (95, 100), {"mark": MarkType.LINE}, id="line-may-zoom"),
        pytest.param([96, 99], (95, 100), {"mark": MarkType.POINT}, id="points-may-zoom"),
        pytest.param([10, 1000], (10, 1000), {"scale_type": ScaleType.LOG}, id="log-scale"),
        pytest.param([96, 99], None, {}, id="unknown-domain"),
        pytest.param([None, None], (95, 100), {}, id="no-numeric-data"),
    ],
)
def test_honest_charts_have_no_issue(
    values: list[float | None], domain: tuple[float, float] | None, kwargs: dict[str, object]
) -> None:
    assert ENGINE.analyze(chart(values, domain, **kwargs)) == []  # type: ignore[arg-type]


def test_non_quantitative_y_is_skipped() -> None:
    spec = chart([1, 2], (95, 100), y_type=FieldType.ORDINAL)
    assert ENGINE.analyze(spec) == []


def test_pie_charts_are_skipped(pie_spec: ChartSpec) -> None:
    assert ENGINE.analyze(pie_spec) == []


# --- strength behavior ----------------------------------------------------------------


def test_strength_grows_smoothly_with_the_axis_start() -> None:
    strengths = []
    for start in range(0, 100, 5):
        issues = ENGINE.analyze(chart([100, 100], (start, 120)))
        strengths.append(issues[0].strength if issues else 0.0)
    assert strengths == sorted(strengths)
    assert strengths[0] == 0.0
    assert strengths[-1] == pytest.approx(0.95)


def test_check_is_pure(bar_spec: ChartSpec) -> None:
    before = bar_spec.model_dump()
    first = truncated_y_axis.check(bar_spec, RULE.defaults)
    assert truncated_y_axis.check(bar_spec, RULE.defaults) == first
    assert bar_spec.model_dump() == before


# --- fix ------------------------------------------------------------------------------


def _fixed(spec: ChartSpec) -> ChartSpec:
    return fix_one(ENGINE, spec, only_issue(ENGINE, spec))[0]


def test_fix_starts_axis_at_zero_and_keeps_far_end() -> None:
    fixed = _fixed(chart([96, 99], (95, 100)))
    y = fixed.layers[0].encoding.y
    assert y is not None
    assert y.scale.domain == (0, 100)
    assert y.scale.zero is True


def test_fix_extends_a_clipped_far_end_to_the_data() -> None:
    y = _fixed(chart([96, 99], (95, 98))).layers[0].encoding.y
    assert y is not None
    assert y.scale.domain == (0, 99)


def test_fix_for_negative_data() -> None:
    y = _fixed(chart([-99, -96], (-100, -95))).layers[0].encoding.y
    assert y is not None
    assert y.scale.domain == (-100, 0)


def test_fix_keeps_a_descending_domain_descending() -> None:
    """Direction is the inverted-axis rule's business. This fix only moves the baseline."""
    y = _fixed(chart([96, 99], (100, 95))).layers[0].encoding.y
    assert y is not None
    assert y.scale.domain == (100, 0)


def test_fix_records_changes_and_marks_provenance() -> None:
    spec = chart([96, 99], (95, 100))
    fixed, applied = fix_one(ENGINE, spec, only_issue(ENGINE, spec))
    assert applied.description == "Start the y-axis at 0"
    assert [(c.path, c.before, c.after) for c in applied.changes] == [
        (DOMAIN, [95.0, 100.0], [0.0, 100.0]),
        ("/layers/0/encoding/y/scale/zero", None, True),
    ]
    assert fixed.provenance_of(DOMAIN).source is ValueSource.FIXED


@pytest.mark.parametrize(
    ("values", "domain", "mark"),
    [
        ([96, 97.5, 99], (95, 100), MarkType.BAR),
        ([-99, -96], (-100, -95), MarkType.BAR),
        ([10, 20], (50, 100), MarkType.BAR),
        ([50, 70], (40, 80), MarkType.AREA),
    ],
)
def test_fix_then_reanalyze_is_clean(
    values: list[float], domain: tuple[float, float], mark: MarkType
) -> None:
    report = run_pipeline(chart(values, domain, mark=mark), engine=ENGINE)
    assert len(report.fixes) == 1
    assert report.corrected is not None
    assert ENGINE.analyze(report.corrected) == []


def test_honest_chart_passes_through_the_pipeline_unchanged() -> None:
    report = run_pipeline(chart([96, 99], (0, 100)), engine=ENGINE)
    assert report.issues == ()
    assert report.corrected is None


def test_fix_refuses_a_stale_or_bogus_issue() -> None:
    spec = chart([96, 99], (95, 100))
    [issue] = ENGINE.analyze(spec)
    bogus = issue.model_copy(update={"evidence": {"layer": 7}})
    assert isinstance(ENGINE.fix(spec, bogus), NotFixable)
    honest = chart([96, 99], (0, 100))
    assert isinstance(ENGINE.fix(honest, issue), NotFixable)  # nothing to change any more


def test_rule_is_discovered_automatically() -> None:
    assert RULE in discover_rules()
