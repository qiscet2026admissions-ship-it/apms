import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.core import roles
from apps.core.permissions import ActionNotAllowed
from apps.projects.models import Project
from apps.saved import services
from apps.saved.models import Shortlist, ShortlistEntry


@pytest.fixture
def shared(people, project):
    shortlist = services.save_shortlist(people.owner, None, name="Exhibition", sharing="INSTITUTION", students=True)
    services.set_shortlists(people.owner, project, {shortlist.pk})
    services.save_remark(people.owner, shortlist.entries.get(), "Strong demo")
    return shortlist


def url(name, *args):
    return reverse(f"saved:{name}", args=args)


def html(response):
    assert response.status_code == 200
    return response.content.decode()


@pytest.mark.parametrize("who", ["admin", "head", "cse_staff"])
def test_nobody_but_the_creator_can_change_a_shortlist(signed_in, people, project, shared, who):
    client, entry = signed_in(getattr(people, who)), shared.entries.get()
    page = html(client.get(url("shortlist", shared.pk)))
    assert "Strong demo" in page and "Edit remark" not in page and url("shortlist_edit", shared.pk) not in page
    assert client.get(url("shortlist_edit", shared.pk)).status_code == 404
    attempts = [
        (url("shortlist_edit", shared.pk), {"name": "Mine now", "sharing": "PRIVATE"}),
        (url("shortlist_delete", shared.pk), {"confirmed": "1"}),
        (url("remark", entry.pk), {"remark": "Changed"}),
        (url("entry_remove", entry.pk), {}),
    ]
    for address, data in attempts:
        assert client.post(address, data).status_code == 404, address
    assert client.post(url("add_to_shortlist", project.pk), {"shortlist": [shared.pk]}).status_code == 403
    shared.refresh_from_db()
    assert shared.name == "Exhibition" and shared.entries.get().remark == "Strong demo"


def test_student_cannot_create_a_shortlist(signed_in, people, project):
    client = signed_in(people.cse_student)
    assert client.get(url("shortlist_new")).status_code == 403
    assert client.post(url("shortlist_new"), {"name": "x", "sharing": "PRIVATE"}).status_code == 403
    assert client.post(url("add_to_shortlist", project.pk), {"new_name": "x"}).status_code == 403
    assert client.get(url("people_search"), {"q": "EMP"}).status_code == 403
    assert not Shortlist.objects.exists()


def test_the_creator_makes_shares_and_deletes_a_shortlist(signed_in, people, master):
    client = signed_in(people.owner)
    form = html(client.get(url("shortlist_new")))
    dept = master["cse_dept"].pk
    assert f'value="{dept}" selected' in form
    assert "Students will see every remark in this shortlist, including ones you add later." in form
    response = client.post(
        url("shortlist_new"), {"name": " Patents ", "sharing": "DEPARTMENT", "department": dept, "students": "on"}
    )
    row = Shortlist.objects.get()
    assert response["Location"] == url("shortlist", row.pk)
    assert (row.name, row.sharing, row.department_id, row.students) == ("Patents", "DEPARTMENT", dept, True)
    client.post(url("shortlist_edit", row.pk), {"name": "Patents", "sharing": "PRIVATE", "students": "on"})
    row.refresh_from_db()
    assert (row.sharing, row.department_id, row.students) == ("PRIVATE", None, False)
    question = "Delete this shortlist and its remarks?"
    assert question in html(client.post(url("shortlist_delete", row.pk)))
    client.post(url("shortlist_delete", row.pk), {"confirmed": "1"})
    assert not Shortlist.objects.exists()
    codes = list(AuditLog.objects.filter(action_code__startswith="shortlist.").order_by("pk"))
    assert [c.action_code for c in codes] == ["shortlist.create", "shortlist.share", "shortlist.delete"]
    assert codes[1].old_value["sharing"] == "DEPARTMENT" and codes[1].new_value["sharing"] == "PRIVATE"
    # Admin reads the audit log but not a private shortlist, so its name stays out.
    assert "Patents" not in "".join(f"{c.old_value}{c.new_value}" for c in codes)


