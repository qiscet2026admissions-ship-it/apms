import datetime
from decimal import Decimal

import pytest
from django.urls import reverse

from apps.core.permissions import ActionNotAllowed
from apps.reviews import services
from apps.reviews.models import Review, Rubric
from apps.years import services as years
from apps.years.models import AcademicYear
from conftest import mark_published

D = Decimal


def marks_for(rubric, individual, group):
    """individual/group: lists of marks in criterion order."""
    out = {}
    for section in rubric.sections.all():
        values = individual if section.kind == "INDIVIDUAL" else group
        for c, m in zip(section.criteria.all(), values, strict=True):
            out[c.pk] = m
    return out


@pytest.fixture
def reviews(semester):
    return list(semester.reviews.all())


def test_preset_matches_agreed_scheme(reviews):
    r1, r2, r3 = reviews
    assert [(r.mentor_score_max, r.reviewer_score_max) for r in reviews] == [(4, 6), (4, 6), (0, 80)]
    rubric = r1.rubric_for("MENTOR")
    assert rubric == r1.rubric_for("REVIEWER") and rubric.total_max == 30
    assert services.formula(r1, rubric) == [
        "Total (30) = SUM(M1) × 0.4 + SUM(M2) × 0.6",
        "Mentor score = Total / 30 × 4",
        "Reviewer score = Total / 30 × 6",
        "Each score is rounded half-up to a whole number.",
    ]
    assert services.formula(r3, r3.rubric_for("REVIEWER"))[1:] == [
        "Reviewer score = Total / 30 × 80",
        "Each score is rounded half-up to a whole number.",
    ]


@pytest.mark.parametrize(
    ("individual", "group", "absent", "total", "mentor", "reviewer", "review3"),
    [
        ([5, 10, 10, 5], [5, 10, 10, 5], False, D("30"), D("4"), D("6"), D("80")),  # spreadsheet rows
        ([4, 7, 8, 3], [5, 10, 10, 5], False, D("26.8"), D("3.57"), D("5.36"), D("71.47")),
        ([5, 10, 10, 5], [5, 10, 10, 5], True, D("18"), D("2.4"), D("3.6"), D("48")),  # AB: group part only
    ],
)
def test_scores_follow_the_spreadsheet(reviews, individual, group, absent, total, mentor, reviewer, review3):
    r1, _, r3 = reviews
    rubric = r1.rubric_for("MENTOR")
    m = marks_for(rubric, individual, group)
    assert services.score(rubric, r1.mentor_score_max, m, absent).total == total
    assert services.score(rubric, r1.mentor_score_max, m, absent).scaled == mentor
    assert services.score(rubric, r1.reviewer_score_max, m, absent).scaled == reviewer
    rubric3 = r3.rubric_for("REVIEWER")
    assert (
        services.score(rubric3, r3.reviewer_score_max, marks_for(rubric3, individual, group), absent).scaled == review3
    )


@pytest.mark.parametrize(
    ("individual", "group", "absent", "mentor", "reviewer", "review3"),
    [
        ([4, 7, 8, 3], [5, 10, 10, 5], False, D("4"), D("5"), D("71")),  # 3.57, 5.36, 71.47
        ([5, 10, 10, 5], [5, 10, 10, 5], True, D("2"), D("4"), D("48")),  # AB: 2.4, 3.6, 48
        ([0, 0, 0, 0], [0, 0, 5, 0], False, D("0"), D("1"), D("8")),  # 0.4, 0.6, 8 (3 of 30)
        ([0, 0, 0, 0], [5, 10, 10, 0], False, D("2"), D("3"), D("40")),  # 2.0, 3.0 — 15/30
        ([5, 0, 0, 0], [0, 10, 0, 0], False, D("1"), D("2"), D("21")),  # 1.07, 1.6, 21.33
    ],
)
def test_evaluator_scores_round_half_up_to_whole_by_default(
    reviews, individual, group, absent, mentor, reviewer, review3
):
    """D-06: each evaluator score is rounded half-up to the review's setting (whole numbers by default)."""
    r1, _, r3 = reviews
    assert r1.score_decimals == 0
    rubric = r1.rubric_for("MENTOR")
    m = marks_for(rubric, individual, group)
    assert services.score(rubric, r1.mentor_score_max, m, absent, places=0).scaled == mentor
    assert services.score(rubric, r1.reviewer_score_max, m, absent, places=0).scaled == reviewer
    rubric3 = r3.rubric_for("REVIEWER")
    m3 = marks_for(rubric3, individual, group)
    assert services.score(rubric3, r3.reviewer_score_max, m3, absent, places=0).scaled == review3


