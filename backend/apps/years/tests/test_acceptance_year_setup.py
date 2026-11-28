"""Acceptance: the Head's first three tasks, driven through the pages.

1. Create the academic year (a Draft with Semester I and II).
2. Set up Semester I: milestones, ranking weights, final submission, TRL levels, reviews.
3. Activate the year, which also activates Semester I.
"""

import pytest
from django.urls import reverse

from apps.core import roles
from apps.reviews.models import Review
from apps.years.models import AcademicYear, SemesterProject

MILESTONES = [("Problem Selection", "2026-08-10"), ("System Design", "2026-09-07"), ("Prototype", "2026-10-05")]


@pytest.fixture
def as_head(client, head):
    client.force_login(head)
    return client


def _text(response):
    return response.content.decode()


def _create(client, start_year, copy=()):
    return client.post(reverse("years:list"), {"start_year": start_year, "copy": list(copy)}, follow=True)


def _tab(semester, tab):
    return reverse("years:semester", args=[semester.pk, tab])


def _milestones(client, semester, rows):
    data = {"m-TOTAL_FORMS": len(rows), "m-INITIAL_FORMS": 0}
    for i, (name, deadline) in enumerate(rows):
        data[f"m-{i}-name"], data[f"m-{i}-deadline"] = name, deadline
    return client.post(_tab(semester, "milestones"), data, follow=True)


def _submission(client, semester, deadline, items):
    data = {"deadline": deadline, "c-TOTAL_FORMS": len(items), "c-INITIAL_FORMS": 0}
    for i, name in enumerate(items):
        data[f"c-{i}-item_name"], data[f"c-{i}-required"] = name, "on"
    return client.post(_tab(semester, "submission"), data, follow=True)


def _ranking(client, semester, review, trl, milestone):
    return client.post(
        _tab(semester, "ranking"),
        {"review_weight": review, "trl_weight": trl, "milestone_weight": milestone},
        follow=True,
    )


def _trl(client, semester, descriptions):
    data = {"t-TOTAL_FORMS": 9, "t-INITIAL_FORMS": 9}
    for i, text in enumerate(descriptions):
        data[f"t-{i}-description"], data[f"t-{i}-expected_evidence"] = text, ""
    return client.post(_tab(semester, "trl"), data, follow=True)


def _reviews(client, semester, **data):
    return client.post(f"{reverse('reviews:list')}?semester={semester.pk}", data, follow=True)


def _activate(client, year):
    return client.post(reverse("years:activate", args=[year.pk]), follow=True)


def _set_up(client, semester):
    """Every Semester I task, through the pages."""
    _milestones(client, semester, MILESTONES)
    _submission(client, semester, "2026-11-30", ["Final Report", "Source Code"])
    _ranking(client, semester, 60, 20, 20)
    _reviews(client, semester, action="preset", preset="agreed-2026")


# ------------------------------------------------------------ 1. create the year


def test_head_creates_a_draft_year_with_two_semesters(as_head):
    page = _text(_create(as_head, 2026))
    year = AcademicYear.objects.get()
    assert "Academic year 2026–27 created as a Draft." in page
    assert (year.name, year.status, year.start_year, year.end_year) == ("2026–27", "DRAFT", 2026, 2027)
    assert list(year.semesters.values_list("semester_no", "status")) == [(1, "CONFIGURATION"), (2, "CONFIGURATION")]
    assert year.trl_levels.exclude(description="").count() == 9  # filled with defaults
    assert "Discard Draft" in page
    assert "Start Semester I" in page and "Start Semester II" in page


def test_only_one_draft_and_years_move_forward(as_head):
    _create(as_head, 2026)
    assert "Create Draft" not in _text(as_head.get(reverse("years:list")))
    assert "Draft 2026–27 already exists" in _text(_create(as_head, 2027))
    assert AcademicYear.objects.count() == 1


