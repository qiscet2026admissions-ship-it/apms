import datetime

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from apps.academics import services as academics
from apps.batches import services as batches
from apps.batches.models import SectionOffering
from apps.core import roles
from apps.core.permissions import ActionNotAllowed, can
from apps.evaluations import services as evals
from apps.projects import services as projects
from apps.results import services as results
from apps.reviews import scheduling
from apps.reviews import services as review_services
from apps.submissions import services as final
from apps.years import services
from apps.years.models import AcademicYear
from conftest import mark_published


def enr(o, *rolls):
    return [o.enrollments.get(student__roll_number=r).pk for r in rolls]


def full(ev):
    out = {}
    for s in ev.rubric.sections.all():
        for c in s.criteria.all():
            if s.kind == "GROUP":
                out[(c.pk, None)] = c.max_marks
            else:
                for m in evals.members(ev.batch):
                    out[(c.pk, m.pk)] = c.max_marks
    return out


@pytest.fixture
def year_one(section, head, make_faculty, semester, file_root):
    """Semester I with one review and one Batch, ready to be completed step by step."""
    for n in (3, 2):
        review_services.remove_review(head, semester.reviews.get(number=n))
    o = section["offering"]
    b1 = batches.create_batch(section["kumar"], o, 1, enr(o, "22CS001", "22CS002"), enr(o, "22CS001")[0])
    shah = make_faculty("EMP1102", roles=[roles.REVIEWER])
    r1 = semester.reviews.get(number=1)
    review_services.update_settings(
        head,
        r1,
        mentor_score_max=4,
        reviewer_score_max=6,
        rubric_mode="COMMON",
        deadline=datetime.date(2099, 1, 1),
        expected_trl=None,
    )
    scheduling.assign_reviewer(head, r1, b1, shah)
    mark_published(r1)
    r1.refresh_from_db()
    return {
        "semester": semester,
        "year": semester.academic_year,
        "o": o,
        "b1": b1,
        "r1": r1,
        "head": head,
        "kumar": section["kumar"],
        "shah": shah.user,
        "student": b1.members.first().enrollment.student.user,
    }


def finish_semester_one(w):
    for kind, user in (("MENTOR", w["kumar"]), ("REVIEWER", w["shah"])):
        ev = evals.get_or_start(user, w["r1"], w["b1"], kind)
        evals.submit(user, ev, full(ev), [])
    results.release(w["head"], w["r1"], w["o"])
    p = w["b1"].project
    for row in projects.milestone_rows(p)[:-1]:
        projects.approve_milestone(w["kumar"], row)
    final.upload(
        w["student"],
        p,
        w["semester"].checklist_items.get(),
        SimpleUploadedFile("r.pdf", b"x", content_type="application/pdf"),
    )
    final.submit(w["student"], p)
    final.approve(w["kumar"], p)


def test_completion_lists_what_is_missing(year_one):
    problems = services.completion_problems(year_one["semester"])
    assert "1 project is still open." in problems
    assert any(p.startswith("Review 1 results not released for IV Year · CSE · Section II") for p in problems)
    with pytest.raises(ActionNotAllowed, match="Close Semester I"):
        services.start_semester_two(year_one["head"], year_one["year"])


def test_semester_two_starts_before_its_setup_and_copies_the_reviewer_pattern(year_one, client):
    """BR-262: no Semester II setup needed in advance. BR-268: Mentor → Reviewer pattern carries forward."""
    from apps.academics.models import Student

    w = year_one
    finish_semester_one(w)
    services.complete_semester(w["head"], w["semester"])
    two = services.start_semester_two(w["head"], w["year"])
    assert two.status == "ACTIVE" and services.readiness(two)  # nothing set up yet
    client.force_login(w["head"])
    session = client.session
    session["active_role"] = roles.HEAD
    session.save()
    assert "Semester II setup is not finished" in client.get("/").content.decode()
    services.copy_semester_settings(w["head"], w["semester"], two)  # still possible once active
    r1_two = two.reviews.get(number=1)

    Student.objects.update(current_semester_no=8)  # promoted for Semester II
    o2 = SectionOffering.objects.get(semester=two)
    batches.sync_enrollments(o2)
    b = batches.create_batch(w["kumar"], o2, 1, enr(o2, "22CS003", "22CS004"), enr(o2, "22CS003")[0])
    copied, skipped = scheduling.copy_assignments(w["head"], r1_two, w["r1"])
    assert (copied, skipped) == (1, [])
    assert scheduling.reviewer_for(r1_two, b).user == w["shah"]  # Kumar's Batches keep Shah


