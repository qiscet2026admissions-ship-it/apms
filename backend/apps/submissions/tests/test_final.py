import datetime

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.batches import services as batches
from apps.core import roles
from apps.core.permissions import ActionNotAllowed
from apps.disputes.models import Challenge
from apps.evaluations import services as evals
from apps.projects import services as projects
from apps.rankings import services as rankings
from apps.rankings.models import FinalRanking
from apps.results import services as results
from apps.reviews import scheduling
from apps.reviews import services as review_services
from apps.submissions import services
from apps.years import services as years
from apps.years.models import SemesterProject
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


def upload(name="report.pdf"):
    return SimpleUploadedFile(name, b"%PDF final", content_type="application/pdf")


def _submission_world(section, head, make_faculty, semester, *, two_batches=False):
    """Only Review 1, with a submitted evaluation from each assigned evaluator."""
    for n in (3, 2):
        review_services.remove_review(head, semester.reviews.get(number=n))
    o = section["offering"]
    b1 = batches.create_batch(section["kumar"], o, 1, enr(o, "22CS001", "22CS002"), enr(o, "22CS001")[0])
    mentored = [(b1, section["kumar"])]
    if two_batches:
        ids = enr(o, "22CS003", "22CS004")
        mentored.append((batches.create_batch(section["menon"], o, 2, ids, ids[0]), section["menon"]))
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
    review_services.save_documents(head, r1, [("Review report", False)])
    for batch, _ in mentored:
        scheduling.assign_reviewer(head, r1, batch, shah)
    mark_published(r1)
    r1.refresh_from_db()
    for batch, mentor in mentored:
        for kind, user in (("MENTOR", mentor), ("REVIEWER", shah.user)):
            ev = evals.get_or_start(user, r1, batch, kind)
            evals.submit(user, ev, full(ev), [])
    students = [m.enrollment.student.user for m in b1.members.all()]
    return {
        "o": o,
        "b1": b1,
        "batches": [batch for batch, _ in mentored],
        "r1": r1,
        "project": b1.project,
        "kumar": section["kumar"],
        "shah": shah.user,
        "students": students,
        "head": head,
        "semester": semester,
    }


@pytest.fixture
def ctx(section, head, make_faculty, semester, file_root):
    return _submission_world(section, head, make_faculty, semester)


@pytest.fixture
def mixed_ctx(section, head, make_faculty, semester, file_root):
    return _submission_world(section, head, make_faculty, semester, two_batches=True)


def release(ctx):
    results.release(ctx["head"], ctx["r1"], ctx["o"])


def approve_earlier_milestones(ctx):
    for row in projects.milestone_rows(ctx["project"])[:-1]:
        if not row.is_approved:
            projects.approve_milestone(ctx["kumar"], row)


def test_opens_only_after_the_last_review_is_released(ctx):
    with pytest.raises(ActionNotAllowed, match="opens when Review 1 results are released"):
        services.upload(ctx["students"][0], ctx["project"], ctx["semester"].checklist_items.first(), upload())
    release(ctx)
    services.upload(ctx["students"][0], ctx["project"], ctx["semester"].checklist_items.first(), upload())


def test_submit_needs_required_items_and_marks_late(ctx):
    release(ctx)
    p, student = ctx["project"], ctx["students"][1]
    with pytest.raises(ActionNotAllowed, match="Upload these first: Report"):
        services.submit(student, p)
    services.upload(student, p, ctx["semester"].checklist_items.get(), upload())
    SemesterProject.objects.filter(pk=ctx["semester"].pk).update(
        final_submission_deadline=timezone.now() - datetime.timedelta(days=1)
    )
    p.refresh_from_db()
    s = services.submit(student, p)
    assert s.status == "SUBMITTED" and s.is_late
    p.refresh_from_db()
    assert p.status == "FINAL_SUBMISSION"
    with pytest.raises(ActionNotAllowed, match="with the Mentor"):
        services.upload(student, p, ctx["semester"].checklist_items.get(), upload("v2.pdf"))


def test_send_back_then_resubmit(ctx):
    release(ctx)
    p, student = ctx["project"], ctx["students"][0]
    item = ctx["semester"].checklist_items.get()
    services.upload(student, p, item, upload())
    services.submit(student, p)
    with pytest.raises(ActionNotAllowed, match="what to change"):
        services.send_back(ctx["kumar"], p, "  ")
    services.send_back(ctx["kumar"], p, "Add the test results chapter.")
    services.upload(student, p, item, upload("v2.pdf"))  # only the newest file is kept
    assert services.submission_for(p).files.get().file.original_file_name == "v2.pdf"
    assert services.submit(student, p).status == "RESUBMITTED"


