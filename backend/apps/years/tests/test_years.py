import datetime

import pytest
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from apps.core import roles
from apps.core.permissions import ActionNotAllowed
from apps.reviews import services as reviews
from apps.years import services
from apps.years.models import AcademicYear, RankingConfiguration, SemesterProject

D = datetime.date


@pytest.fixture
def head(make_user):
    return make_user("EMP1021", roles=[roles.HEAD])


def configure(head, semester):
    start = D(2026, 8, 10)
    services.replace_milestones(head, semester, [("Problem Selection", start, ""), ("Design", D(2026, 9, 10), "")])
    services.save_final_submission(head, semester, D(2026, 11, 30), [("Final Report", True)])
    services.set_ranking_weights(head, semester, 60, 20, 20)
    reviews.add_review(head, semester)


def test_create_year_makes_draft_with_two_semesters_and_trl(head):
    year = services.create_year(head, 2026)
    assert (year.name, year.status, year.end_year) == ("2026–27", "DRAFT", 2027)
    assert [s.semester_no for s in year.semesters.all()] == [1, 2]
    assert year.trl_levels.count() == 9 and year.trl_levels.get(level=1).description == "Basic principles observed"


def test_one_draft_at_a_time_and_years_move_forward(head):
    services.create_year(head, 2026)
    with pytest.raises(ActionNotAllowed, match="Draft 2026–27 already exists"):
        services.create_year(head, 2027)
    AcademicYear.objects.update(status="ARCHIVED")
    with pytest.raises(ActionNotAllowed, match="must start after 2026–27"):
        services.create_year(head, 2025)


def test_readiness_lists_what_is_missing(head):
    sem = services.create_year(head, 2026).semesters.get(semester_no=1)
    assert services.readiness(sem) == [
        "Add at least one milestone.",
        "Set the ranking weights.",
        "Set the final submission deadline.",
        "Add at least one final submission checklist item.",
        "Add at least one review.",
    ]
    services.replace_milestones(head, sem, [("A", D(2026, 9, 1), ""), ("B", D(2026, 8, 1), "")])
    assert "M2 is due before M1." in services.readiness(sem)


def test_activation_needs_readiness_and_no_other_active_year(head):
    year = services.create_year(head, 2026)
    with pytest.raises(ActionNotAllowed, match="Semester I is not ready"):
        services.activate_year(head, year)
    configure(head, year.semesters.get(semester_no=1))
    services.activate_year(head, year)
    year.refresh_from_db()
    sem1, sem2 = year.semesters.all()
    assert (year.status, sem1.status, sem2.status) == ("ACTIVE", "ACTIVE", "CONFIGURATION")

    nxt = services.create_year(head, 2027, copy=services.COPY_OPTIONS)
    with pytest.raises(ActionNotAllowed, match="Archive 2026–27 before activating 2027–28"):
        services.activate_year(head, nxt)


def test_start_in_semester_two_checks_its_settings_and_leaves_semester_one_read_only(client, head):
    year = services.create_year(head, 2026)
    one, two = year.semesters.all()
    page_url = reverse("years:detail", args=[year.pk])
    activate_url = reverse("years:activate", args=[year.pk])
    client.force_login(head)

    response = client.post(activate_url, {"semester_no": 2}, follow=True)
    assert "Semester II is not ready" in response.content.decode()
    year.refresh_from_db()
    assert year.status == AcademicYear.Status.DRAFT

    configure(head, two)
    page = client.get(page_url).content.decode()
    assert 'id="activate-semester-1" disabled' in page
    assert 'id="activate-semester-2">' in page
    response = client.post(activate_url, {"semester_no": 2}, follow=True)
    assert "2026–27 and its Semester II are now active." in response.content.decode()
    assert "Tracking began in Semester II." in response.content.decode()
    year.refresh_from_db()
    one.refresh_from_db()
    two.refresh_from_db()
    assert year.status == AcademicYear.Status.ACTIVE
    assert (one.status, one.activated_at, one.completed_at) == (SemesterProject.Status.READ_ONLY, None, None)
    assert (two.status, two.activated_at) == (SemesterProject.Status.ACTIVE, year.activated_at)


def test_database_allows_only_one_active_year(head):
    services.create_year(head, 2026)
    AcademicYear.objects.update(status="ACTIVE")
    with pytest.raises(IntegrityError), transaction.atomic():
        AcademicYear.objects.create(name="2027–28", start_year=2027, end_year=2028, status="ACTIVE", created_by=head)


def test_copy_from_previous_year_is_independent_and_shifted(head):
    old = services.create_year(head, 2026)
    configure(head, old.semesters.get(semester_no=1))
    services.activate_year(head, old)
    AcademicYear.objects.filter(pk=old.pk).update(status="ARCHIVED")

    new = services.create_year(head, 2027, copy=["milestones", "checklist", "ranking"])
    sem = new.semesters.get(semester_no=1)
    first = sem.milestones.first()
    assert (first.name, timezone.localtime(first.default_deadline).date()) == ("Problem Selection", D(2027, 8, 10))
    assert timezone.localtime(sem.final_submission_deadline).date() == D(2027, 11, 30)
    assert sem.ranking.review_weight == 60 and sem.checklist_items.count() == 1

    services.replace_milestones(head, sem, [("Changed", D(2027, 8, 1), "")])
    assert old.semesters.get(semester_no=1).milestones.first().name == "Problem Selection"


