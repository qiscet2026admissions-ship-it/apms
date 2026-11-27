import datetime

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from apps.academics.models import Student
from apps.achievements import services
from apps.achievements.models import Achievement

pytestmark = pytest.mark.django_db

DATA = {
    "kind": Achievement.Kind.OTHER,
    "title": "Hackathon",
    "achieved_on": datetime.date(2026, 9, 1),
    "proof_url": "https://x.org/p",
}


def _student(roll="22CS001"):
    return Student.objects.get(roll_number=roll)


def _tab(client, batch):
    return client.get(reverse("projects:detail", args=[batch.project.pk]), {"tab": "achievements"})


def test_project_tab_lists_verified_and_my_pending(client, section, batch):
    mine, other = _student("22CS001"), _student("22CS002")
    done = services.submit(mine.user, dict(DATA, title="Verified win"), [mine], project=batch.project)
    services.verify(section["kumar"], done)
    services.submit(mine.user, dict(DATA, title="My pending"), [mine], project=batch.project)
    services.submit(other.user, dict(DATA, title="Their pending"), [other], project=batch.project)
    client.force_login(mine.user)
    response = _tab(client, batch)
    body = response.content.decode()
    assert response.status_code == 200
    assert "Verified win" in body and "My pending" in body
    assert "Their pending" not in body


def test_empty_state_without_verified_achievements(client, section, batch):
    client.force_login(_student().user)
    assert "No verified achievements yet." in _tab(client, batch).content.decode()


def test_record_button_only_for_members(client, section, batch):
    link = reverse("achievements:new") + f"?project={batch.project.pk}"
    client.force_login(_student("22CS001").user)
    assert link in _tab(client, batch).content.decode()
    client.force_login(section["kumar"])
    response = _tab(client, batch)
    assert response.status_code == 200
    assert link not in response.content.decode()


def test_proof_download_allowed_for_viewers_and_403_for_others(client, section, batch, file_root):
    student = _student()
    upload = SimpleUploadedFile("proof.pdf", b"%PDF-1.4 x", content_type="application/pdf")
    a = services.submit(student.user, dict(DATA, proof_url=""), [student], proof_file=upload, project=batch.project)
    url = reverse("files:download", args=[a.proof_file.pk])
    client.force_login(section["kumar"])
    assert client.get(url).status_code == 200
    client.force_login(_student("22CS005").user)
    assert client.get(url).status_code == 403