def test_approval_blocked_by_open_challenge(ctx):
    release(ctx)
    p = ctx["project"]
    services.upload(ctx["students"][0], p, ctx["semester"].checklist_items.get(), upload())
    services.submit(ctx["students"][0], p)
    Challenge.objects.create(review=ctx["r1"], project=p, reviewer=ctx["shah"].faculty, original_trl=1)
    with pytest.raises(ActionNotAllowed, match="open Milestone/TRL challenge"):
        services.approve(ctx["kumar"], p)


def test_approval_completes_with_partial_milestones_and_rankings_stay_provisional(ctx, make_user):
    release(ctx)
    p, student = ctx["project"], ctx["students"][0]
    services.upload(student, p, ctx["semester"].checklist_items.get(), upload())
    services.submit(student, p)
    with pytest.raises(ActionNotAllowed):
        services.approve(ctx["shah"], p)  # Reviewers cannot approve
    admin = make_user(roles=[roles.ADMIN])
    with pytest.raises(ActionNotAllowed, match="assigned Mentor"):
        services.approve(admin, p)
    projects.approve_milestone(ctx["kumar"], projects.milestone_rows(p)[0])
    services.approve(ctx["kumar"], p, "Working prototype")
    p.refresh_from_db()
    assert p.status == "COMPLETED" and p.completed_at
    assert not services.missing_items(services.checklist(services.submission_for(p)))
    rows = projects.milestone_rows(p)
    assert [row.is_approved for row in rows] == [True, False, False]
    assert services.submission_for(p).closing_note == "Working prototype"
    for action in (
        lambda: projects.set_trl(ctx["kumar"], p, 5),
        lambda: projects.define(ctx["kumar"], p, {"title": "New"}),
        lambda: projects.post_message(student, p, "hi"),
        lambda: projects.add_progress(
            ctx["kumar"], p, {"work_completed": "x", "pending_work": "x", "issues_blockers": "None", "next_action": "x"}
        ),
        lambda: services.upload(student, p, ctx["semester"].checklist_items.get(), upload()),
    ):
        with pytest.raises(ActionNotAllowed):
            action()
    assert not FinalRanking.objects.filter(semester=ctx["semester"]).exists()
    before = {r.student.pk: r.score for r in rankings.compute(ctx["semester"]).students}
    years.set_ranking_weights(ctx["head"], ctx["semester"], 20, 40, 40)
    ctx["semester"].refresh_from_db()
    after = {r.student.pk: r.score for r in rankings.compute(ctx["semester"]).students}
    assert before.keys() == after.keys() and before != after


def test_final_approval_preserves_the_project_clock_and_recorded_due(ctx):
    release(ctx)
    project, semester = ctx["project"], ctx["semester"]
    rows = [
        {
            "id": milestone.pk,
            "name": milestone.name,
            "description": milestone.description,
            "deadline": timezone.localdate(milestone.default_deadline),
        }
        for milestone in semester.milestones.all()
    ]
    years.save_milestones(ctx["head"], semester, rows, start=timezone.localdate(), lead=7)
    student = ctx["students"][0]
    services.upload(student, project, semester.checklist_items.get(), upload())
    services.submit(student, project)
    approve_earlier_milestones(ctx)
    project.refresh_from_db()
    origin = (
        project.milestone_clock_origin,
        project.milestone_clock_anchor_sequence,
        project.milestone_clock_anchor_offset,
    )
    frames = list(project.milestone_clock_frames.values_list("pk", "revoked_at"))
    final = projects.milestone_rows(project)[-1]
    deadline = final.effective_deadline
    assert origin[0] is not None and len(frames) == 2

    services.approve(ctx["kumar"], project)
    final.refresh_from_db()
    project.refresh_from_db()
    assert not final.is_approved and final.effective_deadline == deadline
    assert (
        project.milestone_clock_origin,
        project.milestone_clock_anchor_sequence,
        project.milestone_clock_anchor_offset,
    ) == origin
    assert list(project.milestone_clock_frames.values_list("pk", "revoked_at")) == frames


def test_checklist_item_with_files_cannot_be_removed(ctx):
    release(ctx)
    item = ctx["semester"].checklist_items.get()
    services.upload(ctx["students"][0], ctx["project"], item, upload())
    with pytest.raises(ActionNotAllowed, match="Files are already submitted for Report"):
        years.save_final_submission(ctx["head"], ctx["semester"], datetime.date(2026, 12, 1), [])


