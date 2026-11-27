import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from apps.announcements import services
from apps.announcements.models import Announcement
from apps.core import roles
from apps.core.permissions import ActionNotAllowed
from apps.notifications.models import Notification


def post(head, *targets, title="Lab hours", files=()):
    return services.save(
        head, None, title=title, message="Labs open till 7 pm.", targets=list(targets), new_files=list(files)
    )


def test_audiences(section, head, make_student, make_faculty, master):
    student = section["students"][0].user  # CSE, Section II, enrolled
    ece = make_student("22EC001", branch="ece").user
    reviewer = make_faculty("EMP1102", roles=[roles.REVIEWER]).user
    a_all = post(head, ("ALL", None, None), title="All")
    a_cse = post(head, ("BRANCH", master["cse"], None), title="CSE")
    a_sec = post(head, ("SECTION", None, section["offering"]), title="Section")
    a_rev = post(head, ("REVIEWERS", None, None), title="Reviewers")
    seen = lambda u: set(services.visible_to(u).values_list("title", flat=True))  # noqa: E731
    assert seen(student) == {"All", "CSE", "Section"}
    assert seen(ece) == {"All"}
    assert seen(section["kumar"]) == {"All", "CSE", "Section", "Reviewers"}  # Mentor of the Section, also a Reviewer
    assert seen(reviewer) == {"All", "Reviewers"}
    assert seen(head) == {"All", "CSE", "Section", "Reviewers"}
    assert Notification.objects.filter(user=student, title="Section").exists()
    assert not Notification.objects.filter(user=ece, title="CSE").exists()
    assert {a_all, a_cse, a_sec, a_rev}


def test_unread_marker_and_reading(client, section, head):
    a = post(head, ("ALL", None, None))
    student = section["students"][0].user
    assert services.unread_count(student) == 1
    client.force_login(student)
    client.get(reverse("announcements:detail", args=[a.pk]))
    assert services.unread_count(student) == 0


def test_only_head_and_admin_publish_and_a_new_head_maintains_old_ones(section, head, make_user):
    with pytest.raises(ActionNotAllowed):
        post(section["kumar"], ("ALL", None, None))
    a, b = post(head, ("ALL", None, None)), post(head, ("ALL", None, None))
    next_head = make_user(roles=[roles.HEAD])
    services.delete(next_head, a)  # BR-299: a later Head maintains earlier announcements
    services.delete(make_user(roles=[roles.ADMIN]), b)
    assert not Announcement.objects.exists()
    with pytest.raises(ActionNotAllowed, match="Choose who should see"):
        post(head)


def test_attachments_follow_the_audience(client, section, head, make_student, file_root):
    a = post(
        head,
        ("SECTION", None, section["offering"]),
        files=[SimpleUploadedFile("timetable.pdf", b"pdf", content_type="application/pdf")],
    )
    f = a.attachments.get()
    client.force_login(section["students"][0].user)
    assert client.get(reverse("files:download", args=[f.pk])).status_code == 200
    client.force_login(make_student("22CS200", section="I").user)
    assert client.get(reverse("files:download", args=[f.pk])).status_code == 403


def test_pages(client, section, head, master):
    client.force_login(head)
    client.post(
        reverse("announcements:create"),
        {
            "title": "Review 2 schedule",
            "message": "See the timetable.",
            "target": ["ALL", f"BRANCH:{master['cse'].pk}"],
        },
    )
    a = Announcement.objects.get()
    assert set(a.targets.values_list("kind", flat=True)) == {"ALL", "BRANCH"}
    page = client.get(reverse("announcements:edit", args=[a.pk])).content.decode()
    assert f'value="BRANCH:{master["cse"].pk}" checked' in page
    client.force_login(section["students"][0].user)
    assert "Review 2 schedule" in client.get(reverse("announcements:list")).content.decode()


def test_a_dashboard_link_pre_ticks_its_audience(client, section, head):
    import re

    client.force_login(head)
    url = reverse("announcements:create")
    value = f"SECTION:{section['offering'].pk}"
    box = re.compile(rf'<input[^>]*value="{value}"[^>]*?( checked)?>')
    assert box.search(client.get(url, {"target": value}).content.decode()).group(1)
    assert not box.search(client.get(url).content.decode()).group(1)  # without the link, nothing is pre-ticked
