from django.urls import reverse
from pytest_django.asserts import assertContains, assertNotContains

from apps.core import roles
from apps.resources import services
from apps.resources.models import Resource

CARD_TITLE = '<h2 class="card-title">Resources</h2>'


def publish(head, title, *, audience=Resource.Audience.BOTH, pinned=False, semester=None):
    return services.save(
        head,
        None,
        title=title,
        summary="",
        audience=audience,
        semester=semester,
        pinned=pinned,
        links=[("Reference", "https://example.com")],
    )


def test_mentor_dashboard_leaves_resources_to_the_menu(client, head, make_faculty):
    """Plan phase 1: the Mentor landing page drops the resource card; Resources stays in navigation."""
    mentor = make_faculty("EMP1200").user  # Mentor and Reviewer
    pinned = publish(head, "Pinned reference", pinned=True)
    publish(head, "Students only", audience=Resource.Audience.STUDENTS, pinned=True)
    client.force_login(mentor)
    response = client.get(reverse("dashboard:home"))
    assert response.context["semester"] is None
    assertNotContains(response, CARD_TITLE, html=True)
    assertContains(response, f'href="{reverse("resources:list")}"')
    page = client.get(reverse("resources:list")).context["page"]
    assert pinned in page.object_list and all(r.title != "Students only" for r in page.object_list)


def test_scoped_resources_stay_listed_for_a_mentor(client, head, semester, section):
    scoped = publish(head, "Semester handbook", semester=semester)
    client.force_login(section["kumar"])
    response = client.get(reverse("dashboard:home"))
    assert response.context["semester"] == semester
    assertNotContains(response, CARD_TITLE, html=True)
    assert scoped in client.get(reverse("resources:list")).context["page"].object_list


def test_student_resource_card_fits_both_dashboard_layouts(client, head, semester, batch, make_student, master):
    optional_year = master["years"][1]
    optional_year.project_required = False
    optional_year.save(update_fields=["project_required"])
    no_batch = make_student("25CS120", year=1, semester=1).user
    member = batch.members.first().enrollment.student.user
    standing = publish(head, "Common reference")
    scoped = publish(head, "Semester reference", semester=semester)
    home = reverse("dashboard:home")

    client.force_login(no_batch)
    response = client.get(home)
    assert response.context["project_optional"]
    assert response.context["resources"] == [standing]
    assertContains(response, CARD_TITLE, html=True)
    assertContains(response, 'class="row row-cards"', count=1)

    client.force_login(member)
    response = client.get(home)
    assert response.context["resources"] == [scoped, standing]
    assertContains(response, CARD_TITLE, html=True)
    assertContains(response, 'class="row row-cards"', count=1)

    services.withdraw(head, standing)
    client.force_login(no_batch)
    assertNotContains(client.get(home), CARD_TITLE, html=True)
