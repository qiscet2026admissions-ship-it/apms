import datetime

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.batches import services as batches
from apps.core import roles
from apps.core.permissions import ActionNotAllowed
from apps.notifications.models import Notification
from apps.projects import policies, problem, services
from apps.projects.models import Project
from apps.years import services as years


@pytest.fixture
def project(batch):
    return batch.project


def student(section, roll):
    return next(s for s in section["students"] if s.roll_number == roll).user


def test_every_batch_gets_a_project(project):
    assert project.current_trl == 1 and project.status == "ACTIVE"
    assert [r.definition.sequence_no for r in services.milestone_rows(project)] == [1, 2, 3]


def test_empty_batch_can_be_deleted_but_not_with_work(section, batch):
    services.set_trl(section["kumar"], batch.project, 3)
    with pytest.raises(ActionNotAllowed, match="already has project work"):
        batches.delete_batch(section["kumar"], batch)
    services.set_trl(section["kumar"], batch.project, 1)
    batches.delete_batch(section["kumar"], batch)
    assert not Project.objects.exists()


def test_mentor_defines_problem_with_history(section, project):
    services.define(
        section["kumar"], project, {"title": "Smart Irrigation", "description": "Sensors", "objectives": "A"}
    )
    project.refresh_from_db()
    assert project.title == "Smart Irrigation"
    version = project.problem_versions.get()
    assert version.kind == "DEFINE" and version.sections == ["title", "description", "objectives"]
    assert not project.definition_changes.exists()  # the field ledger is history only
    with pytest.raises(ActionNotAllowed, match="Only the Batch's Mentor"):
        services.define(section["menon"], project, {"title": "X"})


def test_student_proposal_needs_mentor_approval(section, project):
    services.define(section["kumar"], project, {"title": "Old title", "description": "D", "objectives": "O"})
    priya = student(section, "22CS001")  # the Batch Leader
    problem.start_revision(priya, project)
    problem.save_draft(priya, project, {"title": "New title"})
    submission = problem.submit(priya, project)
    project.refresh_from_db()
    assert project.title == "Old title"  # BR-82
    assert Notification.objects.filter(user=section["kumar"], notification_type="project.proposal").exists()
    problem.decide(section["kumar"], project, submission.pk, "approve")
    project.refresh_from_db()
    assert project.title == "New title"
    with pytest.raises(ActionNotAllowed):
        problem.save_draft(student(section, "22CS004"), project, {"title": "Not my Batch"})


def test_milestones_in_order_including_the_last(section, project, monkeypatch):
    m1, m2, m3 = services.milestone_rows(project)
    now = m2.effective_deadline + datetime.timedelta(seconds=1)
    monkeypatch.setattr(timezone, "now", lambda: now)
    kumar = section["kumar"]
    with pytest.raises(ActionNotAllowed, match="Approve M1 first"):
        services.approve_milestone(kumar, m2)
    services.approve_milestone(kumar, m1)
    services.approve_milestone(kumar, m2)
    with pytest.raises(ActionNotAllowed, match="Revoke M2 first"):
        services.revoke_milestone(kumar, m1, "Returned to pending")
    services.approve_milestone(kumar, m3)
    assert all(row.is_approved for row in services.milestone_rows(project))
    services.revoke_milestone(kumar, m3, "Returned to pending")
    services.revoke_milestone(kumar, m2, "Returned to pending")
    assert [r.display for r in services.milestone_rows(project)] == ["Approved", "Overdue", "Not started"]


def test_overdue_is_derived_and_late_approval_allowed(section, project, monkeypatch):
    deadline = project.semester.milestones.first().default_deadline
    now = deadline + datetime.timedelta(seconds=1)
    monkeypatch.setattr(timezone, "now", lambda: now)
    m1 = services.milestone_rows(project)[0]
    assert m1.display == "Overdue"
    services.approve_milestone(section["kumar"], m1)
    m1.refresh_from_db()
    assert m1.status == "APPROVED" and m1.approved_late


def test_students_add_notes_others_cannot_approve(section, project):
    m1 = services.milestone_rows(project)[0]
    services.save_note(student(section, "22CS002"), m1, "Topic chosen")
    m1.refresh_from_db()
    assert m1.student_note == "Topic chosen"
    with pytest.raises(ActionNotAllowed):
        services.approve_milestone(student(section, "22CS002"), m1)
    with pytest.raises(ActionNotAllowed):
        services.approve_milestone(section["menon"], m1)


