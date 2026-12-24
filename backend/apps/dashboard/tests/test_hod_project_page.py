"""HoD Sections plan, task 2: the existing project page, opened read-only by an HoD."""

import datetime
import re

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.core import roles
from apps.dashboard.tests.hod_fixtures import cse_hod, ece_hod, remove_branches  # noqa: F401  (fixtures)
from apps.dashboard.tests.test_dashboards import page, run, submit  # noqa: F401  (fixture)
from apps.files import services as file_services
from apps.projects import problem_views
from apps.projects.models import DiscussionPost, MilestoneProgress, ProgressComment, ProgressLog
from apps.projects.tests.test_deliverable_review_fixes import _progress, _requirement, _submit
from apps.years.models import AcademicYear, SemesterProject

pytestmark = pytest.mark.usefixtures("file_root")


def _url(project, tab=None):
    url = reverse("projects:detail", args=[project.pk])
    return f"{url}?tab={tab}" if tab else url


def _tabs(response):
    return [key for key, _ in response.context["tabs"]]


def _post_forms(html):
    return re.findall(r'<form[^>]*method="post"[^>]*>', html)


def test_hod_opens_every_tab_of_a_permitted_project_read_only(client, run, cse_hod):  # noqa: F811
    project = run["b1"].project
    page(client, run["head"], roles.HEAD)
    head_tabs = _tabs(client.get(_url(project)))
    page(client, cse_hod, roles.HOD)
    response = client.get(_url(project))
    assert response.status_code == 200
    assert _tabs(response) == head_tabs  # every tab the Head of Projects sees
    logout = reverse("accounts:logout")
    for tab in head_tabs:
        response = client.get(_url(project, tab))
        assert response.status_code == 200, tab
        html = response.content.decode()
        # No action on the project of any kind: bookmarking and following are the HoD's own.
        assert all(f'action="{logout}"' in form or 'id="saved-form"' in form for form in _post_forms(html)), tab
        assert [i["label"] for i in response.context["menu"] if i["active"]] == ["Dashboard"], tab
    offering = run["b1"].offering
    back = f"{reverse('dashboard:hod_section', args=[offering.pk])}?batch={run['b1'].pk}#batch-{run['b1'].pk}"
    assert f'<a href="{back}">‹ IV Year · CSE · Section II</a>' in html


def test_hod_cannot_open_projects_outside_scope(client, run, ece_hod):  # noqa: F811
    page(client, ece_hod, roles.HOD)
    assert client.get(_url(run["b1"].project)).status_code == 403
    assert client.get(_url(run["b1"].project, "progress")).status_code == 403


def test_completed_semester_this_year_opens_and_last_year_is_refused(client, run, semester, cse_hod):  # noqa: F811
    project = run["b1"].project
    page(client, cse_hod, roles.HOD)
    SemesterProject.objects.filter(pk=semester.pk).update(status=SemesterProject.Status.COMPLETED)
    for tab in ("overview", "progress", "discussion", "reviews"):
        assert client.get(_url(project, tab)).status_code == 200, tab
    AcademicYear.objects.filter(pk=semester.academic_year_id).update(status=AcademicYear.Status.ARCHIVED)
    assert client.get(_url(project)).status_code == 403


def _snapshot(project):
    project.refresh_from_db()
    return (
        project.title,
        project.current_trl,
        project.status,
        list(MilestoneProgress.objects.filter(project=project).values_list("status", "effective_deadline")),
        ProgressLog.objects.filter(project=project).count(),
        ProgressComment.objects.count(),
        DiscussionPost.objects.filter(project=project).count(),
        AuditLog.objects.count(),
    )


def test_every_project_post_is_refused_for_hod(client, run, cse_hod):  # noqa: F811
    b1 = run["b1"]
    project = b1.project
    progress = _progress(b1)
    log = ProgressLog.objects.create(project=project, mentor=run["kumar"].faculty, work_completed="x", pending_work="y")
    page(client, cse_hod, roles.HOD)
    before = _snapshot(project)
    actions = [
        "profile",
        "approve_up_to",
        "approve_milestone",
        "revoke_milestone",
        "note",
        "extend",
        "trl",
        "add_progress",
        "edit_progress",
        "correct_attendance",
        "withdraw_progress",
        "comment",
        "post",
        "venue",
        *sorted(problem_views.ACTIONS),
    ]
    data = {
        "progress": progress.pk,
        "log": log.pk,
        "level": 5,
        "text": "HoD was here",
        "title": "Changed by HoD",
        "new_deadline": "2099-01-01",
        "reason": "x",
        "note": "x",
    }
    for action in actions:
        response = client.post(_url(project), {**data, "action": action})
        assert response.status_code in (302, 403, 404), action
    for tab, action in (("reviews", "upload"), ("final", "upload"), ("final", "send_back"), ("final", "approve")):
        response = client.post(_url(project, tab), {"action": action, "comment": "x", "remarks": "x"})
        assert response.status_code in (302, 403, 404), (tab, action)
    assert _snapshot(project) == before