def test_copy_nothing_when_not_selected(head):
    old = services.create_year(head, 2026)
    configure(head, old.semesters.get(semester_no=1))
    AcademicYear.objects.filter(pk=old.pk).update(status="ARCHIVED")
    sem = services.create_year(head, 2027).semesters.get(semester_no=1)
    assert not sem.milestones.exists() and not hasattr(sem, "ranking")


def test_ranking_weights_must_total_100(head):
    sem = services.create_year(head, 2026).semesters.first()
    with pytest.raises(ActionNotAllowed, match="now 90%"):
        services.set_ranking_weights(head, sem, 50, 20, 20)
    with pytest.raises(IntegrityError), transaction.atomic():
        RankingConfiguration.objects.create(semester=sem, review_weight=50, trl_weight=20, milestone_weight=20)


def test_settings_stay_editable_after_activation(head):
    year = services.create_year(head, 2026)
    sem = year.semesters.get(semester_no=1)
    configure(head, sem)
    services.activate_year(head, year)
    sem.refresh_from_db()
    m1, m2 = sem.milestones.all()
    services.save_milestones(
        head,
        sem,
        [
            {"id": m2.pk, "name": "Design", "deadline": D(2026, 9, 20), "description": ""},
            {"id": None, "name": "Prototype", "deadline": D(2026, 10, 15), "description": ""},
            {"id": m1.pk, "name": "Problem Selection", "deadline": D(2026, 8, 10), "description": ""},
        ],
    )
    assert list(sem.milestones.values_list("sequence_no", "name")) == [
        (1, "Design"),
        (2, "Prototype"),
        (3, "Problem Selection"),
    ]
    assert sem.milestones.get(pk=m2.pk).sequence_no == 1  # same record, renumbered
    item = sem.checklist_items.get()
    services.save_final_submission(
        head,
        sem,
        D(2026, 12, 5),
        [
            {"id": item.pk, "item_name": "Final Report (PDF)", "required": True},
            {"id": None, "item_name": "Source Code", "required": False},
        ],
    )
    assert list(sem.checklist_items.values_list("pk", "item_name"))[0] == (item.pk, "Final Report (PDF)")
    services.set_ranking_weights(head, sem, 50, 25, 25)


def test_archived_or_completed_semesters_are_read_only(head):
    year = services.create_year(head, 2026)
    sem = year.semesters.get(semester_no=1)
    SemesterProject.objects.filter(pk=sem.pk).update(status="COMPLETED")
    sem.refresh_from_db()
    with pytest.raises(ActionNotAllowed, match="can no longer be changed"):
        services.replace_milestones(head, sem, [("X", D(2026, 8, 1), "")])


def test_mentors_cannot_create_and_cannot_see_drafts(client, head, make_user):
    year = services.create_year(head, 2026)
    client.force_login(make_user(roles=[roles.MENTOR]))
    page = client.get(reverse("years:list"))
    assert "2026–27" not in page.content.decode() and "Create Academic Year" not in page.content.decode()
    assert client.get(reverse("years:detail", args=[year.pk])).status_code == 404
    with pytest.raises(ActionNotAllowed):
        services.create_year(make_user(roles=[roles.MENTOR]), 2027)


def test_header_shows_academic_context(client, head):
    client.force_login(head)
    year = services.create_year(head, 2026)
    assert "2026–27 (Draft)" in client.get("/").content.decode()
    configure(head, year.semesters.get(semester_no=1))
    services.activate_year(head, year)
    assert "2026–27 | Semester I" in client.get("/").content.decode()


def test_create_and_configure_through_pages(client, head):
    client.force_login(head)
    response = client.post(reverse("years:list"), {"start_year": 2026})
    year = AcademicYear.objects.get()
    assert response.url == reverse("years:detail", args=[year.pk])
    sem = year.semesters.get(semester_no=1)
    url = reverse("years:semester", args=[sem.pk, "milestones"])
    assert "Problem Selection" in client.get(url + "?template=1").content.decode()
    client.post(
        url,
        {
            "m-TOTAL_FORMS": 3,
            "m-INITIAL_FORMS": 0,
            "m-0-name": "Problem Selection",
            "m-0-deadline": "2026-08-10",
            "m-1-name": "Design",
            "m-1-deadline": "2026-09-07",
            "m-2-name": "",
            "m-2-deadline": "",
        },
    )
    assert list(sem.milestones.values_list("sequence_no", "name")) == [(1, "Problem Selection"), (2, "Design")]
    bad = client.post(
        reverse("years:semester", args=[sem.pk, "ranking"]),
        {"review_weight": 70, "trl_weight": 20, "milestone_weight": 20},
    )
    assert "Weights must total 100% (now 110%)." in bad.content.decode()
    client.post(
        reverse("years:semester", args=[sem.pk, "submission"]),
        {
            "deadline": "2026-11-30",
            "c-TOTAL_FORMS": 1,
            "c-INITIAL_FORMS": 0,
            "c-0-item_name": "Final Report",
            "c-0-required": "on",
        },
    )
    client.post(
        reverse("years:semester", args=[sem.pk, "ranking"]),
        {"review_weight": 60, "trl_weight": 20, "milestone_weight": 20},
    )
    reviews.add_review(head, sem)
    client.post(reverse("years:activate", args=[year.pk]))
    year.refresh_from_db()
    assert year.status == "ACTIVE"
    assert SemesterProject.objects.get(pk=sem.pk).status == "ACTIVE"