def test_remarks_are_shown_to_students_when_shared_with_them(signed_in, people, project, shared):
    assert "Strong demo" in html(signed_in(people.cse_student).get(url("shortlist", shared.pk)))
    services.save_shortlist(people.owner, shared, name="Exhibition", sharing="INSTITUTION", students=False)
    assert signed_in(people.cse_student).get(url("shortlist", shared.pk)).status_code == 404


def test_turning_students_off_hides_it_from_picked_students_too(signed_in, people):
    picked = [people.picked_student, people.picked_staff]
    row = services.save_shortlist(people.owner, None, name="A", sharing="PEOPLE", students=True, people=picked)
    assert signed_in(people.picked_student).get(url("shortlist", row.pk)).status_code == 200
    services.save_shortlist(people.owner, row, name="A", sharing="PEOPLE", students=False, people=picked)
    assert signed_in(people.picked_student).get(url("shortlist", row.pk)).status_code == 404
    assert signed_in(people.picked_staff).get(url("shortlist", row.pk)).status_code == 200


def test_hod_sees_a_count_instead_of_other_branches(signed_in, people, shared):
    page = html(signed_in(people.ece_hod).get(url("shortlist", shared.pk)))
    assert "1 project outside your branches" in page
    assert "Strong demo" not in page and "Smart Irrigation" not in page
    assert "outside your branches" not in html(signed_in(people.cse_hod).get(url("shortlist", shared.pk)))


def test_closed_semester_project_stays_as_a_title_line_for_viewers(signed_in, people, project, shared, close_semester):
    client = signed_in(people.cse_student)
    close_semester()
    page = html(client.get(url("shortlist", shared.pk)))
    assert "Smart Irrigation" in page and "Strong demo" in page
    assert f'href="{reverse("projects:detail", args=[project.pk])}"' not in page


def test_one_project_can_have_a_different_remark_in_each_shortlist(people, project, shared):
    other = services.save_shortlist(people.owner, None, name="Patents", sharing="PRIVATE")
    services.set_shortlists(people.owner, project, {shared.pk, other.pk})
    services.save_remark(people.owner, other.entries.get(), "File by June")
    assert shared.entries.get().remark == "Strong demo" and other.entries.get().remark == "File by June"


def test_ticking_another_persons_shortlist_is_refused(people, project, shared):
    with pytest.raises(ActionNotAllowed):
        services.set_shortlists(people.cse_staff, project, {shared.pk})


def test_unticking_removes_only_from_own_shortlists(signed_in, people, project, shared):
    mine = services.save_shortlist(people.cse_staff, None, name="Mine", sharing="PRIVATE")
    client, address = signed_in(people.cse_staff), url("add_to_shortlist", project.pk)
    assert "Exhibition" not in html(client.get(address))
    client.post(address, {"shortlist": [mine.pk], "new_name": "Funding", "next": "/project-titles/"})
    assert {e.shortlist.name for e in ShortlistEntry.objects.filter(shortlist__owner=people.cse_staff)} == {
        "Mine",
        "Funding",
    }
    client.post(address, {"was": [e.shortlist_id for e in ShortlistEntry.objects.exclude(shortlist=shared)]})
    assert list(ShortlistEntry.objects.values_list("shortlist", flat=True)) == [shared.pk]


def test_hod_cannot_shortlist_another_branch(people, project):
    row = services.save_shortlist(people.ece_hod, None, name="Mine", sharing="PRIVATE")
    with pytest.raises(ActionNotAllowed):
        services.set_shortlists(people.ece_hod, project, {row.pk})


@pytest.mark.parametrize(
    ("data", "message"),
    [
        ({"name": "Exhibition", "sharing": "PRIVATE"}, "You already have a shortlist with this name."),
        ({"name": "  ", "sharing": "PRIVATE"}, "Enter a name."),
        ({"name": "x" * 101, "sharing": "PRIVATE"}, "A shortlist name can have up to 100 characters."),
        ({"name": "New", "sharing": "DEPARTMENT", "department": ""}, "Choose a department."),
        ({"name": "New", "sharing": "PEOPLE"}, "Choose at least one person."),
        ({"name": "New", "sharing": "PEOPLE", "logins": "EMP1090\nNOBODY"}, "No active account has the ID NOBODY."),
        ({"name": "New", "sharing": "PEOPLE", "logins": "22CS080"}, "22CS080 is a student."),
        ({"name": "New", "sharing": "EVERYWHERE"}, "Choose who can see it."),
    ],
)
def test_form_problems_are_explained_and_keep_what_was_typed(signed_in, people, shared, data, message):
    page = html(signed_in(people.owner).post(url("shortlist_new"), data))
    assert message in page and f'value="{data["name"]}"' in page
    assert Shortlist.objects.count() == 1


