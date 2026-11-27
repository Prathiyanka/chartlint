"""The result of analyzing (and optionally fixing) one chart."""

from __future__ import annotations

import math
from typing import Any, Literal, Self

from pydantic import Field, ModelWrapValidatorHandler, computed_field, model_validator

from chartlint.spec._base import StrictModel
from chartlint.spec.chart import SPEC_VERSION, ChartSpec
from chartlint.spec.edit import Change
from chartlint.spec.issue import Issue
from chartlint.spec.notice import Notice
from chartlint.spec.score import ScoreBreakdown, score_issues


class AppliedFix(StrictModel):
    issue_id: str
    rule_id: str
    description: str = Field(min_length=1)  # e.g. "Start the y-axis at 0"
    changes: tuple[Change, ...] = Field(min_length=1)


class AnalysisReport(StrictModel):
    spec_version: Literal["0.1"] = SPEC_VERSION
    issues: tuple[Issue, ...] = ()
    corrected: ChartSpec | None = None
    fixes: tuple[AppliedFix, ...] = ()
    notices: tuple[Notice, ...] = ()  # e.g. data-sampled, unmodeled layers

    @computed_field  # type: ignore[prop-decorator]
    @property
    def score(self) -> ScoreBreakdown:
        """Derived from ``issues``, so it can't go stale."""
        return score_issues(self.issues)

    @model_validator(mode="wrap")
    @classmethod
    def _accept_only_consistent_score(
        cls, data: Any, handler: ModelWrapValidatorHandler[Self]
    ) -> Self:
        given: Any = None
        if isinstance(data, dict) and "score" in data:
            data = dict(data)
            given = data.pop("score")
        report = handler(data)
        if given is not None:
            claimed = ScoreBreakdown.model_validate(given)
            if not math.isclose(claimed.score, report.score.score, abs_tol=1e-9):
                raise ValueError(
                    f"score {claimed.score} doesn't match the issues "
                    f"({report.score.score}); score is derived, so omit it"
                )
        return report

    @model_validator(mode="after")
    def _check_references(self) -> Self:
        ids = [issue.id for issue in self.issues]
        if len(ids) != len(set(ids)):
            raise ValueError("issue ids must be unique within a report")
        by_id = {issue.id: issue for issue in self.issues}
        fixed: set[str] = set()
        for fix in self.fixes:
            issue = by_id.get(fix.issue_id)
            if issue is None:
                raise ValueError(f"fix refers to unknown issue {fix.issue_id!r}")
            if not issue.fixable:
                raise ValueError(f"issue {fix.issue_id!r} is not fixable but has a fix")
            if fix.rule_id != issue.rule_id:
                raise ValueError(f"fix for {fix.issue_id!r} names a different rule")
            if fix.issue_id in fixed:
                raise ValueError(f"issue {fix.issue_id!r} has more than one fix")
            fixed.add(fix.issue_id)
        if self.fixes and self.corrected is None:
            raise ValueError("a report with fixes must include the corrected spec")
        return self
