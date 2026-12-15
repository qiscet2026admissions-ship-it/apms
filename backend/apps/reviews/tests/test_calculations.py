"""Score arithmetic: exact halves round up, and equal tie-break parts give equal ranks."""

from decimal import Decimal
from types import SimpleNamespace as N

from apps.rankings import services as rankings
from apps.reviews.services import score


class _All(list):
    def all(self):
        return self


def _rubric():
    m1, m2 = N(pk=1), N(pk=2)
    sections = _All(
        [
            N(code="I", kind="INDIVIDUAL", weight_pct=Decimal(25), criteria=_All([m1])),
            N(code="G", kind="GROUP", weight_pct=Decimal(75), criteria=_All([m2])),
        ]
    )
    return N(sections=sections, total_max=Decimal(30))


def test_an_exact_half_rounds_up():
    # 13 × 25% = 3.25 of 30 on a scale of 6 is exactly 0.65, so 0.7 at 1 decimal
    assert score(_rubric(), Decimal(6), {1: 13, 2: 0}, places=1).scaled == Decimal("0.7")


def test_equal_individual_parts_share_a_rank(monkeypatch):
    def parts(scale, marks):
        evaluation = N(rubric=_rubric(), scale_max=Decimal(scale))
        rows = [N(member=N(pk=pk), scaled=Decimal(0), by_section={"I": m}) for pk, m in marks.items()]
        monkeypatch.setattr(rankings, "student_scores", lambda e: rows)
        return rankings._parts(evaluation)

    mentor, reviewer = parts(4, {1: 2, 2: 5}), parts(6, {1: 4, 2: 2})
    rows = [
        N(student=N(pk=pk), batch=None, score=Decimal(5), tie=rankings._round(mentor[pk][1] + reviewer[pk][1], 4))
        for pk in (1, 2)
    ]
    assert [r.rank for r in rankings.dense_rank(rows, use_tie=True)] == [1, 1]


def test_progress_percent_rounds_halves_up():
    from apps.projects.services import summarize_progress

    rows = [N(is_approved=i < 1, is_current=False) for i in range(8)]  # 1 of 8 is 12.5%
    assert summarize_progress(rows)["percent"] == 13


def test_marks_follow_the_form_rule():
    import pytest

    from apps.core.permissions import ActionNotAllowed
    from apps.evaluations.services import _validate_mark

    criterion = N(name="M1", max_marks=10)
    assert _validate_mark(criterion, "07") == 7
    for bad in ("+5", "-1", "4.5", "٣"):
        with pytest.raises(ActionNotAllowed, match="whole numbers from 0"):
            _validate_mark(criterion, bad)


def test_sections_sharing_a_code_are_a_problem():
    from apps.reviews.services import rubric_problems

    class _Rubric:
        evaluator = "COMMON"

        class sections:
            @staticmethod
            def prefetch_related(*a):
                crit = _All([N(pk=1)])
                return [
                    N(code="A", weight_pct=Decimal(50), criteria=crit, max_marks=5),
                    N(code="a", weight_pct=Decimal(50), criteria=crit, max_marks=5),
                ]

    assert any("share the code A" in p for p in rubric_problems(_Rubric()))
