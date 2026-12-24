"""What waits for Admin or the Head: one row per problem, each counting what the page behind it lists."""

import datetime

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.academics.models import Branch
from apps.accounts.models import User
from apps.achievements import outside
from apps.achievements.models import Achievement
from apps.batches import changes, services, workspace
from apps.batches.models import Batch, BatchChangeRequest, BatchConfirmation
from apps.core import roles, updates
from apps.dashboard import admin_home, viz
from apps.dashboard.services import active_semester
from apps.dashboard.tests.admin_fixtures import admin, backup, full, make_batch, signed_in  # noqa: F401
from apps.dashboard.tests.hod_fixtures import cse_hod  # noqa: F401
from apps.disputes.models import Challenge
from apps.evaluations import services as evaluations
from apps.feedback.models import Report
from apps.results import services as results
from apps.reviews.models import Review
from apps.years.models import AcademicYear
from conftest import service_marks

# ruff: noqa: F811 (fixtures shared through admin_fixtures.py)


def _rows(admin):
    semester = active_semester()
    offerings = workspace.offerings_for(admin)[0]
    return {row["key"]: row for row in admin_home.attention(admin, semester, offerings)}


def _open(client, admin, row):
    client.force_login(admin)
    response = client.get(row["link"])
    assert response.status_code == 200
    return response.context


def _ago(**time):
    return timezone.now() - datetime.timedelta(**time)


def _due(review, **time):
    """Marks for this review are due in that long (negative: closed)."""
    Review.objects.filter(pk=review.pk).update(evaluation_deadline=timezone.now() + datetime.timedelta(**time))


def _day(**time):
    return viz.day(_ago(**time))


def test_nothing_to_do(admin, head, semester):
    signed_in(head)
    Branch.objects.update(active=False)  # a branch without an HoD is itself something to do
    assert _rows(admin) == {}


def test_no_active_semester(client, admin, head):
    row = _rows(admin)["semester"]
    assert (row["n"], row["tone"], row["text"], row["action"]) == (None, "bad", "no semester is active", "Open")
    assert row["link"] == reverse("years:list")
    _open(client, admin, row)


def test_missing_parts_of_the_semester_setup(client, admin, semester):
    semester.ranking.delete()
    semester.final_submission_deadline = None
    semester.save(update_fields=["final_submission_deadline"])
    rows = [row for key, row in _rows(admin).items() if key.startswith("set-up")]
    assert [(r["n"], r["tone"], r["text"], r["action"]) for r in rows] == [
        (None, "bad", "set the ranking weights", "Set up"),
        (None, "bad", "set the final submission deadline", "Set up"),
    ]
    assert [r["link"].rstrip("/").rsplit("/", 1)[1] for r in rows] == ["ranking", "submission"]
    for row in rows:
        _open(client, admin, row)


def test_no_head_of_projects(client, admin):
    row = _rows(admin)["head"]
    assert (row["n"], row["tone"], row["text"]) == (None, "bad", "no Head of Projects is assigned")
    assert row["link"] == reverse("accounts:user_list") and row["action"] == "Choose"
    _open(client, admin, row)


def test_sections_with_incomplete_setup(client, admin, section):
    row = _rows(admin)["setup"]  # Section I has a student and no Mentor
    assert (row["n"], row["tone"], row["text"]) == (1, "bad", "Section with incomplete set-up")
    assert row["detail"] == "No mentor"
    assert _open(client, admin, row)["section_page"].paginator.count == 1

    make_batch(section, "kumar", 1, "22CS001", "22CS002", "22CS003")
    make_batch(section, "menon", 2, "22CS004", "22CS005", "22CS006")
    Batch.objects.filter(number=1).update(leader=None)
    row = _rows(admin)["setup"]
    assert (row["n"], row["text"]) == (2, "Sections with incomplete set-up")
    assert row["detail"] == "Check the Batches (1), No mentor (1)"
    assert _open(client, admin, row)["section_page"].paginator.count == 2


def test_students_without_a_batch(client, admin, section):
    row = _rows(admin)["unassigned"]
    assert (row["n"], row["tone"], row["text"], row["action"]) == (7, "bad", "students without a Batch", "Assign")
    assert _open(client, admin, row)["selection_page"].paginator.count == 7
    make_batch(section, "kumar", 1, "22CS001", "22CS002", "22CS003")
    make_batch(section, "menon", 2, "22CS004", "22CS005", "22CS006")
    assert (_rows(admin)["unassigned"]["n"], _rows(admin)["unassigned"]["text"]) == (1, "student without a Batch")


