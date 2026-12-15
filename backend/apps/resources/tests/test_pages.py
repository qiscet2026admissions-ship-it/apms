from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from pytest_django.asserts import assertContains, assertNotContains, assertRedirects

from apps.core import roles
from apps.core.navigation import menu_for
from apps.resources.models import Resource
from apps.years import services as years
from apps.years.models import AcademicYear


def test_publisher_form_and_detail_round_trip(client, head, semester, file_root):
    client.force_login(head)
    create = reverse("resources:create")
    form = client.get(create, {"semester": semester.pk})
    assert form.context["form"]["audience"] == Resource.Audience.BOTH
    assertContains(form, f'<option value="{semester.pk}" selected>{semester}</option>', html=True)
    assertContains(form, 'name="link_label"', count=10)
    assertContains(form, 'name="link_url"', count=10)

    response = client.post(
        create,
        {
            "title": "Project guide",
            "summary": "<b>Read this</b>\n\nBefore the review.",
            "semester": semester.pk,
            "pinned": "on",
            "link_label": ["Checklist", "", "Sample"],
            "link_url": ["https://example.com/checklist", "", "http://example.com/sample"],
            "files": [
                SimpleUploadedFile("guide.pdf", b"sample pdf", content_type="application/pdf"),
                SimpleUploadedFile("sample.html", b"<p>Sample</p>", content_type="text/html"),
            ],
        },
    )
    resource = Resource.objects.get()
    detail = reverse("resources:detail", args=[resource.pk])
    assertRedirects(response, detail)
    assert resource.pinned and resource.semester == semester
    assert list(resource.links.values_list("position", "label")) == [(0, "Checklist"), (1, "Sample")]
    pdf = resource.attachments.get(original_file_name="guide.pdf")
    html = resource.attachments.get(original_file_name="sample.html")
    assert (file_root / pdf.storage_path).is_file()

    page = client.get(detail)
    assertContains(page, "&lt;b&gt;Read this&lt;/b&gt;")
    assertContains(page, 'href="https://example.com/checklist" rel="noopener noreferrer" target="_blank"')
    assertContains(page, reverse("files:download", args=[html.pk]))
    assertContains(page, reverse("files:view", args=[pdf.pk]))
    assertNotContains(page, reverse("files:view", args=[html.pk]))

    edit = reverse("resources:edit", args=[resource.pk])
    assertContains(client.get(edit), 'value="http://example.com/sample"')
    edited = client.post(
        edit,
        {
            "title": "Revised project guide",
            "audience": Resource.Audience.MENTORS,
            "semester": "",
            "remove": ["invalid", str(html.pk)],
            "link_label": ["Sample"],
            "link_url": ["http://example.com/revised"],
        },
    )
    assertRedirects(edited, detail)
    resource.refresh_from_db()
    assert resource.title == "Revised project guide"
    assert not resource.pinned and resource.semester is None
    assert list(resource.attachments.all()) == [pdf]
    assert resource.links.get().url == "http://example.com/revised"


def test_invalid_input_keeps_the_posted_form_and_creates_no_resource(client, head, semester):
    client.force_login(head)
    create = reverse("resources:create")
    invalid = client.get(create, {"semester": "9999999999999999999999999999999999999"})
    assertContains(invalid, "Choose an available semester.")
    assert invalid.context["form"]["semester_id"] == ""

    post = {
        "title": "Keep this title",
        "summary": "Keep this summary",
        "audience": Resource.Audience.STUDENTS,
        "semester": str(semester.pk),
        "link_label": ["Keep this label", "Needs an address"],
        "link_url": ["https://example.com/a"],
    }
    response = client.post(create, post)
    assertContains(response, "Each link needs a label and an address.")
    assertContains(response, 'value="Keep this title"')
    assertContains(response, "Keep this summary")
    assertContains(response, 'value="STUDENTS" checked')
    assertContains(response, f'value="{semester.pk}" selected')
    assertContains(response, 'value="https://example.com/a"')
    assertContains(response, 'value="Needs an address"')

    response = client.post(create, post | {"semester": "unknown", "link_label": ["Valid"]})
    assertContains(response, "Choose an available semester.")
    assertNotContains(response, f'value="{semester.pk}" selected')
    assert not Resource.objects.exists()


