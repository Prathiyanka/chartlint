import itertools
import math

import pytest

from chartlint.spec.issue import Issue
from chartlint.spec.score import score_issues


def issue(iid: str, strength: float, confidence: float = 1.0) -> Issue:
    return Issue(
        id=iid,
        rule_id="rule",
        strength=strength,
        confidence=confidence,
        title="t",
        explanation="e",
    )


def test_no_issues_scores_zero() -> None:
    breakdown = score_issues([])
    assert breakdown.score == 0.0
    assert breakdown.contributions == ()


def test_single_issue_scores_strength_times_confidence() -> None:
    breakdown = score_issues([issue("a", 0.8, confidence=0.5)])
    assert breakdown.score == pytest.approx(0.4)
    assert breakdown.contributions[0].weight == pytest.approx(0.4)
    assert breakdown.contributions[0].share == pytest.approx(0.4)


def test_noisy_or_combination() -> None:
    assert score_issues([issue("a", 0.5), issue("b", 0.5)]).score == pytest.approx(0.75)


def test_many_small_issues_stay_below_one() -> None:
    score = score_issues([issue(str(i), 0.3) for i in range(20)]).score
    assert 0.99 < score < 1.0


def test_adding_an_issue_never_lowers_the_score() -> None:
    base = [issue("a", 0.4), issue("b", 0.2)]
    for extra in (0.0, 0.01, 0.5, 1.0):
        assert score_issues([*base, issue("c", extra)]).score >= score_issues(base).score


def test_order_does_not_matter() -> None:
    items = [issue("a", 0.6), issue("b", 0.3, 0.7), issue("c", 0.9, 0.2)]
    scores = {round(score_issues(list(p)).score, 12) for p in itertools.permutations(items)}
    assert len(scores) == 1


def test_shares_sum_exactly_to_score() -> None:
    items = [issue("a", 0.6), issue("b", 0.3, 0.7), issue("c", 0.05)]
    breakdown = score_issues(items)
    total = math.fsum(c.share for c in breakdown.contributions)
    assert total == pytest.approx(breakdown.score, abs=1e-12)


def test_contributions_are_sorted_by_share() -> None:
    breakdown = score_issues([issue("small", 0.1), issue("big", 0.9), issue("mid", 0.4)])
    assert [c.issue_id for c in breakdown.contributions] == ["big", "mid", "small"]


def test_score_moves_smoothly_with_strength() -> None:
    """The what-if slider relies on this: small strength changes give small score changes."""
    scores = [score_issues([issue("a", s / 100)]).score for s in range(101)]
    steps = [b - a for a, b in itertools.pairwise(scores)]
    assert all(0 < step <= 0.011 for step in steps)


def test_certain_issue_gives_full_score_and_full_credit() -> None:
    breakdown = score_issues([issue("sure", 1.0), issue("other", 0.5)])
    assert breakdown.score == 1.0
    shares = {c.issue_id: c.share for c in breakdown.contributions}
    assert shares == {"sure": 1.0, "other": 0.0}


def test_zero_weight_issues_get_zero_share() -> None:
    breakdown = score_issues([issue("info", 0.0), issue("real", 0.5)])
    shares = {c.issue_id: c.share for c in breakdown.contributions}
    assert shares["info"] == 0.0
    assert shares["real"] == pytest.approx(0.5)