def test_a_new_year_must_start_after_the_latest(as_head, head):
    _create(as_head, 2026)
    year = AcademicYear.objects.get()
    _set_up(as_head, year.semesters.get(semester_no=1))
    _activate(as_head, year)
    assert "must start after 2026–27" in _text(_create(as_head, 2025))
    assert AcademicYear.objects.count() == 1


def test_mentor_cannot_create_or_see_a_draft(client, as_head, make_user):
    _create(as_head, 2026)
    year = AcademicYear.objects.get()
    mentor = make_user("EMP1088", roles=[roles.MENTOR])
    client.force_login(mentor)
    assert "2026–27" not in _text(client.get(reverse("years:list")))
    assert client.get(reverse("years:detail", args=[year.pk])).status_code == 404
    client.post(reverse("years:list"), {"start_year": 2027})
    assert AcademicYear.objects.count() == 1


def test_head_discards_a_draft_and_can_recreate_it(as_head):
    _create(as_head, 2026)
    year = AcademicYear.objects.get()
    _set_up(as_head, year.semesters.get(semester_no=1))
    page = _text(as_head.post(reverse("years:action", args=[year.pk]), {"action": "discard"}, follow=True))
    assert "Draft 2026–27 discarded." in page
    assert not AcademicYear.objects.exists() and not Review.objects.exists()
    _create(as_head, 2026)
    assert AcademicYear.objects.get().status == "DRAFT"


def test_new_year_copies_chosen_settings_from_the_previous_year(as_head):
    _create(as_head, 2026)
    old = AcademicYear.objects.get()
    old_sem = old.semesters.get(semester_no=1)
    _set_up(as_head, old_sem)
    _trl(as_head, old_sem, [f"Custom level {n}" for n in range(1, 10)])
    _activate(as_head, old)

    form = _text(as_head.get(reverse("years:list")))
    for label in ("Milestones", "Final submission checklist", "Ranking weights", "TRL descriptions", "Reviews"):
        assert label in form
    _create(as_head, 2027, copy=["milestones", "checklist", "ranking", "trl", "reviews"])
    new = AcademicYear.objects.get(start_year=2027)
    sem = new.semesters.get(semester_no=1)
    assert list(sem.milestones.values_list("name", flat=True)) == [m[0] for m in MILESTONES]
    assert sem.milestones.first().default_deadline.year == 2027  # dates move forward a year
    assert sem.checklist_items.count() == 2
    assert sem.ranking.review_weight == 60
    assert new.trl_levels.get(level=1).description == "Custom level 1"
    assert sem.reviews.count() == 3


def test_new_year_copies_nothing_unless_chosen(as_head):
    _create(as_head, 2026)
    old = AcademicYear.objects.get()
    _set_up(as_head, old.semesters.get(semester_no=1))
    _activate(as_head, old)
    _create(as_head, 2027)
    sem = AcademicYear.objects.get(start_year=2027).semesters.get(semester_no=1)
    assert not sem.milestones.exists() and not sem.checklist_items.exists() and not sem.reviews.exists()
    assert not hasattr(sem, "ranking")


# ------------------------------------------------------- 2. set up Semester I


@pytest.fixture
def draft(as_head):
    _create(as_head, 2026)
    return AcademicYear.objects.get().semesters.get(semester_no=1)


def test_semester_setup_opens_the_draft_semester_one(as_head, draft):
    assert as_head.get(reverse("years:semester_setup")).url == _tab(draft, "milestones")


def test_semester_setup_without_a_year_asks_to_create_one(as_head):
    assert as_head.get(reverse("years:semester_setup")).url == reverse("years:list")


def test_fresh_semester_lists_everything_missing(as_head, draft):
    page = _text(as_head.get(_tab(draft, "milestones")))
    for problem in (
        "Add at least one milestone.",
        "Set the ranking weights.",
        "Set the final submission deadline.",
        "Add at least one final submission checklist item.",
        "Add at least one review.",
    ):
        assert problem in page
    assert "Describe all nine TRL levels." not in page