def test_their_mentors_are_reminded_from_here_while_no_section_waits_for_confirmation(admin, section):
    assert _rows(admin)["unassigned"]["remind"]["due"] == 2
    make_batch(section, "kumar", 1, "22CS001", "22CS002", "22CS003")
    make_batch(section, "menon", 2, "22CS004", "22CS005", "22CS006")  # now it awaits both, and 22CS091 has no Batch
    assert _rows(admin)["unassigned"]["remind"] is None


def _review(client, admin, row):
    """The Sections the review page lists behind this row."""
    return _open(client, admin, row)["page"].paginator.count


def test_sections_to_prepare_for_the_next_review(client, admin, full, semester):
    row = _rows(admin)["review:1"]
    assert (row["n"], row["tone"], row["text"], row["action"]) == (
        1,
        "wait",
        "Section to prepare for Review 1",
        "Set up",
    )
    assert row["detail"].endswith("1 without sessions · 1 without Reviewers · 1 not finalised")
    assert row["detail"].startswith("set the evaluation deadline · add the documents Batches must upload · ")
    assert _review(client, admin, row) == 1
    assert "review:2" not in _rows(admin)  # one review at a time, unless marks are due soon


def test_a_review_turns_red_thirty_days_before_its_marks_are_due(admin, full, semester):
    first, second = semester.reviews.filter(number__in=(1, 2)).order_by("number")
    _due(first, days=31)
    assert _rows(admin)["review:1"]["tone"] == "wait"
    _due(first, days=29)
    row = _rows(admin)["review:1"]
    assert row["tone"] == "bad" and row["detail"].startswith(f"marks due {_day(days=-29)} · ")
    _due(second, days=5)
    assert _rows(admin)["review:2"]["tone"] == "bad"
    _due(first, days=-2)
    assert _rows(admin)["review:1"]["detail"].startswith(f"marks closed {_day(days=2)} · ")


def test_a_review_that_only_waits_for_its_schedule_says_so(client, admin, review_world):
    r1 = review_world["r1"]
    r1.publications.all().delete()
    row = _rows(admin)["review:1"]
    assert (row["n"], row["text"], row["action"]) == (1, "Section ready to schedule for Review 1", "Publish")
    assert row["detail"] == f"marks due {_day(days=-30)}"
    assert _review(client, admin, row) == 1


def test_a_published_review_leaves_the_list_for_the_next_one(admin, review_world):
    assert [key for key in _rows(admin) if key.startswith("review")] == ["review:2"]


def _mark(world, *who):
    for user, batch, kind in who:
        evaluation = evaluations.get_or_start(user, world["r1"], batch, kind)
        evaluations.submit(user, evaluation, service_marks(evaluation), [])


def test_marks_nobody_can_enter_any_more(client, admin, review_world):
    w = review_world
    assert "marks:1" not in _rows(admin)  # still open
    _mark(w, (w["kumar"], w["b1"], "MENTOR"))
    _due(w["r1"], days=-3)
    row = _rows(admin)["marks:1"]
    assert (row["n"], row["tone"], row["action"]) == (2, "bad", "Extend")
    assert row["text"] == "Batches without all their marks for Review 1"
    assert row["detail"] == f"entry closed {_day(days=3)}"
    assert _open(client, admin, row)["page"].paginator.count == 2
    _due(w["r1"], days=3)
    _mark(w, (w["shah"].user, w["b1"], "REVIEWER"))
    _due(w["r1"], days=-3)
    assert _rows(admin)["marks:1"]["n"] == 1


def test_results_ready_to_release(client, admin, review_world):
    w = review_world
    shah = w["shah"].user
    _mark(w, (w["kumar"], w["b1"], "MENTOR"), (shah, w["b1"], "REVIEWER"), (w["menon"], w["b2"], "MENTOR"))
    assert "results:1" not in _rows(admin)
    _mark(w, (shah, w["b2"], "REVIEWER"))
    row = _rows(admin)["results:1"]
    assert (row["n"], row["tone"], row["action"]) == (1, "wait", "Release")
    assert row["text"] == "Section whose Review 1 results can be released"
    assert _open(client, admin, row)["page"].paginator.count == 1
    results.release(admin, w["r1"], w["o"])
    assert "results:1" not in _rows(admin)