def test_selected_people_are_added_by_id_and_kept_when_ticked(signed_in, people):
    client = signed_in(people.owner)
    client.post(url("shortlist_new"), {"name": "A", "sharing": "PEOPLE", "logins": "emp1090, EMP3002"})
    row = Shortlist.objects.get()
    assert {p.user for p in row.people.all()} == {people.cse_staff, people.picked_staff}
    page = html(client.get(url("shortlist_edit", row.pk)))
    assert people.cse_staff.full_name in page
    client.post(url("shortlist_edit", row.pk), {"name": "A", "sharing": "PEOPLE", "person": [people.cse_staff.pk]})
    assert [p.user for p in row.people.all()] == [people.cse_staff]


def test_script_in_a_name_or_remark_is_shown_as_text(signed_in, people, project, shared):
    bad = "<script>alert(1)</script>"
    services.save_shortlist(people.owner, shared, name=bad, sharing="INSTITUTION")
    services.save_remark(people.owner, shared.entries.get(), bad)
    client = signed_in(people.owner)
    pages = [url("shortlist", shared.pk), url("shortlists"), url("shortlist_edit", shared.pk)]
    for page in [*pages, url("add_to_shortlist", project.pk)]:
        assert bad not in html(client.get(page)), page


def test_long_remark_is_refused_and_kept_in_the_form(signed_in, people, shared):
    page = html(signed_in(people.owner).post(url("remark", shared.entries.get().pk), {"remark": "y" * 501}))
    assert "A remark can have up to 500 characters. This one has 501." in page and "y" * 501 in page
    assert shared.entries.get().remark == "Strong demo"


def test_shortlist_of_a_deactivated_creator_is_still_visible(signed_in, people, shared):
    type(people.owner).objects.filter(pk=people.owner.pk).update(is_active=False)
    assert "Strong demo" in html(signed_in(people.cse_staff).get(url("shortlist", shared.pk)))


def test_people_search_returns_students_only_when_students_are_allowed(signed_in, people):
    client, address = signed_in(people.owner), url("people_search")
    names = lambda **q: {row["login"] for row in client.get(address, q).json()["people"]}  # noqa: E731
    assert names(q="22CS080") == set()
    assert names(q="22CS080", students="1") == {"22CS080"}
    assert "EMP1090" in names(q="emp10") and "EMP1088" not in names(q="emp10")  # not the creator
    assert names(q="e") == set()
    type(people.owner).objects.filter(pk=people.cse_staff.pk).update(is_active=False)
    assert "EMP1090" not in names(q="emp10")


def test_only_the_head_can_choose_the_chairman(signed_in, people, make_user):
    """The Chairman sees the Head's lists only (BR-346), so nobody else is offered them."""
    chairman = make_user("CHAIRMAN", roles=[roles.CHAIRMAN], full_name="Sri N. Rao")
    data = {"name": "For visitors", "sharing": "PEOPLE", "logins": "chairman"}
    for who in (people.owner, people.admin):
        client = signed_in(who)
        assert client.get(url("people_search"), {"q": "chairman"}).json() == {"people": []}
        assert "Only the Head of Projects can share a shortlist with the Chairman." in html(
            client.post(url("shortlist_new"), data)
        )
    assert not Shortlist.objects.exists()
    client = signed_in(people.head)
    found = {"id": chairman.pk, "name": "Sri N. Rao", "login": "CHAIRMAN"}
    assert client.get(url("people_search"), {"q": "rao"}).json() == {"people": [found]}
    client.post(url("shortlist_new"), data)
    assert [p.user for p in Shortlist.objects.get(owner=people.head).people.all()] == [chairman]