def test_milestones_from_template_saved_in_order(as_head, draft):
    assert "Literature Survey" in _text(as_head.get(_tab(draft, "milestones") + "?template=1"))
    page = _text(_milestones(as_head, draft, MILESTONES))
    assert "Milestones saved." in page
    assert list(draft.milestones.values_list("sequence_no", "name")) == [
        (1, "Problem Selection"),
        (2, "System Design"),
        (3, "Prototype"),
    ]
    assert "Add at least one milestone." not in page


def test_milestones_due_out_of_order_block_activation(as_head, draft):
    page = _text(_milestones(as_head, draft, [("Design", "2026-09-07"), ("Problem Selection", "2026-08-10")]))
    assert "M2 is due before M1." in page


def test_milestone_row_needs_a_name_and_deadline(as_head, draft):
    page = _text(_milestones(as_head, draft, [("Problem Selection", "")]))
    assert "This field is required." in page
    assert not draft.milestones.exists()


def test_milestone_can_be_deleted(as_head, draft):
    _milestones(as_head, draft, MILESTONES)
    ids = list(draft.milestones.order_by("sequence_no").values_list("pk", flat=True))
    data = {"m-TOTAL_FORMS": 3, "m-INITIAL_FORMS": 3}
    for i, (pk, (name, deadline)) in enumerate(zip(ids, MILESTONES, strict=True)):
        data.update({f"m-{i}-id": pk, f"m-{i}-name": name, f"m-{i}-deadline": deadline})
    data["m-2-DELETE"] = "on"
    as_head.post(_tab(draft, "milestones"), data)
    assert list(draft.milestones.values_list("name", flat=True)) == ["Problem Selection", "System Design"]


def test_ranking_weights_must_total_100(as_head, draft):
    assert "Weights must total 100% (now 110%)." in _text(_ranking(as_head, draft, 70, 20, 20))
    assert not SemesterProject.objects.filter(pk=draft.pk, ranking__isnull=False).exists()
    assert "Ranking settings saved." in _text(_ranking(as_head, draft, 60, 20, 20))
    draft.refresh_from_db()
    assert (draft.ranking.review_weight, draft.ranking.trl_weight, draft.ranking.milestone_weight) == (60, 20, 20)


def test_final_submission_deadline_and_checklist(as_head, draft):
    page = _text(_submission(as_head, draft, "2026-11-30", ["Final Report", "Source Code"]))
    assert "Final submission settings saved." in page
    draft.refresh_from_db()
    assert draft.final_submission_deadline.date().isoformat() == "2026-11-30"
    assert list(draft.checklist_items.values_list("item_name", flat=True)) == ["Final Report", "Source Code"]


def test_final_submission_without_deadline_or_items_stays_missing(as_head, draft):
    page = _text(_submission(as_head, draft, "", []))
    assert "Set the final submission deadline." in page
    assert "Add at least one final submission checklist item." in page


def test_trl_levels_all_nine_must_be_described(as_head, draft):
    blank = _trl(as_head, draft, ["Basic principles"] + [""] * 8)
    assert "This field is required." in _text(blank)
    assert "TRL descriptions saved." in _text(_trl(as_head, draft, [f"Level {n} text" for n in range(1, 10)]))
    assert draft.academic_year.trl_levels.get(level=9).description == "Level 9 text"


def test_reviews_from_preset_once_only(as_head, draft):
    page = _text(_reviews(as_head, draft, action="preset", preset="agreed-2026"))
    assert "Reviews created from the preset." in page
    assert list(draft.reviews.values_list("number", flat=True)) == [1, 2, 3]
    again = _text(_reviews(as_head, draft, action="preset", preset="agreed-2026"))
    assert "already has reviews" in again
    assert draft.reviews.count() == 3