def test_issues_without_a_date_or_past_it(client, admin, review_world):
    w = review_world
    fields = {"review": w["r1"], "reviewer": w["shah"], "original_trl": 1}
    issue = Challenge.objects.create(project=w["b1"].project, resolution_deadline=_ago(days=-2), **fields)
    assert "issues" not in _rows(admin)  # the Mentor and the Reviewer still have time
    Challenge.objects.filter(pk=issue.pk).update(resolution_deadline=None)
    row = _rows(admin)["issues"]
    assert (row["n"], row["tone"], row["text"]) == (1, "bad", "unresolved Milestone or TRL issue")
    assert row["detail"] == "1 without a date" and row["link"] == reverse("disputes:detail", args=[issue.pk])
    _open(client, admin, row)
    Challenge.objects.create(project=w["b2"].project, resolution_deadline=_ago(days=2), **fields)
    row = _rows(admin)["issues"]
    assert (row["n"], row["detail"]) == (2, "1 without a date · 1 past its date")
    assert len(_open(client, admin, row)["open"]) == 2


@pytest.fixture
def finalised(full):
    services.confirm_formation(full["kumar"], full["offering"])
    services.confirm_formation(full["menon"], full["offering"])
    return Batch.objects.get(number=1)


def _ask_admin(mentor, batch, roll):
    finding = workspace.locate_student(mentor, batch, roll, "")
    changes.ask_admin(mentor, batch, roll, finding["text"], finding["report"], "Please check")


def test_a_student_record_a_mentor_asked_about(client, admin, section, finalised, make_student):
    _ask_admin(section["kumar"], finalised, "22CS050")
    row = _rows(admin)[f"record:{finalised.pk}:22CS050"]
    assert (row["n"], row["tone"], row["text"]) == (1, "bad", "student record to check")
    assert row["action"] == "Add student record" and row["link"] == reverse("academics:student_create")
    name = section["kumar"].full_name
    assert row["detail"] == f"No student has the roll number 22CS050. {name} asked today."
    _open(client, admin, row)
    make_student("22CS050")  # in this Section now: the Mentor can add them
    assert not any(key.startswith("record") for key in _rows(admin))


def test_a_record_request_ends_with_its_batch(admin, section, finalised):
    _ask_admin(section["kumar"], finalised, "22CS050")
    services.request_reopen(admin, finalised.offering)
    services.delete_batch(section["kumar"], finalised)
    assert not any(key.startswith("record") for key in _rows(admin))


def test_batch_change_requests(client, admin, section, batch):
    assert "changes" not in _rows(admin)
    target = changes.reassignment_candidates(batch).get(faculty__user=section["menon"])
    changes.request_reassignment(section["kumar"], batch, target, "Leave")
    row = _rows(admin)["changes"]
    assert (row["n"], row["tone"], row["text"], row["detail"]) == (1, "wait", "Batch change request", "since today")
    assert _open(client, admin, row)["request_page"].paginator.count == 1
    BatchChangeRequest.objects.update(requested_at=_ago(days=6))
    assert _rows(admin)["changes"]["detail"] == f"since {_day(days=6)}"


def test_a_request_to_reopen_names_the_section(client, admin, full):
    offering = full["offering"]
    services.confirm_formation(full["kumar"], offering)
    services.confirm_formation(full["menon"], offering)
    assert "reopen" not in _rows(admin)
    offering.refresh_from_db()
    services.request_reopen(full["kumar"], offering)
    row = _rows(admin)[f"reopen:{offering.pk}"]
    assert (row["n"], row["tone"], row["text"]) == (1, "wait", "request to reopen Batches")
    assert row["detail"] == "IV Year · CSE · Section II, 1 of 2 Mentors asked"
    assert _open(client, admin, row)["offering"] == offering


def test_a_request_to_reopen_ends_when_review_1_starts(admin, review_world):
    BatchConfirmation.objects.filter(offering=review_world["o"]).update(reopen_requested=True)
    assert not any(key.startswith("reopen") for key in _rows(admin))


def test_achievements_to_verify(client, admin, head, semester):
    fields = {"kind": "OTHER", "scope": "PERSONAL", "academic_year": AcademicYear.objects.get(), "submitted_by": head}
    for n in range(2):
        Achievement.objects.create(
            title=f"Something {n}", achieved_on=timezone.localdate(), status="SUBMITTED", **fields
        )
    row = _rows(admin)["achievements"]
    assert (row["n"], row["tone"], row["text"], row["action"]) == (2, "wait", "achievements to verify", "Verify")
    assert row["detail"] == "the oldest since today"
    assert len(_open(client, admin, row)["queue"]) == 2


def _event(student, **extra):
    data = {
        "title": "Smart India Hackathon",
        "achieved_on": timezone.localdate() + datetime.timedelta(days=1),
        "organiser": "AICTE",
        "level": Achievement.Level.NATIONAL,
    }
    return outside.file_outside(student.user, {**data, **extra}, [student])


