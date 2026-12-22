import datetime
from decimal import Decimal

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.batches import services as batches
from apps.core import roles
from apps.core.permissions import ActionNotAllowed, can
from apps.evaluations import services
from apps.reviews import scheduling
from apps.reviews import services as review_services
from apps.reviews.models import Review, ReviewDocument
from conftest import mark_published


def enr(o, *rolls):
    return [o.enrollments.get(student__roll_number=r).pk for r in rolls]


@pytest.fixture
def published(section, head, make_faculty, semester, file_root):
    """Review 1 published for Batch 1 (Kumar; 22CS001–003), Reviewer Shah, deadline far ahead."""
    o = section["offering"]
    b1 = batches.create_batch(section["kumar"], o, 1, enr(o, "22CS001", "22CS002", "22CS003"), enr(o, "22CS001")[0])
    batches.create_batch(section["menon"], o, 2, enr(o, "22CS004", "22CS005", "22CS006"), enr(o, "22CS004")[0])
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
    ReviewDocument.objects.create(review=r1, order=1, name="Slides", required=True)
    ReviewDocument.objects.create(review=r1, order=2, name="Demo video", required=False)
    scheduling.assign_reviewer(head, r1, b1, shah)
    mark_published(r1)
    r1.refresh_from_db()
    return {
        "r1": r1,
        "b1": b1,
        "shah": shah.user,
        "kumar": section["kumar"],
        "o": o,
        "students": [s.user for s in section["students"][:3]],
    }


def full_marks(evaluation, overrides=None, absent=()):
    marks = {}
    members = services.members(evaluation.batch)
    for s in evaluation.rubric.sections.all():
        for c in s.criteria.all():
            if s.kind == "GROUP":
                marks[(c.pk, None)] = c.max_marks
            else:
                for m in members:
                    marks[(c.pk, m.pk)] = c.max_marks
    marks.update(overrides or {})
    return marks


def upload(name="slides.pdf", body=b"v1"):
    return SimpleUploadedFile(name, body, content_type="application/pdf")


def test_students_upload_versions_and_staff_can_open_them(client, published):
    p, doc = published, published["r1"].documents.get(name="Slides")
    assert services.missing_documents(p["r1"], p["b1"]) == ["Slides"]  # optional video not listed
    v1 = services.upload(p["students"][0], p["r1"], p["b1"], doc, upload())
    v2 = services.upload(p["students"][1], p["r1"], p["b1"], doc, upload(body=b"v2"))
    assert (v1.version_no, v2.version_no) == (1, 2) and services.missing_documents(p["r1"], p["b1"]) == []
    for user, status in [(p["kumar"], 200), (p["shah"], 200), (p["students"][2], 200)]:
        client.force_login(user)
        assert client.get(reverse("files:download", args=[v2.file_id])).status_code == status
    with pytest.raises(ActionNotAllowed):
        services.upload(p["kumar"], p["r1"], p["b1"], doc, upload())


def test_only_the_assigned_evaluator_starts_an_evaluation(published, section):
    p = published
    assert services.get_or_start(p["kumar"], p["r1"], p["b1"], "MENTOR").evaluator.user == p["kumar"]
    with pytest.raises(ActionNotAllowed, match="not the evaluator"):
        services.get_or_start(section["menon"], p["r1"], p["b1"], "MENTOR")
    with pytest.raises(ActionNotAllowed, match="not the evaluator"):
        services.get_or_start(p["kumar"], p["r1"], p["b1"], "REVIEWER")


def test_marks_must_be_whole_numbers_within_maximum(published):
    p = published
    ev = services.get_or_start(p["kumar"], p["r1"], p["b1"], "MENTOR")
    crit = ev.rubric.sections.get(code="M2").criteria.first()  # max 5
    for bad, message in [("4.5", "whole numbers"), ("-1", "from 0"), ("6", "maximum is 5")]:
        with pytest.raises(ActionNotAllowed, match=message):
            services.save_draft(p["kumar"], ev, {(crit.pk, None): bad}, [])
    services.save_draft(p["kumar"], ev, {(crit.pk, None): "4"}, [])
    assert services.missing_marks(ev) == 3 + 3 * 4  # 3 more group marks, 4 individual × 3 students


