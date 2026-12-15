import re

import pytest
from django.urls import reverse

from apps.academics.models import ProjectDomain


@pytest.mark.parametrize("field", ["repository_url", "demo_url"])
def test_invalid_profile_keeps_values_and_links_errors_to_fields(client, section, batch, field):
    client.force_login(section["students"][0].user)
    project = batch.project
    url = reverse("projects:detail", args=[project.pk]) + "?tab=problem"
    data = {
        "action": "profile",
        "domain": ProjectDomain.objects.get(code="WEB").pk,
        "project_type": "RESEARCH",
        "technologies": "Django, React",
        "keywords": "Sensors, water",
        "industry_partner": "Typed partner",
        field: "ftp://example.com/invalid",
    }
    response = client.post(url, data)
    assert response.status_code == 200 and response.context["profile_form"].is_bound
    html = response.content.decode()
    for name, value in data.items():
        if name != "action":
            assert str(response.context["profile_form"][name].value()) == str(value)
    assert '<details class="disclosure" id="project-profile" open>' in html
    control = re.search(rf'<input[^>]*name="{field}"[^>]*>', html).group()
    assert 'aria-invalid="true"' in control and f'aria-describedby="id_{field}_error"' in control
    assert f'id="id_{field}_error"' in html
    assert 'id="profile-errors" tabindex="-1" autofocus' in html
    assert f'<a href="#id_{field}">' in html
    assert 'aria-describedby="id_technologies_helptext"' in html
    assert 'id="id_technologies_helptext"' in html
    project.refresh_from_db()
    assert project.technologies == "" and project.industry_partner == ""


def test_optional_profile_is_collapsed_until_problem_complete(client, section, batch):
    client.force_login(section["students"][0].user)
    project = batch.project
    url = reverse("projects:detail", args=[project.pk]) + "?tab=problem"
    html = client.get(url).content.decode()
    assert '<details class="disclosure" id="project-profile">' in html
    assert '<span class="h4 m-0">Project profile</span><span class="small text-secondary">Optional</span>' in html
    assert "Profile changes take effect when you save." in html
    assert '<button class="btn">Save Profile</button>' in html
    assert html.count("data-unsaved-peers") == 2 and "js/unsaved.js" in html
    project.title, project.description, project.objectives = "Title", "Description", "Objectives"
    project.save()
    assert '<details class="disclosure" id="project-profile" open>' in client.get(url).content.decode()


def test_read_only_problem_and_profile_hide_empty_values(client, head, batch):
    client.force_login(head)
    project = batch.project
    url = reverse("projects:detail", args=[project.pk]) + "?tab=problem"
    html = client.get(url).content.decode()
    assert "No problem definition yet." in html and "No profile details." in html
    assert "<dt>Keywords</dt>" not in html and "<dt>Scope</dt>" not in html
    project.title, project.technologies = "Only title", "Django"
    project.repository_url = "https://example.com/repo"
    project.save()
    html = client.get(url).content.decode()
    assert "Only title" in html and "<dt>Technologies</dt><dd>Django</dd>" in html
    assert "No profile details." not in html and "<dt>Keywords</dt>" not in html
    assert "<dt>Scope</dt>" not in html and "opens in a new tab" in html


def test_overview_labels_domain_and_type_separately(client, section, batch):
    project = batch.project
    project.domain = ProjectDomain.objects.get(code="AIML")
    project.project_type = "RESEARCH"
    project.save()
    client.force_login(section["students"][0].user)
    html = client.get(reverse("projects:detail", args=[project.pk])).content.decode()
    assert ">Domain</dt>" in html and ">Project type</dt>" in html
    assert "AI/ML · Research" not in html


def test_invalid_profile_posted_from_another_tab_renders_the_problem_tab(client, section, batch):
    client.force_login(section["students"][0].user)
    url = reverse("projects:detail", args=[batch.project.pk]) + "?tab=achievements"  # a tab another app provides
    response = client.post(url, {"action": "profile", "repository_url": "javascript:alert(1)"})
    assert response.status_code == 200 and response.context["tab"] == "problem"
    assert response.context["profile_form"].is_bound and "provider_template" not in response.context