def test_an_outside_event_without_a_mentor(client, admin, section):
    _event(section["students"][0])
    row = _rows(admin)["outside"]
    assert (row["n"], row["tone"], row["detail"]) == (1, "wait", "since today")
    assert row["text"] == "outside event with no Mentor to approve it"
    assert len(_open(client, admin, row)["approve_queue"]) == 1


def test_an_outside_event_that_waits_for_an_hod_turns_the_row_red(admin, section, batch):
    event = _event(section["students"][0])
    assert _rows(admin)["hod"]["tone"] == "wait"  # its Mentor comes first
    outside.approve(section["kumar"], event)
    row = _rows(admin)["hod"]
    assert (row["n"], row["tone"], row["detail"]) == (2, "bad", "1 outside event waits for one")


def test_years_without_a_coordinator(client, admin, master, section):
    row = _rows(admin)["coordinator"]
    assert (row["n"], row["tone"], row["text"], row["detail"]) == (1, "wait", "Year without a coordinator", "IV Year")
    assert [y.year_number for y in _open(client, admin, row)["years"] if not y.duties][-1] == 4
    duty = services.assign_coordinator(admin, section["kumar"].faculty, master["years"][4])
    assert "coordinator" not in _rows(admin)
    services.remove_coordinator(admin, duty)
    assert "coordinator" in _rows(admin)


def test_new_feedback(client, admin, head, settings):
    settings.APMS_FEEDBACK_ENABLED = True
    for status in ("OPEN", "OPEN", "NEEDS_INFO", "ACCEPTED"):
        Report.objects.create(submitted_by=head, kind="BUG", title="A report", status=status)
    row = _rows(admin)["feedback"]
    assert (row["n"], row["tone"], row["text"]) == (2, "wait", "new feedback reports")
    assert _open(client, admin, row)["page"].paginator.count == 2
    settings.APMS_FEEDBACK_ENABLED = False
    assert "feedback" not in _rows(admin)


def test_branches_without_an_hod(client, admin, master, cse_hod):
    row = _rows(admin)["hod"]
    assert (row["n"], row["tone"], row["text"], row["action"]) == (1, "wait", "branch without an HoD", "Appoint")
    assert [b.code for b in _open(client, admin, row)["unassigned"]] == ["ECE"]
    master["ece"].active = False
    master["ece"].save(update_fields=["active"])
    assert "hod" not in _rows(admin)


@pytest.mark.parametrize(("days", "n"), [(6.9, None), (7.1, 7), (12.5, 12)])
def test_an_old_backup(admin, backup, days, n):
    backup(days)
    row = _rows(admin).get("backup")
    assert (row and row["n"]) == n
    if row:
        assert (row["tone"], row["text"], row["post"]) == ("wait", "days since the last backup", True)
        assert row["link"] == reverse("core:backups") and row["action"] == "Back up now"


def test_no_backup_at_all(admin, tmp_path):
    for file in tmp_path.glob("*.tar.gz"):
        file.unlink()
    row = _rows(admin)["backup"]
    assert (row["n"], row["text"], row["post"]) == (None, "no backup has been made yet", True)


def test_what_holds_up_a_section_comes_first(admin, section, backup):
    backup(9)
    User.objects.filter(roles__code=roles.HEAD).update(is_active=False)
    assert list(_rows(admin)) == ["head", "setup", "unassigned", "hod", "coordinator", "backup"]


def test_between_semesters_only_what_has_no_semester_is_listed(admin, make_faculty, backup):
    backup(9)
    make_faculty("EMP1088")
    assert list(_rows(admin)) == ["head", "semester", "hod", "backup"]


def test_updates_shows_the_same_list(client, admin, section, backup):
    backup(9)
    items = updates.tasks(admin, roles.ADMIN)
    rows = _rows(admin).values()
    assert {(i["title"], i["link"], i["detail"]) for i in items} == {
        (f"{r['n']} {r['text']}", r["link"], r["detail"]) for r in rows
    }
    assert {i["title"]: i["level"] for i in items} == {
        "1 Section with incomplete set-up": "danger",
        "7 students without a Batch": "danger",
        "2 branches without an HoD": "warning",
        "1 Year without a coordinator": "warning",
        "9 days since the last backup": "warning",
    }


def test_updates_names_a_problem_without_a_number(admin):
    titles = [i["title"] for i in updates.tasks(admin, roles.ADMIN)]
    assert titles == ["No Head of Projects is assigned", "No semester is active"]


def test_updates_does_not_open_by_itself_for_admin(client, admin):
    client.force_login(admin)
    assert client.get("/").context["updates_auto"] is False
    assert client.get(reverse("core:updates")).json()["auto_show"] is False