def test_page_flow_and_file_access(client, ctx, make_faculty):
    release(ctx)
    p = ctx["project"]
    url = reverse("projects:detail", args=[p.pk]) + "?tab=final"
    client.force_login(ctx["students"][0])
    client.post(url, {"action": "upload", "item": ctx["semester"].checklist_items.get().pk, "file": upload()})
    client.post(url, {"action": "submit"})
    record = services.submission_for(p).files.get().file
    client.force_login(make_faculty("EMP4000").user)
    assert client.get(reverse("files:download", args=[record.pk])).status_code == 403
    client.force_login(ctx["kumar"])
    assert client.get(reverse("files:download", args=[record.pk])).status_code == 200
    page = client.get(url).content.decode()
    assert "Approve Project" in page
    approve_earlier_milestones(ctx)
    client.post(url, {"action": "approve"})
    p.refresh_from_db()
    assert p.is_completed


def test_deadline_and_pending_review_protect_incomplete_decision(ctx, make_user):
    p, student, mentor = ctx["project"], ctx["students"][0], ctx["kumar"]
    semester = ctx["semester"]
    SemesterProject.objects.filter(pk=semester.pk).update(final_submission_deadline=timezone.now())
    admin = make_user(roles=[roles.ADMIN])
    with pytest.raises(ActionNotAllowed, match="assigned Mentor"):
        services.mark_incomplete(admin, p, "Missing report")
    SemesterProject.objects.filter(pk=semester.pk).update(
        final_submission_deadline=timezone.now() + datetime.timedelta(days=1)
    )
    with pytest.raises(ActionNotAllowed, match="after the final submission deadline"):
        services.mark_incomplete(mentor, p, "Missing report")

    release(ctx)
    SemesterProject.objects.filter(pk=semester.pk).update(
        final_submission_deadline=timezone.now() - datetime.timedelta(days=1)
    )
    services.upload(student, p, semester.checklist_items.get(), upload())
    assert services.submit(student, p).is_late
    with pytest.raises(ActionNotAllowed, match="with the Mentor"):
        services.mark_incomplete(mentor, p, "Missing report")
    services.send_back(mentor, p, "Fix the references.")
    with pytest.raises(ActionNotAllowed, match="Enter a reason"):
        services.mark_incomplete(mentor, p, " ")
    issue = Challenge.objects.create(review=ctx["r1"], project=p, reviewer=ctx["shah"].faculty, original_trl=1)
    with pytest.raises(ActionNotAllowed, match="open Milestone/TRL challenge"):
        services.mark_incomplete(mentor, p, "Did not resubmit")
    issue.status = Challenge.Status.RESOLVED
    issue.save(update_fields=["status"])
    services.mark_incomplete(mentor, p, "Did not resubmit")
    p.refresh_from_db()
    assert p.status == "INCOMPLETE" and not p.is_completed
    assert not rankings.compute(semester).students
    assert len(rankings.compute(semester, "1").students) == 2
    for user in [*ctx["students"], ctx["head"]]:
        assert user.notifications.get(notification_type="final.incomplete").message == "Did not resubmit"
    with pytest.raises(ActionNotAllowed, match="incomplete and locked"):
        services.submit(student, p)
    services.reopen(ctx["head"], p, "Give the students the agreed extension")
    assert services.submit(student, p).status == "RESUBMITTED"


def test_admin_reopens_and_prior_files_and_decision_survive(client, ctx, make_user):
    release(ctx)
    p, student, mentor = ctx["project"], ctx["students"][0], ctx["kumar"]
    item = ctx["semester"].checklist_items.get()
    old_file = services.upload(student, p, item, upload("first.pdf"))
    services.submit(student, p)
    services.approve(mentor, p, "Accepted")
    with pytest.raises(ActionNotAllowed):
        services.reopen(mentor, p, "Typos")
    admin = make_user(roles=[roles.ADMIN])
    with pytest.raises(ActionNotAllowed, match="Enter a reason"):
        services.reopen(admin, p, "")
    reopened = services.reopen(admin, p, "Correct the report")
    assert reopened.status == "RETURNED" and reopened.approved_by is None
    audit = AuditLog.objects.get(action_code="final.reopen", entity_id=reopened.pk)
    assert audit.user == admin and audit.old_value["closing_note"] == "Accepted"
    assert audit.old_value["files"] == [old_file.pk]
    assert mentor.notifications.filter(notification_type="final.reopened").exists()
    services.upload(student, p, item, upload("corrected.pdf"))
    client.force_login(mentor)
    url = reverse("projects:detail", args=[p.pk]) + "?tab=final"
    assert "first.pdf" in client.get(url).content.decode()
    assert client.get(reverse("files:download", args=[old_file.pk])).status_code == 200
    assert services.submit(student, p).status == "RESUBMITTED"
    assert services.approve(mentor, p).status == "APPROVED"


