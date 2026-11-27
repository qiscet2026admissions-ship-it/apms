import pytest
from django.urls import reverse

from apps.academics.models import ProjectDomain
from apps.audit.models import AuditLog
from apps.core import roles


@pytest.fixture
def admin(make_user):
    return make_user(roles=[roles.ADMIN])


def test_admin_manages_project_domains(client, admin):
    client.force_login(admin)
    client.post(reverse("academics:master_add", args=["domain"]), {"code": "TESTD1", "name": "Test domain"})
    domain = ProjectDomain.objects.get(code="TESTD1")
    client.post(reverse("academics:master_edit", args=["domain", domain.pk]), {"code": "TESTD1", "name": "Edited"})
    domain.refresh_from_db()
    assert domain.name == "Edited"
    html = client.get(reverse("academics:master_data")).content.decode()
    assert "Project domains" in html and "Edited" in html
    client.post(reverse("academics:master_toggle", args=["domain", domain.pk]))
    domain.refresh_from_db()
    assert not domain.active
    client.post(reverse("academics:master_delete", args=["domain", domain.pk]))
    assert not ProjectDomain.objects.filter(pk=domain.pk).exists()
    assert set(AuditLog.objects.filter(action_code__startswith="domain.").values_list("action_code", flat=True)) == {
        "domain.create",
        "domain.edit",
        "domain.deactivate",
        "domain.delete",
    }


def test_domain_in_use_is_protected(client, admin, batch):
    domain = ProjectDomain.objects.create(code="TESTD1", name="Test domain")
    project = batch.project
    project.domain = domain
    project.save()
    client.force_login(admin)
    response = client.post(reverse("academics:master_delete", args=["domain", domain.pk]), follow=True)
    assert "is in use. Deactivate it instead." in response.content.decode()
    assert ProjectDomain.objects.filter(pk=domain.pk).exists()


def test_head_cannot_manage_domains(client, head):
    client.force_login(head)
    assert client.get(reverse("academics:master_add", args=["domain"])).status_code == 403


def test_starter_domains_are_seeded(db):
    assert set(ProjectDomain.objects.values_list("code", flat=True)) >= {
        "AIML",
        "WEB",
        "MOBILE",
        "IOT",
        "DS",
        "SEC",
        "CLOUD",
        "NET",
        "ROBO",
        "VLSI",
        "POWER",
        "MECH",
        "CIVIL",
        "OTHER",
    }
