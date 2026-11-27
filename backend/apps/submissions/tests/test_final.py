import datetime

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone

from apps.batches import services as batches
from apps.core import roles
from apps.core.permissions import ActionNotAllowed
from apps.disputes.models import Challenge
from apps.evaluations import services as evals
from apps.projects import services as projects
from apps.rankings import services as rankings
from apps.rankings.models import FrozenScore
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


@pytest.fixture
def ctx(section, head, make_faculty, semester, file_root):
    """Only Review 1 in the semester; Batch 1 (Kumar: 001, 002) evaluated in full."""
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
    for kind, user in (("MENTOR", section["kumar"]), ("REVIEWER", shah.user)):
        ev = evals.get_or_start(user, r1, b1, kind)
        evals.submit(user, ev, full(ev), [])
    students = [m.enrollment.student.user for m in b1.members.all()]
    return {
        "o": o,
        "b1": b1,
        "r1": r1,
        "project": b1.project,
        "kumar": section["kumar"],
        "shah": shah.user,
        "students": students,
        "head": head,
        "semester": semester,
    }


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
    with pytest.raises(ActionNotAllowed, match="challenge is open"):
        services.approve(ctx["kumar"], p)


def test_approval_completes_locks_and_freezes(ctx):
    release(ctx)
    p, student = ctx["project"], ctx["students"][0]
    services.upload(student, p, ctx["semester"].checklist_items.get(), upload())
    services.submit(student, p)
    with pytest.raises(ActionNotAllowed):
        services.approve(ctx["shah"], p)  # Reviewers cannot approve
    with pytest.raises(ActionNotAllowed, match="Approve M1–M2 first"):
        services.approve(ctx["kumar"], p)
    approve_earlier_milestones(ctx)
    services.approve(ctx["kumar"], p)
    p.refresh_from_db()
    assert p.status == "COMPLETED" and p.completed_at
    assert services.missing_items(services.submission_for(p)) == []
    rows = projects.milestone_rows(p)
    assert rows[-1].is_approved  # last milestone completed with the approval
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
    frozen = FrozenScore.objects.filter(project=p)
    assert frozen.count() == 2
    before = {r.student.pk: r.score for r in rankings.compute(ctx["semester"]).students}
    years.set_ranking_weights(ctx["head"], ctx["semester"], 20, 40, 40)  # later changes do not move frozen scores
    after = {r.student.pk: (r.score, r.frozen) for r in rankings.compute(ctx["semester"]).students}
    assert all(after[k] == (v, True) for k, v in before.items())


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
    assert "Approve and Complete Project" in page
    approve_earlier_milestones(ctx)
    client.post(url, {"action": "approve"})
    p.refresh_from_db()
    assert p.is_completed
