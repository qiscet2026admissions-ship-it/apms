"""Project page controls: one-click milestone approval, Revoke on the latest approval only, "Behind" for blocked
milestones, the whole-problem form while parts are missing, and the project list."""

from django.urls import reverse

from apps.notifications.models import Notification
from apps.projects import services
from apps.projects.tests.test_tickets import two_batches  # noqa: F401  (fixture)


def _tab(client, user, project, tab):
    client.force_login(user)
    return client.get(reverse("projects:detail", args=[project.pk]) + f"?tab={tab}").content.decode()


def test_milestones_tab_opens_the_current_milestone_with_one_click_approval(client, batch, section):
    project = batch.project
    rows = services.milestone_rows(project)
    html = _tab(client, section["kumar"], project, "milestones")
    strip = html.split('class="ms-strip"')[1].split("</nav>")[0]
    # Every milestone is one click away, and the current one is open.
    assert strip.count('class="ms-step-link') == len(rows)
    for row in rows:
        assert f'href="?tab=milestones&amp;milestone={row.pk}"' in strip
    assert strip.count('aria-current="page"') == 1
    assert f'milestone={rows[0].pk}" aria-current="page"' in strip
    assert 'id="approve-through"' not in html and "Approve up to here" not in html
    # M1 has no deliverables, so its Mentor approves it directly.
    assert html.count(">Approve Milestone<") == 1
    form = html.split(">Approve Milestone<")[0].rsplit("<form", 1)[1]
    assert 'value="approve_milestone"' in form and f'name="progress" value="{rows[0].pk}"' in form
    page = client.post(
        reverse("projects:detail", args=[project.pk]) + "?tab=milestones",
        {"action": "approve_milestone", "progress": rows[0].pk},
        follow=True,
    ).content.decode()
    assert f"M{rows[0].definition.sequence_no} approved." in page
    rows[0].refresh_from_db()
    assert rows[0].is_approved
    # The page moves on to the milestone that is now current.
    assert f'milestone={rows[1].pk}" aria-current="page"' in page


def test_the_open_milestone_shows_the_description_the_head_wrote(client, batch, section):
    project = batch.project
    rows = services.milestone_rows(project)
    definition = rows[0].definition
    definition.description = "Write the problem statement.\nList two existing solutions."
    definition.save(update_fields=["description"])
    for user in (section["students"][0].user, section["kumar"]):
        html = _tab(client, user, project, "milestones")
        assert 'class="ms-desc"' in html
        assert "Write the problem statement.<br>List two existing solutions." in html
    definition.description = ""
    definition.save(update_fields=["description"])
    assert 'class="ms-desc"' not in _tab(client, section["kumar"], project, "milestones")


def test_a_student_cannot_approve_and_sees_no_approval_control(client, batch, section):
    project = batch.project
    rows = services.milestone_rows(project)
    html = _tab(client, section["students"][0].user, project, "milestones")
    assert ">Approve Milestone<" not in html and 'value="approve_milestone"' not in html
    client.post(
        reverse("projects:detail", args=[project.pk]) + "?tab=milestones",
        {"action": "approve_milestone", "progress": rows[0].pk},
    )
    rows[0].refresh_from_db()
    assert not rows[0].is_approved


def test_approving_the_current_milestone_through_the_control_is_the_single_approval(client, batch, section):
    project = batch.project
    current = services.milestone_rows(project)[0]
    client.force_login(section["kumar"])
    page = client.post(
        reverse("projects:detail", args=[project.pk]) + "?tab=milestones",
        {"action": "approve_up_to", "progress": current.pk},
        follow=True,
    ).content.decode()
    assert f"M{current.definition.sequence_no} approved." in page
    assert Notification.objects.filter(title__contains=current.definition.name).exists()


def test_revoke_is_offered_on_the_latest_approval_only(client, batch, section):
    project = batch.project
    rows = services.milestone_rows(project)
    services.approve_milestones_up_to(section["kumar"], project, rows[1])

    def opened(row):
        return _tab(client, section["kumar"], project, f"milestones&milestone={row.pk}")

    latest = opened(rows[1])
    assert latest.count('value="revoke_milestone"') == 1
    before = latest.split('value="revoke_milestone"')[1]
    assert before.split('name="progress" value="', 1)[1].startswith(f'{rows[1].pk}"')
    assert 'data-bs-target="#ms-revoke"' in latest and "required" in latest.split('id="ms-revoke"')[1]
    assert 'value="revoke_milestone"' not in opened(rows[0])
    assert 'value="revoke_milestone"' not in _tab(client, section["kumar"], project, "milestones")


def test_students_see_overdue_only_on_the_current_milestone(client, batch, section):
    from datetime import timedelta

    from django.utils import timezone

    project = batch.project
    services.milestone_rows(project)
    project.milestones.update(effective_deadline=timezone.now() - timedelta(days=1))
    html = _tab(client, section["students"][0].user, project, "milestones")
    strip = html.split('class="ms-strip"')[1].split("</nav>")[0]
    assert strip.count(", Overdue</span>") == 1 and strip.count("ms-step is-overdue") == 1
    assert ", Behind</span>" in strip and "ms-step is-behind" in strip
    assert 'id="approve-through"' not in html


def test_problem_tab_offers_the_whole_draft_while_a_required_part_is_missing(client, batch, section):
    project = batch.project
    project.title = "Smart lights"
    project.save(update_fields=["title"])
    html = _tab(client, section["students"][0].user, project, "problem")  # the Batch Leader
    assert "data-problem-draft" in html and "Start a revision" not in html
    assert '>Smart lights</textarea>' in html and 'value="submit_problem"' in html and ">Send to Mentor<" in html
    assert 'Add the <a href="#pd-description" data-focus="pd-description">description</a> and' in html
    html = _tab(client, section["students"][1].user, project, "problem")  # a member: the Leader sends
    assert "data-problem-draft" in html and 'value="submit_problem"' not in html
    assert "User 22CS001, your Batch Leader, sends it to the Mentor." in html


def test_overview_is_a_summary_not_a_copy_of_the_problem(client, batch, section):
    html = _tab(client, section["kumar"], batch.project, "overview")
    assert "No description yet." in html and "Not defined yet" not in html
    # The current milestone is in the summary card beside the tabs; the Overview does not repeat it.
    assert "Next review" in html and "Current milestone" not in html


def test_project_list_groups_by_section_and_drops_the_mentor_column_for_own_batches(
    client,
    two_batches,  # noqa: F811
):
    client.force_login(two_batches["kumar"])
    html = client.get(reverse("projects:list")).content.decode()
    assert 'scope="colgroup"' in html and html.count('scope="colgroup"') == 1  # one Section
    assert "Mentor</th>" not in html
    assert "Show all Batches in my Sections" in html
    searched = client.get(reverse("projects:list") + "?q=22CS001").content.decode()
    assert "not only your own" in searched


def test_problem_tab_shows_only_the_define_form_to_an_admin(client, batch, section, make_user):
    from apps.core import roles
    from apps.core.permissions import can

    admin = make_user(roles=[roles.ADMIN])
    project = batch.project
    assert can(admin, "project.define", project) and can(admin, "project.propose", project)
    html = _tab(client, admin, project, "problem")
    assert "Define the problem" in html and 'value="define"' not in html and "data-problem-draft" not in html
    client.force_login(admin)
    url = reverse("projects:detail", args=[project.pk]) + "?tab=problem&edit=1"
    html = client.get(url).content.decode()
    assert 'value="define"' in html and "Save definition" in html
    assert "data-problem-draft" not in html and 'value="submit_problem"' not in html