def test_extensions_for_one_batch_or_everyone(section, head, project):
    o = section["offering"]
    other = batches.create_batch(
        section["menon"],
        o,
        2,
        [o.enrollments.get(student__roll_number=r).pk for r in ("22CS004", "22CS005")],
        o.enrollments.get(student__roll_number="22CS004").pk,
    ).project
    m1 = services.milestone_rows(project)[0]
    services.ensure_progress(other)
    services.extend_deadline(head, m1.definition, datetime.date(2026, 12, 1), project)
    services.extend_deadline(head, m1.definition, datetime.date(2026, 12, 20))
    mine = project.milestones.get(definition=m1.definition)
    theirs = other.milestones.get(definition=m1.definition)
    assert timezone.localtime(mine.effective_deadline).date() == datetime.date(2026, 12, 1)  # own extension wins
    assert timezone.localtime(theirs.effective_deadline).date() == datetime.date(2026, 12, 20)
    with pytest.raises(ActionNotAllowed):
        services.extend_deadline(section["kumar"], m1.definition, datetime.date(2027, 1, 1), project)


def test_trl_free_movement_and_blockers(section, project, monkeypatch):
    services.set_trl(section["kumar"], project, 6)
    services.set_trl(section["kumar"], project, 2)
    assert project.current_trl == 2
    with pytest.raises(ActionNotAllowed):
        services.set_trl(section["kumar"], project, 10)
    monkeypatch.setattr(policies, "trl_blockers", [lambda p: "A Milestone/TRL challenge is open."])
    with pytest.raises(ActionNotAllowed, match="challenge is open"):
        services.set_trl(section["kumar"], project, 3)


def test_completed_projects_are_locked(section, project):
    Project.objects.filter(pk=project.pk).update(status="COMPLETED")
    project.refresh_from_db()
    with pytest.raises(ActionNotAllowed, match="completed and locked"):
        services.set_trl(section["kumar"], project, 4)


def test_who_can_open_the_project(client, section, project, make_student, make_faculty, make_user):
    url = reverse("projects:detail", args=[project.pk])
    for user, status in [
        (student(section, "22CS001"), 200),
        (student(section, "22CS004"), 403),  # same Section, other Batch
        (section["menon"], 200),  # same-Section Mentor, read only
        (make_faculty("EMP4000").user, 403),
        (make_user(roles=[roles.HEAD]), 200),
    ]:
        client.force_login(user)
        assert client.get(url).status_code == status, user


def test_student_my_project_and_page_actions(client, section, project):
    priya = student(section, "22CS001")
    client.force_login(priya)
    assert client.get(reverse("projects:mine")).url == reverse("projects:detail", args=[project.pk])
    client.force_login(section["kumar"])
    m1 = services.milestone_rows(project)[0]
    client.post(
        reverse("projects:detail", args=[project.pk]) + "?tab=milestones",
        {"action": "approve_milestone", "progress": m1.pk},
    )
    m1.refresh_from_db()
    assert m1.is_approved
    page = client.get(reverse("projects:detail", args=[project.pk]) + "?tab=trl")
    assert "Update TRL" in page.content.decode()
    client.force_login(section["menon"])
    page = client.get(reverse("projects:detail", args=[project.pk]) + "?tab=trl")
    assert "Update TRL" not in page.content.decode()


# ------------------------------------------------- editing after activation


def rows_of(semester):
    return [
        {
            "id": m.pk,
            "name": m.name,
            "deadline": timezone.localtime(m.default_deadline).date(),
            "description": m.description,
        }
        for m in semester.milestones.all()
    ]


def test_approved_milestones_stay_first_and_cannot_be_removed(section, head, semester, project):
    m1 = services.milestone_rows(project)[0]
    services.approve_milestone(section["kumar"], m1)
    rows = rows_of(semester)
    with pytest.raises(ActionNotAllowed, match="M1 already approved for some Batches and cannot be removed"):
        years.save_milestones(head, semester, rows[1:])
    with pytest.raises(ActionNotAllowed, match="Keep them first"):
        years.save_milestones(head, semester, [rows[1], rows[0], rows[2]])
    new = {"id": None, "name": "Inserted", "deadline": datetime.date(2026, 9, 1), "description": ""}
    with pytest.raises(ActionNotAllowed, match="Keep them first"):
        years.save_milestones(head, semester, [new, *rows])
    rows[0]["name"] = "Problem Selection (renamed)"
    years.save_milestones(head, semester, [rows[0], new, rows[1], rows[2]])
    assert [r.definition.name for r in services.milestone_rows(project)] == [
        "Problem Selection (renamed)",
        "Inserted",
        "System Design",
        "Final Project Submission",
    ]
    assert services.milestone_rows(project)[0].is_approved  # approval kept on the same record


