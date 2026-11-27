from typing import Any

import pytest
from pydantic import ValidationError

from chartlint.spec.chart import ChartSpec
from chartlint.spec.data import Dataset
from chartlint.spec.edit import replace_at
from chartlint.spec.issue import Issue
from chartlint.spec.report import AnalysisReport, AppliedFix

DOMAIN = "/layers/0/encoding/y/scale/domain"


def make_issue(iid: str = "truncated-y-axis:0:y", **overrides: Any) -> Issue:
    fields: dict[str, Any] = {
        "id": iid,
        "rule_id": "truncated-y-axis",
        "strength": 0.8,
        "title": "Truncated axis",
        "explanation": "Bars start at 95.",
        "fixable": True,
    }
    return Issue(**(fields | overrides))


@pytest.fixture
def fixed_report(bar_spec: ChartSpec) -> AnalysisReport:
    corrected, change = replace_at(bar_spec, DOMAIN, (0.0, 100.0))
    fix = AppliedFix(
        issue_id="truncated-y-axis:0:y",
        rule_id="truncated-y-axis",
        description="Start the y-axis at 0",
        changes=(change,),
    )
    return AnalysisReport(issues=(make_issue(),), corrected=corrected, fixes=(fix,))


def test_report_round_trips(fixed_report: AnalysisReport) -> None:
    again = AnalysisReport.model_validate_json(fixed_report.model_dump_json())
    assert again == fixed_report


def test_score_is_derived_and_serialized(fixed_report: AnalysisReport) -> None:
    dumped = fixed_report.model_dump(mode="json")
    assert dumped["score"]["score"] == pytest.approx(0.8)
    assert dumped["score"]["contributions"][0]["issue_id"] == "truncated-y-axis:0:y"
    assert dumped["issues"][0]["severity"] == "high"


def test_stale_score_is_rejected(fixed_report: AnalysisReport) -> None:
    payload = fixed_report.model_dump(mode="json")
    payload["score"]["score"] = 0.1
    with pytest.raises(ValidationError, match="score is derived"):
        AnalysisReport.model_validate(payload)


def test_empty_report() -> None:
    report = AnalysisReport()
    assert report.score.score == 0.0


def test_duplicate_issue_ids_rejected() -> None:
    with pytest.raises(ValidationError, match="unique"):
        AnalysisReport(issues=(make_issue("a"), make_issue("a")))


def _fix(issue_id: str, rule_id: str = "truncated-y-axis") -> AppliedFix:
    from chartlint.spec.edit import Change

    return AppliedFix(
        issue_id=issue_id,
        rule_id=rule_id,
        description="d",
        changes=(Change(path=DOMAIN, before=[95, 100], after=[0, 100]),),
    )


@pytest.mark.parametrize(
    ("issues", "fixes", "message"),
    [
        ((make_issue("a"),), (_fix("missing"),), "unknown issue"),
        ((make_issue("a", fixable=False),), (_fix("a"),), "not fixable"),
        ((make_issue("a"),), (_fix("a", rule_id="other"),), "different rule"),
        ((make_issue("a"),), (_fix("a"), _fix("a")), "more than one fix"),
    ],
)
def test_fix_references_are_checked(
    bar_spec: ChartSpec,
    issues: tuple[Issue, ...],
    fixes: tuple[AppliedFix, ...],
    message: str,
) -> None:
    with pytest.raises(ValidationError, match=message):
        AnalysisReport(issues=issues, fixes=fixes, corrected=bar_spec)


def test_fixes_require_corrected_spec() -> None:
    with pytest.raises(ValidationError, match="corrected spec"):
        AnalysisReport(issues=(make_issue("a"),), fixes=(_fix("a"),))


def test_fix_needs_at_least_one_change() -> None:
    with pytest.raises(ValidationError):
        AppliedFix(issue_id="a", rule_id="r", description="d", changes=())


def test_sampling_notice_travels_in_report() -> None:
    notice = Dataset.from_columns({"x": list(range(6000))}).sampling_notice()
    assert notice is not None
    report = AnalysisReport(notices=(notice,))
    dumped = report.model_dump(mode="json")
    assert dumped["notices"][0]["code"] == "data-sampled"
