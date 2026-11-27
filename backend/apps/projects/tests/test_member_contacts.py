"""The project page lists each Batch member's mobile number and email for everyone who may open it."""

from django.urls import reverse

from apps.accounts.models import User


def _overview(client, user, batch):
    client.force_login(user)
    return client.get(reverse("projects:detail", args=[batch.project.pk])).content.decode()


def _members_card(client, user, batch):
    return _overview(client, user, batch).split('id="batch-members"')[1].split("</ul>")[0]


def _set_contact(roll, phone, email):
    User.objects.filter(login_id=roll).update(phone=phone, email=email)


def test_batchmate_sees_mobile_and_email_links(client, batch, section):
    _set_contact("22CS002", "9876543210", "ravi@example.edu")
    html = _overview(client, section["students"][0].user, batch)
    assert 'href="tel:9876543210"' in html and 'href="mailto:ravi@example.edu"' in html


def test_mentor_sees_member_contacts(client, batch, section):
    _set_contact("22CS003", "9123456780", "")
    html = _overview(client, section["kumar"], batch)
    assert 'href="tel:9123456780"' in html


def test_missing_contact_says_not_added(client, batch, section):
    html = _members_card(client, section["kumar"], batch)
    assert 'href="tel:' not in html and 'href="mailto:' not in html and "—" not in html
    assert html.count("No contact details") == 1  # one quiet note for the list, not one per member


def test_leader_is_marked_in_the_member_list_only(client, batch, section):
    html = _overview(client, section["kumar"], batch)
    card = html.split('id="batch-members"')[1].split("</ul>")[0]
    leader_row = card.split("<li")[1]
    assert section["students"][0].user.full_name in leader_row and ">Leader<" in leader_row
    assert card.count(">Leader<") == 1 and "Batch Leader" not in html


def test_members_show_their_photo_avatar(client, batch, section):
    html = _overview(client, section["kumar"], batch)
    assert html.count("student-avatar-link") >= 3