def test_semester_closure_ranks_completed_projects_and_limits_history(client, mixed_ctx, section, make_user):
    ctx = mixed_ctx
    semester, p = ctx["semester"], ctx["project"]
    other = ctx["batches"][1]
    other_project = other.project
    projects.define(section["menon"], other_project, {"title": "Unsubmitted prototype"})
    SemesterProject.objects.filter(pk=semester.pk).update(
        final_submission_deadline=timezone.now() - datetime.timedelta(days=1)
    )
    services.mark_incomplete(section["menon"], other_project, "Required report was never submitted.")
    admin = make_user(roles=[roles.ADMIN])
    closure_url = reverse("years:closure", args=[semester.pk])
    client.force_login(admin)
    page = client.get(closure_url)
    assert page.context["has_blockers"]
    assert page.context["project_counts"] == {"all": 2, "pending": 1, "completed": 0, "incomplete": 1}
    assert "Review 1" in page.content.decode() and "0 of 1 sections released" in page.content.decode()
    incomplete_page = client.get(closure_url, {"projects": "incomplete"})
    assert "Required report was never submitted." in incomplete_page.content.decode()
    client.post(closure_url, {"confirm": "yes"})
    assert not FinalRanking.objects.filter(semester=semester).exists()

    student = ctx["students"][0]
    review_doc = ctx["r1"].documents.first()
    review_file = evals.upload(student, ctx["r1"], p.batch, review_doc, upload("review.pdf")).file
    release(ctx)
    final_file = services.upload(student, p, semester.checklist_items.get(), upload("original.pdf"))
    services.upload(student, p, semester.checklist_items.get(), upload("revised.pdf"))
    services.submit(student, p)
    services.approve(ctx["kumar"], p)
    assert client.get(closure_url).context["has_blockers"] is False
    client.post(closure_url)  # Missing the irreversible closure confirmation.
    semester.refresh_from_db()
    assert semester.status == "ACTIVE"
    client.post(closure_url, {"confirm": "yes"})
    semester.refresh_from_db()
    ranking = rankings.compute(semester)
    assert ranking.official and FinalRanking.objects.filter(semester=semester).exists()
    assert [row.batch.pk for row in ranking.batches] == [p.batch_id]
    assert {row.batch.pk for row in rankings.compute(semester, "1").batches} == {p.batch_id, other.pk}
    assert semester.academic_year.semesters.get(semester_no=2).status == "CONFIGURATION"

    detail = reverse("projects:detail", args=[p.pk])
    other_detail = reverse("projects:detail", args=[other_project.pk])
    client.force_login(student)
    assert client.get(detail).status_code == 403
    assert client.get(reverse("files:download", args=[final_file.pk])).status_code == 403
    assert client.get(reverse("files:download", args=[review_file.pk])).status_code == 403
    assert not client.get(reverse("dashboard:home")).context["member"]
    assert "Score " in client.get(reverse("notifications:list")).content.decode()
    assert not student.notifications.get(notification_type="semester.final_outcome").link
    missing_student = other.leader.user
    assert missing_student.notifications.get(notification_type="semester.final_outcome").message == "Incomplete."
    client.force_login(ctx["shah"])
    assert client.get(detail).status_code == 403
    client.force_login(ctx["kumar"])
    assert client.get(detail).status_code == 200 and client.get(other_detail).status_code == 403
    assert client.get(reverse("files:download", args=[final_file.pk])).status_code == 200
    historical = client.get(reverse("rankings:index"), {"semester": semester.pk, "stage": "1"})
    assert {row.batch.pk for row in historical.context["rows"]} == {p.batch_id}
    report = client.get(reverse("reports:titles"), {"semester": semester.pk})
    assert "Unsubmitted prototype" not in report.content.decode()

    client.force_login(admin)
    assert client.get(other_detail).status_code == 200
    report = client.get(reverse("reports:projects", args=[semester.pk]))
    assert "Incomplete" in report.content.decode()
    client.post(closure_url, {"confirm": "yes"})
    assert student.notifications.filter(notification_type="semester.final_outcome").count() == 1
    with pytest.raises(ActionNotAllowed, match="not active"):
        services.reopen(admin, p, "After closure")
    with pytest.raises(ActionNotAllowed, match="can no longer be changed"):
        years.set_ranking_weights(ctx["head"], semester, 20, 40, 40)