def test_submit_scores_locks_and_records_files(published):
    p = published
    doc = p["r1"].documents.get(name="Slides")
    services.upload(p["students"][0], p["r1"], p["b1"], doc, upload())
    ev = services.get_or_start(p["shah"], p["r1"], p["b1"], "REVIEWER")
    rohan = services.members(p["b1"])[2]
    with pytest.raises(ActionNotAllowed, match="required marks are missing"):
        services.submit(p["shah"], ev, {}, [])
    services.submit(p["shah"], ev, full_marks(ev), [rohan.pk], "Good work")
    ev.refresh_from_db()
    assert ev.status == "SUBMITTED" and ev.submitted_by == p["shah"]
    scores = {s.member.pk: s for s in services.student_scores(ev)}
    assert scores[rohan.pk].absent and scores[rohan.pk].scaled == Decimal(
        "4"
    )  # 18/30 × 6 = 3.6, rounded to whole (D-06)
    assert {s.scaled for k, s in scores.items() if k != rohan.pk} == {Decimal("6")}
    assert ev.evaluated_files.get().version.version_no == 1
    services.upload(p["students"][1], p["r1"], p["b1"], doc, upload(body=b"new"))  # still allowed
    assert ev.evaluated_files.get().version.version_no == 1  # evaluation keeps what it assessed
    with pytest.raises(ActionNotAllowed, match="submitted and locked"):
        services.save_draft(p["shah"], ev, {}, [])


def test_deadline_blocks_then_head_extends_or_reopens(published, head):
    p = published
    ev = services.get_or_start(p["kumar"], p["r1"], p["b1"], "MENTOR")
    Review.objects.filter(pk=p["r1"].pk).update(evaluation_deadline=timezone.now() - datetime.timedelta(days=1))
    ev.refresh_from_db()
    with pytest.raises(ActionNotAllowed, match="deadline .* has passed"):
        services.save_draft(p["kumar"], ev, {}, [])
    services.extend_deadline(head, ev.review, datetime.date(2099, 6, 1))
    ev.refresh_from_db()
    services.submit(p["kumar"], ev, full_marks(ev), [])
    with pytest.raises(ActionNotAllowed):
        services.reopen(p["kumar"], ev, datetime.date(2099, 6, 2))  # Mentors cannot reopen
    services.reopen(head, ev, datetime.date(2099, 6, 2))
    ev.refresh_from_db()
    assert ev.status == "REOPENED"
    services.submit(p["kumar"], ev, full_marks(ev), [])
    assert AuditLog.objects.filter(action_code="evaluation.resubmit").exists()


def test_reviewer_change_passes_draft_but_not_after_submission(published, head, make_faculty):
    p = published
    ev = services.get_or_start(p["shah"], p["r1"], p["b1"], "REVIEWER")
    services.save_draft(p["shah"], ev, {}, [], "half way")
    das = make_faculty("EMP3001", roles=[roles.REVIEWER])
    scheduling.assign_reviewer(head, p["r1"], p["b1"], das)
    ev = services.get_or_start(das.user, p["r1"], p["b1"], "REVIEWER")
    assert ev.remarks == "half way" and ev.started_by == p["shah"] and ev.evaluator == das  # BR-181..BR-183
    services.submit(das.user, ev, full_marks(ev), [])
    with pytest.raises(ActionNotAllowed, match="already submitted"):
        scheduling.assign_reviewer(head, p["r1"], p["b1"], p["shah"].faculty)


def test_who_sees_which_marks(published, head, section):
    p = published
    mentor_ev = services.get_or_start(p["kumar"], p["r1"], p["b1"], "MENTOR")
    reviewer_ev = services.get_or_start(p["shah"], p["r1"], p["b1"], "REVIEWER")
    assert not can(p["shah"], "evaluation.view", mentor_ev)  # never, BR-184
    assert not can(p["kumar"], "evaluation.view", reviewer_ev)  # not before submission
    services.submit(p["shah"], reviewer_ev, full_marks(reviewer_ev), [])
    services.submit(p["kumar"], mentor_ev, full_marks(mentor_ev), [])
    reviewer_ev.refresh_from_db()
    mentor_ev.refresh_from_db()
    assert can(p["kumar"], "evaluation.view", reviewer_ev)  # BR-185
    assert not can(p["shah"], "evaluation.view", mentor_ev)  # still never
    assert can(head, "evaluation.view", mentor_ev) and can(section["menon"], "evaluation.view", mentor_ev)
    assert not can(p["students"][0], "evaluation.view", mentor_ev)  # until release


