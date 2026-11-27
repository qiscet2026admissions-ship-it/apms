"""Project page controls after the 2026-10-11 UI pass: one approval control, Revoke on the latest only,
"Behind" for blocked milestones, the whole-problem form while parts are missing, and the project list."""

from django.urls import reverse

from apps.notifications.models import Notification
from apps.projects import services
from apps.projects.tests.test_tickets import two_batches  # noqa: F401  (fixture)


def _tab(client, user, project, tab):
    client.force_login(user)
    return client.get(reverse("projects:detail", args=[project.pk]) + f"?tab={tab}").content.decode()


def test_milestones_tab_has_one_approve_through_control(client, batch, section):
    html = _tab(client, section["kumar"], batch.project, "milestones")
    assert html.count('id="approve-through"') == 1 and "Approve up to here" not in html
    rows = services.milestone_rows(batch.project)
    options = html.split('id="approve-through"')[1].split("</select>")[0]
    assert options.count("<option") == len(rows) - 1  # the last milestone goes with the final submission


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
    html = _tab(client, section["kumar"], project, "milestones")
    assert html.count('value="revoke_milestone"') == 1
    before = html.split('value="revoke_milestone"')[0]
    assert before.rsplit('name="progress" value="', 1)[1].startswith(f'{rows[1].pk}"')


def test_students_see_overdue_only_on_the_current_milestone(client, batch, section):
    from datetime import timedelta

    from django.utils import timezone

    project = batch.project
    services.milestone_rows(project)
    project.milestones.update(effective_deadline=timezone.now() - timedelta(days=1))
    html = _tab(client, section["students"][0].user, project, "milestones")
    listing = html.split("milestone-list")[1]
    assert listing.count(">Overdue<") == 1 and ">Behind<" in listing
    assert 'id="approve-through"' not in html


def test_problem_tab_offers_the_whole_form_while_a_required_part_is_missing(client, batch, section):
    project = batch.project
    project.title = "Smart lights"
    project.save(update_fields=["title"])
    html = _tab(client, section["students"][0].user, project, "problem")
    assert "Complete your problem" in html and 'value="propose_problem"' in html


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
    assert 'value="define"' in html and "Save Problem Definition" in html
    assert 'value="propose_problem"' not in html and "Complete your problem" not in html