def test_completion_lists_mandatory_milestones_and_still_allows_submission(ctx):
    from apps.years.models import DeliverableRequirement

    release(ctx)
    project, student = ctx["project"], ctx["students"][0]
    definition = ctx["semester"].milestones.order_by("sequence_no")[1]
    DeliverableRequirement.objects.create(
        definition=definition, sequence_no=1, name="Design diagram", kind="FILE", required=True
    )
    services.upload(student, project, ctx["semester"].checklist_items.get(), upload())
    services.submit(student, project)
    with pytest.raises(ActionNotAllowed, match="Design diagram"):
        services.approve(ctx["kumar"], project, "Ready")
    services.send_back(ctx["kumar"], project, "The design diagram is still outstanding.")
    services.mark_incomplete(ctx["kumar"], project, "Stopped before the design diagram.")
    project.refresh_from_db()
    assert project.status == "INCOMPLETE"


def test_an_exception_counts_as_approval_for_completion(ctx):
    from apps.years.models import DeliverableRequirement

    release(ctx)
    project, student = ctx["project"], ctx["students"][0]
    for row in projects.milestone_rows(project):
        DeliverableRequirement.objects.create(
            definition=row.definition,
            sequence_no=1,
            name=f"Evidence {row.definition.sequence_no}",
            kind="URL",
            required=True,
        )
        projects.approve_milestone(ctx["kumar"], row, exception_reason="Accepted without the file.")
    services.upload(student, project, ctx["semester"].checklist_items.get(), upload())
    services.submit(student, project)
    services.approve(ctx["kumar"], project, "Complete with exceptions")
    project.refresh_from_db()
    assert project.status == "COMPLETED"


def test_review_free_semester_requires_opt_in_and_warns_at_closure(client, batch, section, head, semester, file_root):
    for review in semester.reviews.order_by("-number"):
        review_services.remove_review(head, review)
    project, student = batch.project, batch.leader.user
    item = semester.checklist_items.get()
    checklist = [{"id": item.pk, "item_name": item.item_name, "required": True}]
    deadline = timezone.localdate() - datetime.timedelta(days=1)
    with pytest.raises(ActionNotAllowed, match="the final review"):
        services.upload(student, project, item, upload())
    with pytest.raises(ActionNotAllowed, match="Set a final submission deadline"):
        years.save_final_submission(head, semester, None, checklist)

    client.force_login(head)
    setup = reverse("years:semester", args=[semester.pk, "submission"])
    data = {
        "deadline": deadline.isoformat(),
        "no_reviews_planned": "on",
        "c-TOTAL_FORMS": "1",
        "c-INITIAL_FORMS": "1",
        "c-0-id": item.pk,
        "c-0-item_name": item.item_name,
        "c-0-required": "on",
    }
    assert client.post(setup, data).status_code == 302
    semester.refresh_from_db()
    assert semester.no_reviews_planned
    with pytest.raises(ActionNotAllowed, match="Clear No reviews planned"):
        review_services.add_review(head, semester)
    years.save_final_submission(head, semester, deadline, checklist, no_reviews_planned=False)
    with pytest.raises(ActionNotAllowed, match="the final review"):
        services.upload(student, project, item, upload())

    client.post(setup, data)
    services.upload(student, project, item, upload())
    with pytest.raises(ActionNotAllowed, match="review plan is locked"):
        years.save_final_submission(head, semester, deadline, checklist, no_reviews_planned=False)
    assert services.submit(student, project).is_late
    services.approve(section["kumar"], project)

    url = reverse("years:closure", args=[semester.pk])
    page = client.get(url).content.decode()
    assert "No final rankings without reviews." in page and "Ready to close" in page
    client.post(url, {"confirm": "yes"})
    semester.refresh_from_db()
    assert semester.status == "ACTIVE"
    client.post(url, {"confirm": "yes", "confirm_warnings": "yes"})
    semester.refresh_from_db()
    assert semester.is_closed and not rankings.compute(semester).students
    notice = student.notifications.get(notification_type="semester.final_outcome")
    assert notice.message == "Completed."