def test_semester_options_include_draft_and_archived_years(client, head, semester, make_user):
    draft = years.create_year(head, 2027)
    archived = AcademicYear.objects.create(
        name=AcademicYear.name_for(2025),
        start_year=2025,
        end_year=2026,
        status=AcademicYear.Status.ARCHIVED,
        created_by=head,
    )
    old_semester = archived.semesters.create(semester_no=2, project_no=2)
    active_year = semester.academic_year
    for publisher in (head, make_user(roles=[roles.ADMIN])):
        client.force_login(publisher)
        form = client.get(reverse("resources:create"))
        semesters = list(form.context["semesters"].values())
        assert [item.academic_year for item in semesters] == [draft, draft, active_year, active_year, archived]
        assertContains(form, str(old_semester))
        assertContains(form, "Not tied to a semester")
        assert form.context["form"]["semester_id"] == ""


def test_draft_year_discard_preserves_resources(client, head, save_resource):
    draft = years.create_year(head, 2026)
    semester = draft.semesters.get(semester_no=1)
    resource = save_resource(semester=semester)
    action = reverse("years:action", args=[draft.pk])
    client.force_login(head)

    response = client.post(action, {"action": "discard"}, follow=True)
    assertContains(response, "make them standing before discarding it")
    assert Resource.objects.filter(pk=resource.pk, semester=semester).exists()

    save_resource(resource=resource, semester=None)
    response = client.post(action, {"action": "discard"}, follow=True)
    assertContains(response, f"Draft {draft.name} discarded.")
    assert not AcademicYear.objects.filter(pk=draft.pk).exists()
    assert Resource.objects.filter(pk=resource.pk, semester__isnull=True).exists()


def test_reader_list_detail_and_publisher_actions(client, make_user, save_resource):
    handout = save_resource(title="Student handout", audience=Resource.Audience.STUDENTS)
    mentors = save_resource(title="Mentor reference", audience=Resource.Audience.MENTORS)
    listing = reverse("resources:list")
    detail = reverse("resources:detail", args=[handout.pk])
    edit = reverse("resources:edit", args=[handout.pk])
    withdraw = reverse("resources:withdraw", args=[handout.pk])
    assert client.get(listing).status_code == 302

    client.force_login(make_user(roles=[roles.STUDENT]))
    page = client.get(listing)
    assertContains(page, handout.title)
    assertNotContains(page, mentors.title)
    assertNotContains(page, reverse("resources:create"))
    assertNotContains(client.get(detail), edit)
    assert client.get(reverse("resources:detail", args=[mentors.pk])).status_code == 404
    assert client.get(reverse("resources:edit", args=[mentors.pk])).status_code == 404
    assert client.get(edit).status_code == 403
    assert client.post(withdraw).status_code == 403

    client.force_login(make_user(roles=[roles.REVIEWER]))
    assertContains(client.get(listing), "No resources")
    assert client.get(detail).status_code == 404


def test_withdraw_and_restore_redirect_to_detail_and_update_reader_visibility(client, make_user, save_resource):
    resource = save_resource()
    later_head = make_user(roles=[roles.HEAD])
    student = make_user(roles=[roles.STUDENT])
    detail = reverse("resources:detail", args=[resource.pk])
    withdraw = reverse("resources:withdraw", args=[resource.pk])
    restore = reverse("resources:restore", args=[resource.pk])
    client.force_login(later_head)
    assert client.get(withdraw).status_code == 405
    assert client.get(restore).status_code == 405
    assertContains(client.get(detail), f'action="{withdraw}"')
    assertRedirects(client.post(withdraw), detail)
    assertContains(client.get(detail), f'action="{restore}"')
    assertContains(client.get(reverse("resources:list")), "Withdrawn")

    client.force_login(student)
    assert client.get(detail).status_code == 404
    client.force_login(later_head)
    assertRedirects(client.post(restore), detail)
    client.force_login(student)
    assertContains(client.get(detail), resource.title)


def test_catalog_paginates_with_uncapped_pins_first(client, head, save_resource):
    first_pin = save_resource(pinned=True)
    second_pin = save_resource(pinned=True)
    others = [save_resource(title=f"Guide {i}") for i in range(39)]
    client.force_login(head)
    listing = reverse("resources:list")
    page = client.get(listing).context["page"]
    assert len(page) == 40
    assert page.object_list[:3] == [second_pin, first_pin, others[-1]]
    assert list(client.get(listing, {"page": 2}).context["page"]) == [others[0]]


def test_resources_menu_entries():
    url = reverse("resources:list")
    groups = {roles.ADMIN: "Records", roles.HEAD: "Share", roles.MENTOR: "Explore", roles.STUDENT: ""}
    for role, group in groups.items():
        entry = next(entry for entry in menu_for(role, url) if entry["href"] == url)
        assert entry["group"] == group and entry["current"] == "page"
    assert all(entry["href"] != url for entry in menu_for(roles.REVIEWER, url))