def test_the_department_choice_names_everyone_who_sees_it(signed_in, people):
    page = html(signed_in(people.owner).get(url("shortlist_new")))
    assert "Department: its staff, its HoD, the Head of Projects, the Principal and Admin" in page


def test_shortlists_tab_separates_mine_from_shared(signed_in, people, shared):
    mine = html(signed_in(people.owner).get(url("shortlists")))
    assert "Shared with me" not in mine and "1 project · Institution · Students can see it" in mine
    theirs = html(signed_in(people.cse_staff).get(url("shortlists")))
    assert "Shared with me" in theirs and people.owner.full_name in theirs


def test_shortlist_page_uses_the_same_queries_as_it_grows(signed_in, people, project, shared):
    from apps.batches.models import Batch

    b, client, address = project.batch, signed_in(people.cse_staff), url("shortlist", shared.pk)

    def count():
        with CaptureQueriesContext(connection) as captured:
            client.get(address)
        return len(captured)

    count()
    few = count()
    for number in range(2, 26):
        Batch.objects.create(offering=b.offering, mentor_assignment=b.mentor_assignment, number=number)
    for p in Project.objects.exclude(pk=project.pk):
        ShortlistEntry.objects.create(shortlist=shared, project=p)
    assert count() == few


def test_every_list_offers_add_to_shortlist_to_staff_only(signed_in, people, project):
    params = {"year": "", "branch": "", "section": ""}
    link = url("add_to_shortlist", project.pk)
    assert link in html(signed_in(people.ece_staff).get(reverse("reports:titles"), params))
    assert link not in html(signed_in(people.cse_student).get(reverse("reports:titles"), params))
    assert link in html(signed_in(people.cse_hod).get(reverse("projects:detail", args=[project.pk])))


def test_the_audit_page_never_shows_a_shortlist_name(signed_in, people):
    services.save_shortlist(people.owner, None, name="ZZSecret", sharing="PRIVATE")
    page = html(signed_in(people.admin).get(reverse("audit:log")))
    assert "shortlist" in page.lower() and "ZZSecret" not in page


def test_unticking_a_shortlist_with_a_remark_asks_first(signed_in, people, project, shared):
    client, address = signed_in(people.owner), url("add_to_shortlist", project.pk)
    assert f'name="was" value="{shared.pk}"' in html(client.get(address))
    data = {"was": [shared.pk], "new_name": "Patents", "next": "/projects/"}
    page = html(client.post(address, data))
    assert "Strong demo" not in page and "remark" in page and f'name="was" value="{shared.pk}"' in page
    assert shared.entries.get().remark == "Strong demo" and people.owner.shortlists.count() == 1
    assert client.post(address, data | {"confirmed": "1"})["Location"] == "/projects/"
    assert not shared.entries.exists()
    assert people.owner.shortlists.get(name="Patents").entries.get().project == project


def test_an_old_add_page_does_not_undo_a_later_change(signed_in, people, project, shared):
    client, address = signed_in(people.owner), url("add_to_shortlist", project.pk)
    client.post(address, {"new_name": "Patents"})  # opened before the project joined "Exhibition"
    assert shared.entries.get().remark == "Strong demo"
    services.remove_entry(people.owner, shared.entries.get())
    client.post(address, {"was": [shared.pk], "shortlist": [shared.pk]})  # opened before it left
    assert not shared.entries.exists()


def test_the_list_counts_only_what_an_hod_can_see(signed_in, people, shared):
    page = html(signed_in(people.ece_hod).get(url("shortlists")))
    assert "Exhibition" in page and "0 projects" in page


def test_the_tabs_show_how_many_are_saved(signed_in, people, project, shared):
    services.set_bookmark(people.owner, project, True)
    page = " ".join(html(signed_in(people.owner).get(url("bookmarks"))).split())
    assert 'Bookmarks <span class="text-secondary ms-1">1</span>' in page
    assert 'Following <span class="text-secondary ms-1">0</span>' in page
    assert 'Shortlists <span class="text-secondary ms-1">1</span>' in page