def test_pages(client, published, head):
    p = published
    client.force_login(p["kumar"])
    assert "Batch 1" in client.get(reverse("evaluations:list")).content.decode()
    url = reverse("evaluations:form", args=[p["r1"].pk, p["b1"].pk, "mentor"])
    page = client.get(url).content.decode()
    assert "M1 · Individual Evaluation" in page and "data-eval-submit hidden" in page
    ev = services.get_or_start(p["kumar"], p["r1"], p["b1"], "MENTOR")
    crit = ev.rubric.sections.get(code="M2").criteria.first()
    resp = client.post(url, {"action": "save", f"m-{crit.pk}-g": "3"}, HTTP_X_AUTOSAVE="1")
    assert resp.json()["ok"] and ev.marks.get().score == 3
    resp = client.post(url, {"action": "save", f"m-{crit.pk}-g": "9"}, HTTP_X_AUTOSAVE="1")
    assert resp.status_code == 400 and "maximum is 5" in resp.json()["error"]
    client.force_login(p["shah"])
    assert client.get(url).status_code == 403  # Reviewer cannot open the Mentor's evaluation
    client.force_login(head)
    assert "pending" in client.get(reverse("evaluations:progress", args=[p["r1"].pk])).content.decode()
    client.force_login(p["students"][0])
    tab = client.get(reverse("projects:detail", args=[p["b1"].project.pk]) + "?tab=reviews").content.decode()
    assert "Slides" in tab and "Upload" in tab


def test_mentor_sees_reviewer_absence_and_decides_separately(client, published):
    p = published
    reviewer_ev = services.get_or_start(p["shah"], p["r1"], p["b1"], "REVIEWER")
    rohan = services.members(p["b1"])[2]
    services.save_draft(p["shah"], reviewer_ev, {}, [rohan.pk])  # draft only, no marks yet
    assert services.absent_at_review(p["r1"], p["b1"]) == {rohan.pk}
    client.force_login(p["kumar"])
    page = client.get(reverse("evaluations:form", args=[p["r1"].pk, p["b1"].pk, "mentor"])).content.decode()
    assert "AB at review" in page
    mentor_ev = services.get_or_start(p["kumar"], p["r1"], p["b1"], "MENTOR")
    services.submit(p["kumar"], mentor_ev, full_marks(mentor_ev), [])  # Mentor keeps Rohan present
    scores = {s.member.pk: s for s in services.student_scores(mentor_ev)}
    assert not scores[rohan.pk].absent and scores[rohan.pk].scaled == Decimal("4")


def test_evaluations_open_as_soon_as_the_schedule_is_published(published):
    p = published
    assert p["r1"].status == "PUBLISHED"
    ev = services.get_or_start(p["kumar"], p["r1"], p["b1"], "MENTOR")  # no wait for the session date
    assert can(p["kumar"], "evaluation.edit", ev)


def test_the_worklist_finds_missing_documents_for_every_row_at_once(published, django_assert_max_num_queries):
    p = published
    b2 = p["o"].batches.get(number=2)
    rows = [{"review": p["r1"], "batch": p["b1"]}, {"review": p["r1"], "batch": b2}]
    services.upload(p["students"][0], p["r1"], p["b1"], p["r1"].documents.get(name="Slides"), upload())
    with django_assert_max_num_queries(2):
        missing = services.missing_documents_bulk(rows)
    assert missing == [services.missing_documents(r["review"], r["batch"]) for r in rows] == [[], ["Slides"]]


def test_progress_list_filters_by_section_and_never_says_pending_without_a_reviewer(client, published, head):
    from apps.batches.models import Batch

    p = published
    url = reverse("evaluations:progress", args=[p["r1"].pk])
    client.force_login(head)
    page = client.get(url)
    assert page.context["filters"]["year"] == str(p["b1"].offering.year_id)  # opens on the first Year
    total = Batch.objects.filter(offering__semester=p["r1"].semester).count()
    assert page.context["total"] == total
    html = client.get(url, {"year": "all", "sec": p["b1"].offering.section_id}).content.decode()
    assert "Batch 1" in html and "Batch 2" in html
    # Batch 2 has no Reviewer: that cell says so instead of showing a "Not started" badge.
    assert html.count("No Reviewer assigned") == 1 and html.count(">Not started</span>") == 3