def test_reviews_added_one_at_a_time_and_removed_last_first(as_head, draft):
    _reviews(as_head, draft, action="add")
    _reviews(as_head, draft, action="add")
    first, second = draft.reviews.order_by("number")
    assert (first.name, second.name) == ("Review 1", "Review 2")
    assert "Remove Review 2 first" in _text(_reviews(as_head, draft, action="remove", review=first.pk))
    assert "Review 2 removed." in _text(_reviews(as_head, draft, action="remove", review=second.pk))
    assert list(draft.reviews.values_list("number", flat=True)) == [1]


def test_complete_setup_leaves_nothing_missing(as_head, draft):
    _set_up(as_head, draft)
    page = _text(as_head.get(_tab(draft, "milestones")))
    for problem in ("Add at least one", "Set the", "Describe all nine"):
        assert problem not in page
    year_page = _text(as_head.get(reverse("years:detail", args=[draft.academic_year_id])))
    assert 'id="activate-semester-1">' in year_page
    assert 'id="activate-semester-2" disabled' in year_page


def test_mentor_cannot_change_semester_setup(client, draft, make_user):
    client.force_login(make_user("EMP1088", roles=[roles.MENTOR]))
    response = _ranking(client, draft, 60, 20, 20)
    assert response.status_code in (403, 404)
    assert not SemesterProject.objects.filter(pk=draft.pk, ranking__isnull=False).exists()


# ---------------------------------------------------------- 3. activate the year


def test_activation_refused_until_semester_one_is_ready(as_head, draft):
    year = draft.academic_year
    page = _text(_activate(as_head, year))
    assert "Semester I is not ready" in page
    year.refresh_from_db()
    assert year.status == "DRAFT"
    _milestones(as_head, draft, MILESTONES)
    _ranking(as_head, draft, 60, 20, 20)
    _activate(as_head, year)
    year.refresh_from_db()
    assert year.status == "DRAFT"  # final submission and reviews still missing


def test_activation_makes_year_and_semester_one_active(as_head, draft):
    _set_up(as_head, draft)
    year = draft.academic_year
    page = _text(_activate(as_head, year))
    assert "2026–27 and its Semester I are now active." in page
    year.refresh_from_db()
    assert year.status == "ACTIVE" and year.activated_at
    assert dict(year.semesters.values_list("semester_no", "status")) == {1: "ACTIVE", 2: "CONFIGURATION"}
    assert "Discard Draft" not in _text(as_head.get(reverse("years:detail", args=[year.pk])))
    assert as_head.get(reverse("years:semester_setup")).url == _tab(draft, "milestones")


def test_activating_twice_or_a_second_year_is_refused(as_head, draft):
    _set_up(as_head, draft)
    first = draft.academic_year
    _activate(as_head, first)
    _activate(as_head, first)  # second click changes nothing
    first.refresh_from_db()
    assert first.status == "ACTIVE"
    _create(as_head, 2027, copy=["milestones", "checklist", "ranking", "trl", "reviews"])
    second = AcademicYear.objects.get(start_year=2027)
    assert "Archive 2026–27 before activating 2027–28." in _text(_activate(as_head, second))
    second.refresh_from_db()
    assert second.status == "DRAFT"


def test_mentor_cannot_activate(client, as_head, draft, make_user):
    _set_up(as_head, draft)
    client.force_login(make_user("EMP1088", roles=[roles.MENTOR]))
    response = client.post(reverse("years:activate", args=[draft.academic_year_id]))
    assert response.status_code in (403, 404)
    assert AcademicYear.objects.get().status == "DRAFT"


def test_setup_stays_editable_after_activation(as_head, draft):
    _set_up(as_head, draft)
    _activate(as_head, draft.academic_year)
    assert "Ranking settings saved." in _text(_ranking(as_head, draft, 50, 30, 20))
    draft.refresh_from_db()
    assert draft.ranking.review_weight == 50
