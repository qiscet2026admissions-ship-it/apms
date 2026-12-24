import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.batches import services as batches
from apps.core.permissions import ActionNotAllowed
from apps.projects.models import Project
from apps.saved import services
from apps.saved.models import Bookmark


def page(client, **params):
    return client.get(reverse("saved:bookmarks"), params).content.decode()


def test_bookmarking_twice_keeps_one_row_and_its_note(people, project):
    services.set_bookmark(people.owner, project, True)
    services.save_note(people.owner, project, "Possible patent")
    services.set_bookmark(people.owner, project, True)
    assert Bookmark.objects.get().note == "Possible patent"
    services.set_bookmark(people.owner, project, False)
    services.set_bookmark(people.owner, project, False)
    assert not Bookmark.objects.exists()


def test_hod_cannot_bookmark_outside_their_branches(people, project):
    with pytest.raises(ActionNotAllowed):
        services.set_bookmark(people.ece_hod, project, True)
    services.set_bookmark(people.cse_hod, project, True)


def test_a_bookmark_can_be_removed_after_access_is_lost(people, project, close_semester):
    services.set_bookmark(people.cse_student, project, True)
    close_semester()
    services.set_bookmark(people.cse_student, Project.objects.get(pk=project.pk), False)
    assert not Bookmark.objects.exists()


def test_button_answers_json_for_the_script_and_returns_without_it(signed_in, people, project):
    client = signed_in(people.cse_student)
    url = reverse("saved:bookmark", args=[project.pk])
    assert client.post(url, {"on": "1"}, headers={"accept": "application/json"}).json() == {"on": True}
    response = client.post(url, {"on": "0", "next": "/project-titles/?page=2"})
    assert response.status_code == 302 and response["Location"] == "/project-titles/?page=2"
    assert client.post(url, {"on": "1", "next": "https://evil.example/"})["Location"] == reverse("saved:bookmarks")
    assert client.get(url).status_code == 405


def test_refusal_reaches_the_script(signed_in, people, project):
    client = signed_in(people.ece_hod)
    url = reverse("saved:bookmark", args=[project.pk])
    assert client.post(url, {"on": "1"}, headers={"accept": "application/json"}).status_code == 403
    assert not Bookmark.objects.exists()


def test_removing_a_bookmark_with_a_note_asks_first(signed_in, people, project):
    services.set_bookmark(people.owner, project, True)
    services.save_note(people.owner, project, "Possible patent")
    client, url = signed_in(people.owner), reverse("saved:bookmark", args=[project.pk])
    response = client.post(url, {"on": "0"}, headers={"accept": "application/json"})
    assert response.status_code == 409 and response.json()["confirm"] == "Remove this bookmark and its note?"
    assert "Remove this bookmark and its note?" in client.post(url, {"on": "0"}).content.decode()
    assert Bookmark.objects.exists()
    client.post(url, {"on": "0", "confirmed": "1"})
    assert not Bookmark.objects.exists()


def test_admin_never_sees_or_changes_another_persons_note(signed_in, people, project):
    services.set_bookmark(people.owner, project, True)
    services.save_note(people.owner, project, "Possible patent")
    client = signed_in(people.admin)
    assert "Possible patent" not in page(client)
    assert "Possible patent" not in client.get(reverse("projects:detail", args=[project.pk])).content.decode()
    assert client.post(reverse("saved:note", args=[project.pk]), {"note": "x"}).status_code == 404
    assert Bookmark.objects.get().note == "Possible patent"


def test_note_text_is_not_in_the_audit_log(people, project):
    before = AuditLog.objects.count()
    services.set_bookmark(people.owner, project, True)
    services.save_note(people.owner, project, "Possible patent")
    assert AuditLog.objects.count() == before


def test_note_over_1000_characters_is_refused_and_kept_in_the_form(signed_in, people, project):
    services.set_bookmark(people.owner, project, True)
    client, url = signed_in(people.owner), reverse("saved:note", args=[project.pk])
    html = client.post(url, {"note": "x" * 1001}).content.decode()
    assert "A note can have up to 1,000 characters. This one has 1,001." in html and "x" * 1001 in html
    assert Bookmark.objects.get().note == ""
    client.post(url, {"note": "a\r\n" * 500})  # browsers send line breaks as two characters
    assert len(Bookmark.objects.get().note) == 999


def test_script_in_a_note_is_shown_as_text(signed_in, people, project):
    services.set_bookmark(people.owner, project, True)
    services.save_note(people.owner, project, "<script>alert(1)</script>")
    html = page(signed_in(people.owner))
    assert "<script>alert(1)" not in html and "&lt;script&gt;alert(1)" in html


def test_closed_project_is_a_title_without_a_link(signed_in, people, project, close_semester):
    services.set_bookmark(people.cse_student, project, True)
    client = signed_in(people.cse_student)
    close_semester()
    html = page(client)
    assert "Smart Irrigation" in html and reverse("projects:detail", args=[project.pk]) + '"' not in html
    assert f"{project.semester.academic_year.name} · {project.semester.label}, closed" in html


def test_openable_project_is_linked(signed_in, people, project):
    services.set_bookmark(people.owner, project, True)
    assert f'href="{reverse("projects:detail", args=[project.pk])}"' in page(signed_in(people.owner))


def test_untitled_project_says_untitled_project(signed_in, people, project):
    Project.objects.filter(pk=project.pk).update(title="")
    services.set_bookmark(people.owner, project, True)
    assert "Untitled project" in page(signed_in(people.owner))


def test_deleting_an_empty_batch_removes_its_bookmark(people, project):
    Project.objects.filter(pk=project.pk).update(title="")
    services.set_bookmark(people.cse_staff, project, True)
    batches.delete_batch(people.owner, project.batch)
    assert not Bookmark.objects.exists()


def test_handed_over_branch_takes_the_hods_row_away(signed_in, people, project):
    from apps.dashboard.tests.hod_fixtures import remove_branches

    services.set_bookmark(people.cse_hod, project, True)
    client = signed_in(people.cse_hod)
    assert "Smart Irrigation" in page(client)
    remove_branches(people.cse_hod)
    assert "Smart Irrigation" not in page(client)


def test_search_looks_in_titles_mentors_and_notes(signed_in, people, project):
    services.set_bookmark(people.owner, project, True)
    services.save_note(people.owner, project, "patent")
    client = signed_in(people.owner)
    for text in ("irrigation", "PATENT", project.batch.mentor_assignment.faculty.user.full_name):
        assert "Smart Irrigation" in page(client, q=text)
    assert "No bookmarks match" in page(client, q="22CS001")  # a roll number would reveal who is in the Batch