def test_removing_an_unapproved_milestone_drops_its_notes_and_extensions(section, head, semester, project):
    m2 = services.milestone_rows(project)[1]
    services.save_note(student(section, "22CS001"), m2, "Draft ready")
    services.extend_deadline(head, m2.definition, datetime.date(2026, 12, 1), project)
    rows = rows_of(semester)
    years.save_milestones(head, semester, [rows[0], rows[2]])
    assert [r.definition.name for r in services.milestone_rows(project)] == [
        "Problem Selection",
        "Final Project Submission",
    ]


def test_new_deadline_reaches_batches_without_their_own_extension(section, head, semester, project):
    m2 = services.milestone_rows(project)[1]
    rows = rows_of(semester)
    rows[1]["deadline"] = datetime.date(2026, 10, 30)
    years.save_milestones(head, semester, rows)
    m2.refresh_from_db()
    assert timezone.localtime(m2.effective_deadline).date() == datetime.date(2026, 10, 30)
    services.extend_deadline(head, m2.definition, datetime.date(2026, 12, 1), project)
    rows[1]["deadline"] = datetime.date(2026, 11, 5)
    years.save_milestones(head, semester, rows)
    m2.refresh_from_db()
    assert timezone.localtime(m2.effective_deadline).date() == datetime.date(2026, 12, 1)


def test_semester_page_saves_order_after_activation(client, section, head, semester, project):
    client.force_login(head)
    ms = list(semester.milestones.all())
    data = {"m-TOTAL_FORMS": 4, "m-INITIAL_FORMS": 3}
    for i, m in enumerate(ms):
        data.update(
            {
                f"m-{i}-id": m.pk,
                f"m-{i}-order": [1, 3, 4][i],
                f"m-{i}-name": m.name,
                f"m-{i}-deadline": timezone.localtime(m.default_deadline).date().isoformat(),
            }
        )
    data.update({"m-3-order": 2, "m-3-name": "Prototype", "m-3-deadline": "2026-10-01"})
    client.post(reverse("years:semester", args=[semester.pk, "milestones"]), data)
    assert list(semester.milestones.values_list("name", flat=True)) == [
        "Problem Selection",
        "Prototype",
        "System Design",
        "Final Project Submission",
    ]


def test_setup_pages_carry_row_ids_so_saving_keeps_records(client, head, semester):
    client.force_login(head)
    m1 = semester.milestones.first()
    item = semester.checklist_items.first()
    html = client.get(reverse("years:semester", args=[semester.pk, "milestones"])).content.decode()
    assert f'name="m-0-id" value="{m1.pk}"' in html
    html = client.get(reverse("years:semester", args=[semester.pk, "submission"])).content.decode()
    assert f'name="c-0-id" value="{item.pk}"' in html


def test_date_boxes_show_saved_deadlines(client, head, semester):
    client.force_login(head)
    html = client.get(reverse("years:semester", args=[semester.pk, "milestones"])).content.decode()
    assert 'value="2026-08-10"' in html  # browsers only fill type=date boxes from ISO dates
    html = client.get(reverse("years:semester", args=[semester.pk, "submission"])).content.decode()
    assert 'value="2026-11-30"' in html


@pytest.mark.parametrize("who", ["student", "mentor", "admin"])
def test_profile_edits_are_normalized_and_audited(section, project, make_user, who):
    from apps.academics.models import ProjectDomain
    from apps.audit.models import AuditLog

    actor = {
        "student": student(section, "22CS001"),
        "mentor": section["kumar"],
        "admin": make_user(roles=[roles.ADMIN]),
    }[who]
    domain = ProjectDomain.objects.create(code="TESTD1", name="Test domain")
    values = {
        "domain": domain,
        "project_type": "APPLICATION",
        "technologies": "Django, django ,React,",
        "keywords": "Sensors, sensors, Water",
        "repository_url": "https://example.com/repo",
        "demo_url": "https://example.com/demo",
        "industry_partner": "Partner",
    }
    notices = Notification.objects.count()
    services.update_profile(actor, project, values)
    project.refresh_from_db()
    assert project.domain == domain and project.technologies == "Django, React"
    assert project.keywords == "Sensors, Water"
    log = AuditLog.objects.get(action_code="project.profile", entity_id=project.pk)
    assert log.old_value["domain"] is None and log.new_value["domain"] == "Test domain"
    assert log.new_value["technologies"] == "Django, React"
    assert Notification.objects.count() == notices
    services.update_profile(actor, project, values)
    assert AuditLog.objects.filter(action_code="project.profile").count() == 1
    services.update_profile(actor, project, {"domain": None})
    assert AuditLog.objects.filter(action_code="project.profile", new_value={"domain": None}).exists()