def test_head_can_discard_a_draft_with_all_its_settings(client, head, make_user):
    from apps.audit.models import AuditLog
    from apps.reviews.models import Review, RubricCriterion

    year = services.create_year(head, 2026)
    semester = year.semesters.get(semester_no=1)
    services.replace_milestones(head, semester, [("Problem Selection", D(2026, 8, 10), "")])
    services.save_final_submission(head, semester, D(2026, 11, 30), [("Final Report", True)])
    reviews.apply_preset(head, semester, "agreed-2026")
    assert RubricCriterion.objects.exists()
    mentor = make_user("EMP1088", roles=[roles.MENTOR])
    with pytest.raises(ActionNotAllowed):
        services.discard_draft(mentor, year)
    client.force_login(head)
    page = client.get(reverse("years:detail", args=[year.pk])).content.decode()
    assert "Discard Draft" in page
    response = client.post(reverse("years:action", args=[year.pk]), {"action": "discard"}, follow=True)
    assert "Draft 2026–27 discarded." in response.content.decode()
    assert not AcademicYear.objects.exists() and not SemesterProject.objects.exists()
    assert not Review.objects.exists() and not RubricCriterion.objects.exists()
    assert AuditLog.objects.filter(action_code="academic_year.discard").exists()
    services.create_year(head, 2026)  # the name is free again


def test_active_year_cannot_be_discarded(semester, head):
    year = semester.academic_year
    with pytest.raises(ActionNotAllowed, match="Only a Draft"):
        services.discard_draft(head, year)


def test_the_deliverable_editor_is_one_row_per_item(client, head, semester):
    definition = semester.milestones.order_by("sequence_no").first()
    client.force_login(head)
    html = client.get(reverse("years:deliverables", args=[semester.pk, definition.pk])).content.decode()
    assert html.count('name="r0-name"') == 1
    assert "data-add-item" in html
    assert "data-item-name" in html
    assert "Add items" not in html
    assert 'aria-label="More options"' in html
    assert "File limits" in html
    assert 'name="max_mb"' in html
    assert "Confirm an empty checklist" not in html


def test_milestone_lock_is_explained_once_above_the_table(client, head, semester, monkeypatch):
    first = semester.milestones.first()
    monkeypatch.setattr(services, "protected_milestones", lambda s: {first.pk})
    client.force_login(head)
    html = client.get(reverse("years:semester", args=[semester.pk, "milestones"])).content.decode()
    assert html.count("approved for some Batches, so they stay first") == 1
    assert html.index("so they stay first") < html.index("<table")
    assert html.count('<span class="visually-hidden">Cannot be removed: approved for some Batches</span>') == 1
    assert 'name="m-0-DELETE"' not in html and 'name="m-1-DELETE"' in html
    assert "milestones are renumbered M1, M2… when saved." in html
    assert "data-tab-scroll" in html


def test_unreleased_results_fold_into_one_line():
    from apps.years.views import _fold_releases

    def line(n, where):
        rest = f" not released for {where}."
        return {
            "text": f"Review {n} results{rest}",
            "url": f"/r{n}",
            "lead": "",
            "link": f"Review {n} results",
            "rest": rest,
        }

    other = {"text": "2 projects are not completed.", "url": None}
    folded = _fold_releases([other, line(1, "198 of 200 Sections"), line(2, "IV Year · CSE · Section II")])
    assert folded[0] is other and len(folded) == 2
    assert folded[1]["releases"] == [
        {"link": "Review 1", "url": "/r1", "where": "198 of 200 Sections"},
        {"link": "Review 2", "url": "/r2", "where": "IV Year · CSE · Section II"},
    ]
    assert _fold_releases([other, line(1, "x")]) == [other, line(1, "x")]  # a single line stays as it is


def test_an_active_semester_shows_the_original_deadline_and_the_extension(client, head, semester):
    import datetime

    from apps.projects import services as projects

    first = semester.milestones.order_by("sequence_no").first()
    projects.extend_deadline(head, first, datetime.date(2030, 1, 15))
    client.force_login(head)
    html = client.get(reverse("years:semester", args=[semester.pk, "milestones"])).content.decode()
    assert semester.status == "ACTIVE"
    assert ">Original deadline</th>" in html and "(extended to 15 Jan 2030)" in html
    assert html.count("(extended to") == 1