def test_half_marks_round_up(reviews):
    """7.5 of 30 × 4 = 1.0 → 1; 11.25 of 30 × 4 = 1.5 → 2 (half-up, never banker's rounding)."""
    r1 = reviews[0]
    rubric = r1.rubric_for("MENTOR")
    m = marks_for(rubric, [0, 0, 0, 0], [5, 10, 0, 0])  # 15 × 0.6 = 9 → 9/30 × 4 = 1.2 → 1
    assert services.score(rubric, r1.mentor_score_max, m, places=0).scaled == D("1")
    m = marks_for(rubric, [5, 10, 10, 0], [5, 0, 0, 0])  # 25 × 0.4 + 5 × 0.6 = 13 → 1.7333 → 2
    assert services.score(rubric, r1.mentor_score_max, m, places=0).scaled == D("2")
    m = marks_for(rubric, [0, 0, 0, 0], [5, 10, 10, 0])  # 25 × 0.6 = 15 → 15/30 × 6 = 3.0
    assert services.score(rubric, D("5"), m, places=0).scaled == D("3")  # 2.5 → 3


def test_any_number_of_sections_and_reviews(head, semester):
    review = services.add_review(head, semester)
    assert review.number == 4 and review.name == "Review 4"
    services.update_settings(
        head,
        review,
        mentor_score_max=D("10"),
        reviewer_score_max=D("0"),
        rubric_mode="COMMON",
        deadline=datetime.date(2026, 11, 20),
        expected_trl=7,
    )
    rubric = review.rubrics.get()
    services.save_section(
        head, rubric, None, code="A", name="Demo", kind="GROUP", weight_pct=D("50"), criteria=[("Works", 10)]
    )
    services.save_section(
        head,
        rubric,
        None,
        code="B",
        name="Report",
        kind="GROUP",
        weight_pct=D("30"),
        criteria=[("Clarity", 5), ("Depth", 5)],
    )
    assert "Part weights total 80%; they must total 100%." in " ".join(services.review_problems(review))
    services.save_section(
        head, rubric, None, code="C", name="Viva", kind="INDIVIDUAL", weight_pct=D("20"), criteria=[("Answers", 20)]
    )
    assert services.review_problems(review) == ["Review 4: Add the documents Batches must upload."]  # BR-146
    services.save_documents(head, review, [("Presentation slides", True)])
    assert services.review_problems(review) == []
    assert rubric.total_max == D("12")  # 10×0.5 + 10×0.3 + 20×0.2
    full = {c.pk: c.max_marks for s in rubric.sections.all() for c in s.criteria.all()}
    assert services.score(rubric, review.mentor_score_max, full).scaled == D("10")
    half_viva = {**full, rubric.sections.get(code="C").criteria.get().pk: 10}
    assert services.score(rubric, review.mentor_score_max, half_viva).scaled == D("8.33")  # (12 - 2) / 12 × 10