@pytest.mark.parametrize("who", ["head", "reviewer", "other_student", "other_mentor"])
def test_profile_rejects_nonparticipants(section, project, head, make_user, who):
    actor = {
        "head": head,
        "reviewer": make_user(roles=[roles.REVIEWER]),
        "other_student": student(section, "22CS004"),
        "other_mentor": section["menon"],
    }[who]
    with pytest.raises(ActionNotAllowed):
        services.update_profile(actor, project, {"technologies": "Django"})


@pytest.mark.parametrize("closed", ["project", "semester", "year"])
def test_profile_is_locked_when_completed(section, project, closed):
    if closed == "project":
        project.status = "COMPLETED"
        project.save()
    elif closed == "semester":
        project.semester.status = "COMPLETED"
        project.semester.save()
    else:
        year = project.semester.academic_year
        year.status = "ARCHIVED"
        year.save()
    with pytest.raises(ActionNotAllowed):
        services.update_profile(section["kumar"], project, {"technologies": "Django"})


@pytest.mark.parametrize("field", ["repository_url", "demo_url"])
@pytest.mark.parametrize("url", ["javascript:alert(1)", "ftp://example.com/repo"])
def test_profile_view_rejects_unsafe_urls(client, section, project, field, url):
    client.force_login(student(section, "22CS001"))
    response = client.post(
        reverse("projects:detail", args=[project.pk]) + "?tab=problem", {"action": "profile", field: url}, follow=True
    )
    assert response.content.decode().count("Enter a valid URL.") == 1
    project.refresh_from_db()
    assert getattr(project, field) == ""


def test_profile_service_refuses_unsafe_urls(section, project):
    with pytest.raises(ActionNotAllowed, match="http or https"):
        services.update_profile(section["kumar"], project, {"repository_url": "javascript:alert(1)"})


@pytest.mark.parametrize("field, limit", [("technologies", 500), ("keywords", 300)])
def test_profile_refuses_lists_too_long_to_store(client, section, project, field, limit):
    from apps.projects.forms import ProfileForm

    items = []
    while len(",".join([*items, f"x{len(items)}"])) <= limit:  # fits as typed; ", " joins push it past the column
        items.append(f"x{len(items)}")
    typed = ",".join(items)
    assert len(typed) <= limit < len(services._comma_list(typed))
    with pytest.raises(ActionNotAllowed, match="too long"):
        services.update_profile(section["kumar"], project, {field: typed})
    form = ProfileForm({field: typed}, project=project)
    assert not form.is_valid() and "too long" in form.errors[field][0]
    client.force_login(student(section, "22CS001"))
    url = reverse("projects:detail", args=[project.pk]) + "?tab=problem"
    response = client.post(url, {"action": "profile", field: typed}, follow=True)
    assert "too long" in response.content.decode()
    project.refresh_from_db()
    assert getattr(project, field) == ""


@pytest.mark.parametrize("who, saved", [("admin", True), ("head", False), ("reviewer", False)])
def test_profile_view_access(client, section, project, head, make_user, who, saved):
    actor = {"admin": make_user(roles=[roles.ADMIN]), "head": head, "reviewer": make_user(roles=[roles.REVIEWER])}[who]
    client.force_login(actor)
    url = reverse("projects:detail", args=[project.pk]) + "?tab=problem"
    response = client.post(url, {"action": "profile", "technologies": "Django"}, follow=True)
    project.refresh_from_db()
    assert (project.technologies == "Django") is saved
    assert ("Project profile saved." in response.content.decode()) is saved


