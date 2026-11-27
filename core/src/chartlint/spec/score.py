"""The misleadingness score: noisy-OR over issues, with an exact per-issue breakdown.

Each issue has a weight ``w = strength × confidence``. The score is

    score = 1 − Π (1 − wᵢ)

It's bounded in [0, 1], monotonic (adding an issue never lowers it), and independent of
order. Many small issues approach but never exceed 1.

**Attribution.** In log space noisy-OR is additive: ``−ln(1 − score) = Σ −ln(1 − wᵢ)``.
So each issue's ``share`` of the score is proportional to ``−ln(1 − wᵢ)``, and the shares
add up *exactly* to the score. The UI can show "this issue accounts for 41 of the 62 points".
"""

from __future__ import annotations

import math
from collections.abc import Sequence

from pydantic import Field

from chartlint.spec._base import StrictModel
from chartlint.spec.issue import Issue


class ScoreContribution(StrictModel):
    issue_id: str
    weight: float = Field(ge=0, le=1)  # strength × confidence
    share: float = Field(ge=0, le=1)  # portion of the total score; shares add up to it


class ScoreBreakdown(StrictModel):
    score: float = Field(ge=0, le=1)
    contributions: tuple[ScoreContribution, ...] = ()  # largest share first


def score_issues(issues: Sequence[Issue]) -> ScoreBreakdown:
    weights = [(issue.id, issue.strength * issue.confidence) for issue in issues]
    certain = [iid for iid, w in weights if w >= 1.0]

    if certain:
        # A certain, maximal issue makes the score 1. Split the credit evenly among those.
        score = 1.0
        shares = {iid: (1.0 / len(certain) if iid in certain else 0.0) for iid, _ in weights}
    else:
        logs = {iid: -math.log1p(-w) for iid, w in weights}
        total = math.fsum(logs.values())
        score = -math.expm1(-total)  # 1 − e^(−total), accurate for small totals
        shares = {iid: (score * lg / total if total > 0 else 0.0) for iid, lg in logs.items()}

    contributions = sorted(
        (ScoreContribution(issue_id=iid, weight=w, share=shares[iid]) for iid, w in weights),
        key=lambda c: c.share,
        reverse=True,
    )
    return ScoreBreakdown(score=score, contributions=tuple(contributions))