def test_released_marks_show_and_unreleased_do_not(client, run, cse_hod):  # noqa: F811
    from apps.results import services as results

    for b, mentor in ((run["b1"], run["kumar"]), (run["b2"], run["menon"])):
        submit(mentor, run["r1"], b, "MENTOR")
        submit(run["shah"], run["r1"], b, "REVIEWER")
    page(client, cse_hod, roles.HOD)
    response = client.get(_url(run["b1"].project, "reviews"))
    assert response.context["result_items"] == [] and "/ 10" not in response.content.decode()
    results.release(run["head"], run["r1"], run["o"])
    response = client.get(_url(run["b1"].project, "reviews"))
    (item,) = response.context["result_items"]
    assert item["review"] == run["r1"] and response.context["include_mentor"]  # Mentor marks too, as the Head sees
    html = response.content.decode()
    assert "/ 10" in html and "Mentor marks are not shown" not in html


def _pdf(name):
    return SimpleUploadedFile(name, b"%PDF-1.4 hod", content_type="application/pdf")


def _files_of_one_project(run, semester):  # noqa: F811  (`run` is the fixture's value)
    """One file of every kind that belongs to Batch 1's project (IV CSE II)."""
    from apps.achievements.models import Achievement
    from apps.evaluations import services as evaluations
    from apps.reviews.models import ReviewDocument
    from conftest import submit_final

    b1, head = run["b1"], run["head"]
    leader = b1.leader.user
    progress, _, submission = _submit(b1, leader)
    milestone_file = submission.items.first().file
    template = file_services.store(_pdf("guide.pdf"), head, "milestone-templates")
    _requirement(progress.definition, name="Guide", sequence_no=2, template=template, required=False)
    r1 = run["r1"]
    document = ReviewDocument.objects.create(review=r1, order=1, name="Slides")  # the review is already published
    review_file = evaluations.upload(leader, r1, b1, document, _pdf("slides.pdf")).file
    final = submit_final({**run, "semester": semester}, b1)
    final_file = final.files.first().file
    proof = file_services.store(_pdf("certificate.pdf"), leader, "achievement-proofs")
    Achievement.objects.create(
        kind=Achievement.Kind.COMPETITION,
        scope=Achievement.Scope.PROJECT,
        status=Achievement.Status.VERIFIED,
        project=b1.project,
        academic_year=semester.academic_year,
        title="Smart India Hackathon",
        achieved_on=datetime.date(2026, 9, 1),
        proof_file=proof,
        submitted_by=leader,
    )
    photo = file_services.store(SimpleUploadedFile("p.jpg", b"\xff\xd8\xff jpg", "image/jpeg"), head, "profile-photos")
    student = b1.leader
    student.photo = photo
    student.save(update_fields=["photo"])
    return {
        "milestone-files": milestone_file,
        "milestone-templates": template,
        "review-files": review_file,
        "final-submissions": final_file,
        "achievement-proofs": proof,
        "profile-photos": photo,
    }


def test_hod_opens_each_file_kind_of_a_permitted_project_only(client, run, semester, cse_hod, ece_hod):  # noqa: F811
    files = _files_of_one_project(run, semester)
    page(client, cse_hod, roles.HOD)
    for kind, record in files.items():
        assert record.area == kind
        assert client.get(reverse("files:download", args=[record.pk])).status_code == 200, kind
    page(client, ece_hod, roles.HOD)
    for kind, record in files.items():
        if kind == "milestone-templates":
            continue  # a semester's template is shared by every Batch in it, ECE included
        assert client.get(reverse("files:download", args=[record.pk])).status_code == 403, kind


def test_a_handover_refuses_the_project_page_and_files_at_once(client, run, semester, cse_hod):  # noqa: F811
    files = _files_of_one_project(run, semester)
    page(client, cse_hod, roles.HOD)
    assert client.get(_url(run["b1"].project)).status_code == 200
    remove_branches(cse_hod)
    assert client.get(_url(run["b1"].project)).status_code == 403
    for kind, record in files.items():
        assert client.get(reverse("files:download", args=[record.pk])).status_code == 403, kind