def test_overview_shows_profile_facts_only_when_set(client, section, project):
    project.description = "Plain description"
    project.save()
    client.force_login(student(section, "22CS001"))
    url = reverse("projects:detail", args=[project.pk])
    html = client.get(url).content.decode()
    assert "Plain description" in html and ">Abstract</h3>" not in html
    assert ">Domain</dt>" not in html and ">Project type</dt>" not in html and ">Technologies</dt>" not in html
    project.project_type = "RESEARCH"
    project.abstract = "Short abstract"
    project.save()
    html = client.get(url).content.decode()
    assert ">Project type</dt>" in html and ">Domain</dt>" not in html
    assert "Short abstract" in html and "Plain description" not in html


def test_profile_keeps_inactive_current_domain_and_saves_from_problem_tab(client, section, project):
    from apps.academics.models import ProjectDomain
    from apps.projects.forms import ProfileForm

    domain = ProjectDomain.objects.create(code="TESTD1", name="Old domain", active=False)
    hidden = ProjectDomain.objects.create(code="TESTD2", name="Unused domain", active=False)
    project.domain = domain
    project.save()
    client.force_login(student(section, "22CS001"))
    url = reverse("projects:detail", args=[project.pk]) + "?tab=problem"
    response = client.get(url)
    assert f'<option value="{domain.pk}" selected>Old domain (inactive)</option>' in response.content.decode()
    assert hidden not in response.context["profile_form"].fields["domain"].queryset
    assert not ProfileForm({"domain": hidden.pk}, project=project).is_valid()
    response = client.post(url, {"action": "profile", "domain": domain.pk, "technologies": "Django"}, follow=True)
    assert response.context["tab"] == "problem"
    assert "Project profile saved." in response.content.decode()
    assert "Django" in client.get(reverse("projects:detail", args=[project.pk])).content.decode()


def test_abstract_uses_definition_approval(section, project):
    leader = student(section, "22CS001")
    problem.save_draft(leader, project, {"title": "T", "description": "D", "objectives": "O",
                                         "abstract": "A proposed abstract"})
    submission = problem.submit(leader, project)
    project.refresh_from_db()
    assert project.abstract == ""
    problem.decide(section["kumar"], project, submission.pk, "approve")
    project.refresh_from_db()
    assert project.abstract == "A proposed abstract"
    services.define(section["kumar"], project, {"abstract": "Mentor abstract"})
    kinds = sorted(version.kind for version in project.problem_versions.all() if "abstract" in version.sections)
    assert kinds == ["APPROVE", "DEFINE", "EDIT", "SUBMIT"]


def test_profile_prevents_deleting_a_batch_with_work(section, project):
    services.update_profile(section["kumar"], project, {"technologies": "Django"})
    with pytest.raises(ActionNotAllowed, match="already has project work"):
        batches.delete_batch(section["kumar"], project.batch)


def test_profile_and_abstract_workflow_through_views(client, section, project, head):
    from apps.academics.models import ProjectDomain

    domain = ProjectDomain.objects.get(code="AIML")
    url = reverse("projects:detail", args=[project.pk])
    client.force_login(student(section, "22CS001"))
    response = client.post(
        url + "?tab=problem",
        {
            "action": "profile",
            "domain": domain.pk,
            "project_type": "RESEARCH",
            "technologies": "Python, python",
            "keywords": "Sensors",
            "repository_url": "https://example.com/repo",
            "demo_url": "https://example.com/demo",
            "industry_partner": "Test partner",
        },
        follow=True,
    )
    assert "Project profile saved." in response.content.decode()
    client.post(
        url + "?tab=problem",
        {
            "action": "submit_problem",
            "title": "New title",
            "description": "Description",
            "objectives": "Objectives",
            "abstract": "Proposed abstract",
        },
    )
    project.refresh_from_db()
    assert project.abstract == ""
    client.force_login(section["kumar"])
    waiting = problem.awaiting(project)
    client.post(url + "?tab=problem", {"action": "approve_problem", "submission": waiting.pk})
    project.refresh_from_db()
    assert project.abstract == "Proposed abstract"
    html = client.get(url).content.decode()
    assert "Proposed abstract" in html and "AI/ML" in html and "Research" in html and "Python" in html
    client.force_login(head)
    html = client.get(url + "?tab=problem").content.decode()
    assert 'name="action" value="profile"' not in html
    assert '<a href="https://example.com/repo" target="_blank" rel="noopener noreferrer">' in html
    assert "Test partner" in html
    client.force_login(student(section, "22CS001"))
    client.post(url + "?tab=problem", {"action": "profile"})
    project.refresh_from_db()
    assert project.domain is None and not any(
        getattr(project, f)
        for f in ("project_type", "technologies", "keywords", "repository_url", "demo_url", "industry_partner")
    )