def test_switching_to_separate_rubrics_keeps_content(head, reviews):
    r1 = reviews[0]
    services.update_settings(
        head,
        r1,
        mentor_score_max=D("4"),
        reviewer_score_max=D("6"),
        rubric_mode="SEPARATE",
        deadline=None,
        expected_trl=None,
    )
    assert set(r1.rubrics.values_list("evaluator", flat=True)) == {"MENTOR", "REVIEWER"}
    assert r1.rubric_for("MENTOR").total_max == 30 and r1.rubric_for("REVIEWER").total_max == 30
    services.update_settings(
        head,
        r1,
        mentor_score_max=D("0"),
        reviewer_score_max=D("6"),
        rubric_mode="SEPARATE",
        deadline=None,
        expected_trl=None,
    )
    assert list(r1.rubrics.values_list("evaluator", flat=True)) == ["REVIEWER"]


def test_only_the_last_review_can_be_removed(head, reviews):
    with pytest.raises(ActionNotAllowed, match="Remove Review 3 first"):
        services.remove_review(head, reviews[0])
    services.remove_review(head, reviews[2])
    assert Review.objects.count() == 2


def test_rubric_is_fixed_once_published(head, reviews):
    mark_published(reviews[0])
    reviews[0].refresh_from_db()
    with pytest.raises(ActionNotAllowed, match="fixed"):
        services.save_section(
            head, reviews[0].rubrics.get(), None, code="X", name="X", kind="GROUP", weight_pct=D("0"), criteria=[]
        )


def test_mentors_cannot_configure(section, reviews):
    with pytest.raises(ActionNotAllowed):
        services.add_review(section["kumar"], reviews[0].semester)


def test_presets_only_on_empty_semester(head, semester):
    with pytest.raises(ActionNotAllowed, match="already has reviews"):
        services.apply_preset(head, semester, "agreed-2026")


def test_new_year_copies_reviews_without_expected_trl(head, semester, reviews):
    services.update_settings(
        head,
        reviews[0],
        mentor_score_max=D("4"),
        reviewer_score_max=D("6"),
        rubric_mode="COMMON",
        deadline=datetime.date(2026, 9, 5),
        expected_trl=3,
    )
    AcademicYear.objects.update(status="ARCHIVED")
    new = years.create_year(head, 2027, copy=["reviews"])
    copied = new.semesters.get(semester_no=1).reviews.get(number=1)
    assert copied.expected_trl is None
    assert services.deadline_date(copied) == datetime.date(2027, 9, 5)
    assert copied.rubric_for("MENTOR").total_max == 30
    assert new.semesters.get(semester_no=1).reviews.count() == 3


def test_semester_needs_a_review_to_activate(head):
    year = years.create_year(head, 2030)
    assert "Add at least one review." in years.readiness(year.semesters.get(semester_no=1))


def test_pages(client, head, section, reviews):
    client.force_login(head)
    page = client.get(reverse("reviews:list"))
    assert page.status_code == 200 and "Total review marks" in page.content.decode()
    detail = client.get(reverse("reviews:detail", args=[reviews[0].pk]))
    assert "Total (30) = SUM(M1) × 0.4 + SUM(M2) × 0.6" in detail.content.decode()
    rubric = reviews[0].rubrics.get()
    client.post(
        reverse("reviews:detail", args=[reviews[0].pk]),
        {
            "action": "section",
            "rubric": rubric.pk,
            "code": "M3",
            "name": "Viva",
            "kind": "INDIVIDUAL",
            "weight_pct": "0",
            "cr-TOTAL_FORMS": 2,
            "cr-INITIAL_FORMS": 0,
            "cr-0-name": "Q&A",
            "cr-0-max_marks": 5,
            "cr-1-name": "",
            "cr-1-max_marks": "",
        },
    )
    assert rubric.sections.count() == 3
    client.force_login(section["kumar"])
    page = client.get(reverse("reviews:detail", args=[reviews[0].pk])).content.decode()
    assert "Add part" not in page  # Mentors see the rubric read-only
    client.force_login(section["students"][0].user)
    assert client.get(reverse("reviews:list")).status_code == 403


def test_rubric_mode_choice_values():
    assert set(Rubric.Evaluator.values) == {"COMMON", "MENTOR", "REVIEWER"}