def test_full_year_to_archive_and_back(year_one, client):
    w = year_one
    finish_semester_one(w)
    two = w["year"].semesters.get(semester_no=2)
    services.copy_semester_settings(w["head"], w["semester"], two)
    assert two.milestones.count() == 3 and two.reviews.count() == 1 and hasattr(two, "ranking")
    with pytest.raises(ActionNotAllowed, match="already has settings"):
        services.copy_semester_settings(w["head"], w["semester"], two)
    services.complete_semester(w["head"], w["semester"])
    services.start_semester_two(w["head"], w["year"])
    w["semester"].refresh_from_db()
    two.refresh_from_db()
    assert (w["semester"].status, two.status) == ("COMPLETED", "ACTIVE")
    assert not can(w["head"], "semester.configure", w["semester"])  # Semester I read-only (BR-06)
    carried = SectionOffering.objects.get(semester=two)
    assert set(carried.mentor_assignments.values_list("faculty__user", flat=True)) == {
        a.faculty.user_id for a in w["o"].mentor_assignments.filter(active=True)
    }
    assert batches.mentor_duties(w["kumar"].faculty) == [
        f"Mentor of {carried} (2026–27)"
    ]  # Semester I no longer counts

    with pytest.raises(ActionNotAllowed, match="Semester II is not completed"):
        services.archive_year(w["head"], w["year"])
    services.complete_semester(w["head"], two, confirmed_warnings=True)
    services.archive_year(w["head"], w["year"])
    w["year"].refresh_from_db()
    assert w["year"].status == "ARCHIVED" and set(w["year"].semesters.values_list("status", flat=True)) == {"READ_ONLY"}
    w["b1"].project.refresh_from_db()
    assert not can(w["kumar"], "progress.edit", w["b1"].project)  # read-only after archive (BR-273)

    other = AcademicYear.objects.create(
        name="2027–28", start_year=2027, end_year=2028, status="ACTIVE", created_by=w["head"]
    )
    with pytest.raises(ActionNotAllowed, match="Archive 2027–28 before unarchiving 2026–27"):
        services.unarchive_year(w["head"], w["year"])
    other.status = "ARCHIVED"
    other.save()
    services.unarchive_year(w["head"], w["year"])
    w["year"].refresh_from_db()
    assert w["year"].status == "ACTIVE"


def test_mentors_cannot_transition_or_archive(year_one):
    with pytest.raises(ActionNotAllowed):
        services.start_semester_two(year_one["kumar"], year_one["year"])
    with pytest.raises(ActionNotAllowed):
        services.archive_year(year_one["kumar"], year_one["year"])


def test_faculty_free_after_semester_one_only_when_no_current_duties(year_one, make_user):
    finish_semester_one(year_one)
    admin = make_user(roles=[roles.ADMIN])
    with pytest.raises(ActionNotAllowed):  # still Mentor in the running Semester I
        academics.change_faculty_status(admin, year_one["kumar"].faculty, "RETIRED")


def test_year_page_shows_the_next_step(client, year_one):
    client.force_login(year_one["head"])
    url = reverse("years:detail", args=[year_one["year"].pk])
    page = client.get(url).content.decode()
    assert "Needed before completion" in page and "Semester Closure" in page
    assert 'value="start_two"' not in page
    # Archiving is not possible yet: no card with a disabled button, and no line repeating the Semester cards.
    assert "Archive Academic Year" not in page and "can be archived once" not in page


def test_archive_footer_does_not_repeat_unfinished_semesters(client, year_one):
    client.force_login(year_one["head"])
    year = year_one["year"]
    page = client.get(reverse("years:detail", args=[year.pk])).content.decode()
    assert "can be archived once" not in page and "Archive Academic Year" not in page
    for sem in year.semesters.all():
        if sem.status not in ("COMPLETED", "READ_ONLY"):
            assert f'id="sem-{sem.pk}"' in page
