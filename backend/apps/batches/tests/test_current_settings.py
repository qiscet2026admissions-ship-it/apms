"""Every form that changes a Batch first shows what is set now."""

import re

import pytest
from django.urls import reverse

from apps.core import roles


def _current(client, url):
    html = client.get(url).content.decode()
    panel = html.split('class="batch-current"', 1)[1].split("</dl>", 1)[0]
    return dict(re.findall(r"<dt>(.*?)</dt><dd>(.*?)</dd>", panel))


LEADER = "22CS001 User 22CS001"


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("admin_mentor", {"Current Mentor": "User EMP1088"}),
        ("admin_leader", {"Current Leader": LEADER}),
        (
            "admin_move",
            {"Current Mentor": "User EMP1088", "Current Leader": LEADER},
        ),
    ],
)
def test_admin_corrections_show_the_current_setting(client, batch, make_user, name, expected):
    client.force_login(make_user(roles=[roles.ADMIN]))
    assert _current(client, reverse(f"batches:{name}", args=[batch.pk])) == expected


def test_a_batch_without_a_leader_says_none(client, batch, make_user):
    batch.leader = None
    batch.save(update_fields=["leader"])
    client.force_login(make_user(roles=[roles.ADMIN]))
    assert _current(client, reverse("batches:admin_leader", args=[batch.pk])) == {"Current Leader": "None"}


def test_the_preview_shows_current_and_proposed_once(client, section, batch, make_user):
    client.force_login(make_user(roles=[roles.ADMIN]))
    target = section["offering"].mentor_assignments.get(faculty__user=section["menon"])
    html = client.post(
        reverse("batches:admin_mentor", args=[batch.pk]), {"mentor": target.pk, "reason": "Workload"}
    ).content.decode()
    assert "Apply correction" in html and "batch-current" not in html
    assert '<th scope="row">Mentor</th>' in html and '<th scope="row">Batch</th>' not in html


def test_mentor_forms_show_the_current_setting(client, section, batch):
    client.force_login(section["kumar"])
    mentor = {"Current Mentor": "User EMP1088"}
    assert _current(client, reverse("batches:reassign", args=[batch.pk])) == mentor
    edit = _current(client, reverse("batches:edit", args=[batch.pk]))
    assert edit == {**mentor, "Current Leader": LEADER, "Students": "3"}
    transfer = reverse("batches:transfer", args=[batch.pk])
    assert _current(client, transfer) == {**mentor, "Current Leader": LEADER}
    assert "User 22CS001 (Leader)" in client.get(transfer).content.decode()


def test_replacing_a_section_mentor_shows_who_and_how_many(client, section, batch, head):
    client.force_login(head)
    url = reverse("batches:replace_mentor", args=[batch.mentor_assignment_id])
    assert _current(client, url) == {"Current Mentor": "User EMP1088", "Batches": "1"}
