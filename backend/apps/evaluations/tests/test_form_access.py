"""Evaluation screen: named AB boxes, visible invalid marks, announced autosave, phone cards, fewer queries."""

from django.contrib.staticfiles import finders
from django.urls import reverse

from apps.evaluations import services


def _page(client, w, batch=None):
    client.force_login(w["shah"].user)
    return client.get(
        reverse("evaluations:form", args=[w["r1"].pk, (batch or w["b1"]).pk, "reviewer"])
    ).content.decode()


def test_each_absent_box_names_its_student(client, review_world):
    html = _page(client, review_world)
    member = services.members(review_world["b1"])[0]
    assert f'aria-label="AB, absent: {member.enrollment.student.user.full_name}"' in html


def test_marks_carry_their_range_as_visible_help(client, review_world):
    html = _page(client, review_world)
    field = html.split('class="form-control form-control-sm score-input', 1)[1].split(">", 1)[0]
    hint_id = field.split('aria-describedby="', 1)[1].split('"', 1)[0]
    assert f'id="{hint_id}"' in html and 'class="invalid-feedback"' in html


def test_autosave_status_is_announced(client, review_world):
    assert 'id="autosave-state" aria-live="polite"' in _page(client, review_world)


def test_phone_cells_carry_their_criterion_name(client, review_world):
    html = _page(client, review_world)
    assert 'data-label="' in html.split("eval-grid", 1)[1]


def test_phone_and_touch_css():
    css = open(finders.find("css/app.css"), encoding="utf-8").read()
    assert ".eval-grid tbody tr { display: flex;" in css
    assert ".score-input { min-height: 2.75rem; }" in css


def test_marks_and_absences_load_once(client, review_world, django_assert_max_num_queries):
    w = review_world
    services.get_or_start(w["shah"].user, w["r1"], w["b1"], "REVIEWER")
    client.force_login(w["shah"].user)
    url = reverse("evaluations:form", args=[w["r1"].pk, w["b1"].pk, "reviewer"])
    client.get(url)  # the first view also creates the project's milestone rows
    with django_assert_max_num_queries(60):  # 59 before marks etc. loaded once; +Progress; +earlier remarks, register
        client.get(url)


# ------------------------------------------------------------------ documents and progress


from apps.evaluations.tests.test_evaluations import published, upload  # noqa: E402, F401  (fixture)


def _form(client, user, p, kind="reviewer"):
    client.force_login(user)
    return client.get(reverse("evaluations:form", args=[p["r1"].pk, p["b1"].pk, kind])).content.decode()


def test_a_pdf_document_can_be_read_in_the_page(client, published):  # noqa: F811
    p = published
    v = services.upload(p["students"][0], p["r1"], p["b1"], p["r1"].documents.get(name="Slides"), upload())
    html = _form(client, p["shah"], p)
    assert f'href="{reverse("files:view", args=[v.file_id])}"' in html and "data-doc-view" in html
    assert f'href="{reverse("files:download", args=[v.file_id])}"' in html


def test_a_zip_document_says_download_to_view(client, published):  # noqa: F811
    from django.core.files.uploadedfile import SimpleUploadedFile

    p = published
    zipped = SimpleUploadedFile("code.zip", b"PK", content_type="application/zip")
    services.upload(p["students"][0], p["r1"], p["b1"], p["r1"].documents.get(name="Slides"), zipped)
    html = _form(client, p["shah"], p)
    assert "Download to view" in html and "data-doc-view" not in html


def test_progress_card_shows_milestones_and_trl_against_the_review(client, published):  # noqa: F811
    p = published
    p["r1"].expected_trl = 5
    p["r1"].save(update_fields=["expected_trl"])
    html = _form(client, p["shah"], p)
    card = html.split('id="eval-progress"', 1)[1].split('id="eval-files"', 1)[0]
    assert 'class="eval-ms-no">M1' in card and "TRL 1" in card and "expected 5" in card and "text-warning" in card


def test_only_reviewers_get_the_challenge_link_and_mentors_get_the_project_link(client, published):  # noqa: F811
    p = published
    reviewer = _form(client, p["shah"], p)
    mentor = _form(client, p["kumar"], p, kind="mentor")
    assert "Challenge Milestone / TRL" in reviewer and "Challenge Milestone / TRL" not in mentor
    assert "Update on the project page" in mentor


def test_documents_stay_openable_on_a_submitted_evaluation(client, published):  # noqa: F811
    from apps.evaluations.tests.test_evaluations import full_marks

    p = published
    doc = p["r1"].documents.get(name="Slides")
    services.upload(p["students"][0], p["r1"], p["b1"], doc, upload())
    ev = services.get_or_start(p["shah"], p["r1"], p["b1"], "REVIEWER")
    services.submit(p["shah"], ev, full_marks(ev), [])
    html = _form(client, p["shah"], p)
    assert html.index('id="eval-evidence"') < html.index("data-doc-view") < html.index("<fieldset disabled>")
    assert "This evaluation is submitted and locked." in html


def test_dialog_buttons_get_touch_height():
    css = open(finders.find("css/app.css"), encoding="utf-8").read()
    touch = css.split("/* Touch: 44px hit areas without changing what is drawn */", 1)[1].split("\n}", 1)[0]
    assert ".photo-zoom-bar .btn, .doc-viewer-head .btn { min-height: 2.75rem; min-width: 2.75rem; }" in touch


# ------------------------------------------------------------------ phone order and Progress summary


def test_evidence_disclosure_precedes_the_marksheet_and_starts_closed(client, review_world):
    html = _page(client, review_world)
    evidence = html.split('<details class="eval-evidence"', 1)[1].split(">", 1)[0]
    assert " open" not in evidence
    assert (
        html.index('id="eval-evidence"')
        < html.index('id="eval-files"')
        < html.index("eval-marks")
        < html.index("eval-finish")
        < html.index("eval-completion")
    )


def test_two_columns_and_header_search_need_room_measured_in_text_size(client, review_world):
    """Large text keeps one column, hides the header search and wraps the project row (rem, not px)."""
    html = _page(client, review_world)
    assert 'id="eval-form" class="eval-form"' in html
    assert 'class="container-xl header-bar"' in html
    assert 'class="header-search-form me-3" role="search"' in html and "d-lg-flex me-3" not in html
    css = open(finders.find("css/app.css"), encoding="utf-8").read()
    assert ".eval-form { container: eval-form / inline-size; }" in css
    assert "@container eval-form (max-width: 42rem)" in css
    assert "@container eval-sheet (min-width: 60rem)" in css
    assert "@container header-bar (min-width: 44rem) { .header-search-form { display: flex; } }" in css
    assert ".eval-project-line { display: flex; flex-wrap: wrap;" in css


def test_icon_glyphs_are_hidden_from_the_accessible_name(client, published):  # noqa: F811
    p = published
    page = _form(client, p["kumar"], p, kind="mentor")
    assert '<i class="ti ti-send me-1" aria-hidden="true"></i>Submit Evaluation' in page
    assert 'title="Notifications" aria-label="Notifications' in page
    assert 'title="Announcements" aria-label="Announcements' in page
    assert '<i class="ti ti-bell fs-2" aria-hidden="true"></i>' in page
    assert 'nav-link-icon d-md-none d-lg-inline-block"><i class="ti ti-' in page
    assert all('aria-hidden="true"' in s.split("</i>")[0] for s in page.split('class="nav-link-icon')[1:])


def test_autosave_reason_is_announced(client, review_world):
    assert 'id="autosave-error" role="alert"' in _page(client, review_world)
    js = open(finders.find("js/evaluation-sheet.js"), encoding="utf-8").read()
    assert "saveError.textContent = problem" in js


def test_progress_folds_into_one_line_at_every_width(client, published):  # noqa: F811
    """The milestone list starts closed even with overdue milestones; its summary line says so."""
    p = published
    html = _form(client, p["shah"], p)
    assert '<details class="eval-milestones">' in html and '<details class="eval-milestones" open>' not in html
    assert "Milestones: 0 of" in html


def test_collapsed_milestones_summary_counts_every_overdue_milestone(client, published):  # noqa: F811
    import datetime

    from django.utils import timezone

    from apps.projects.models import MilestoneProgress

    p = published
    _form(client, p["shah"], p)  # first view creates the progress rows
    rows = MilestoneProgress.objects.filter(project__batch=p["b1"]).order_by("definition__sequence_no")
    later, past = timezone.now() + datetime.timedelta(days=60), timezone.now() - datetime.timedelta(days=5)

    def summary():
        page = _form(client, p["shah"], p)
        return page.split('<details class="eval-milestones">')[1].split("</summary>")[0]

    rows.update(effective_deadline=later)
    MilestoneProgress.objects.filter(pk__in=[r.pk for r in rows[:2]]).update(effective_deadline=past)
    # The folded line names how many, not just the first.
    assert 'approved · <span class="text-danger">2 overdue</span>' in summary()
    MilestoneProgress.objects.filter(pk=rows[1].pk).update(effective_deadline=later)
    assert 'approved · <span class="text-danger">M1 overdue</span>' in summary()


def test_sidebar_brand_sits_inside_a_landmark(client, published):  # noqa: F811
    p = published
    page = _form(client, p["kumar"], p, kind="mentor")
    assert '<nav class="navbar navbar-vertical navbar-expand-lg" aria-label="Main"' in page
    sidebar = page.split('aria-label="Main"')[1].split('id="sidebar-menu"')[0]
    assert "navbar-brand" in sidebar and "navbar-toggler" in sidebar


def test_remaining_touch_targets_are_44px():
    css = open(finders.find("css/app.css"), encoding="utf-8").read()
    assert ".eval-evidence-actions > *, .eval-completion .btn, .photo-remove" in css
    assert ".doc-actions .btn, .eval-progress .card-footer a, .eval-register .card-footer a" in css
    assert ".eval-sheet .eval-ab { min-width: 2.75rem; }" in css


# ------------------------------------------------------------------ code review fixes


def test_next_after_submit_stays_with_the_same_kind_of_work(review_world, head):
    """A Mentor who also reviews, finishing Reviewer work, is not sent to their open Mentor evaluation."""
    from apps.core import roles
    from apps.reviews import scheduling

    w = review_world
    kumar = w["kumar"] if "kumar" in w else w["b1"].mentor_assignment.faculty.user
    kumar.grant_role(roles.REVIEWER)
    scheduling.assign_reviewer(head, w["r1"], w["b2"], kumar.faculty)
    assert any(r["kind"] == "MENTOR" for r in services.my_worklist(kumar))  # Mentor work is still open
    assert services.next_to_evaluate(kumar, w["r1"], w["b2"], "REVIEWER") is None


def test_typed_marks_are_saved_when_the_page_is_left_mid_pause():
    js = open(finders.find("js/evaluation-sheet.js"), encoding="utf-8").read()
    assert "addEventListener('pagehide'" in js and "keepalive: true" in js


def test_only_saving_forms_switch_off_the_leave_warning():
    js = open(finders.find("js/unsaved.js"), encoding="utf-8").read()
    assert "e.target.hasAttribute('data-unsaved-form')" in js
    assert "submitting = true;  // any save on the page may leave it" not in js


# ------------------------------------------------------------------ student photos, title and Leader


def test_students_show_photos_or_initials_and_the_leader_is_marked(client, review_world):
    from django.core.files.uploadedfile import SimpleUploadedFile

    from apps.academics import photos

    w = review_world
    members = services.members(w["b1"])
    first = members[0].enrollment.student
    picture = SimpleUploadedFile("p.jpg", b"\xff\xd8\xff\xe0" + b"0" * 40, "image/jpeg")
    photos.set_photo(first.user, first, picture, "STUDENT")
    first.refresh_from_db()
    html = _page(client, w)
    assert reverse("files:view", args=[first.photo_id]) in html  # a photo
    assert "student-avatar-none" in html  # the no-photo thumbnail for the others
    leader = w["b1"].leader
    leader_member = next(m for m in members if m.enrollment.student_id == leader.pk)
    row = html.split(f'data-row="{leader_member.pk}"', 1)[1].split("</tr>", 1)[0]
    assert ">Leader<" in row


def test_header_names_the_review_section_and_project_once(client, review_world):
    w = review_world
    html = _page(client, w)
    pretitle = html.split('class="page-pretitle">', 1)[1].split("</div>", 1)[0]
    assert str(w["b1"].offering) in pretitle and "Leader" not in pretitle
    assert "Batch" not in pretitle  # the Batch list beside the title names it
    line = html.split('class="eval-project', 1)[1].split("</div>", 1)[0]
    assert (w["b1"].project.title or "No project title yet") in line


def test_a_project_without_a_title_says_so(client, review_world):
    from apps.projects.models import Project

    w = review_world
    Project.objects.filter(pk=w["b1"].project.pk).update(title="")
    line = _page(client, w).split('class="eval-project', 1)[1].split("</div>", 1)[0]
    assert "No project title yet" in line


def test_photos_are_cached_privately(make_user, file_root):
    from django.core.files.uploadedfile import SimpleUploadedFile

    from apps.files import services as files

    picture = SimpleUploadedFile("p.png", b"\x89PNG\r\n\x1a\n0", "image/png")
    record = files.store(picture, make_user("U1"), "profile-photos")
    assert files.view_response(record)["Cache-Control"] == "private, max-age=3600"


# ------------------------------------------------------------------ accessibility and reflow fixes


def test_large_text_and_phone_labels_wrap():
    css = open(finders.find("css/app.css"), encoding="utf-8").read()
    assert ".eval-grid .eval-mark-cell { white-space: normal; overflow-wrap: anywhere; }" in css
    assert ".eval-group-mark label { font-weight: 600; overflow-wrap: anywhere; }" in css
    assert ".page-header .page-title { font-size: 1.625rem; flex-wrap: wrap;" in css
    assert ".eval-other .card-header { flex-wrap: wrap;" in css


def test_focus_rings_are_solid_primary():
    css = open(finders.find("css/app.css"), encoding="utf-8").read()
    assert ".btn:focus-visible { outline: 2px solid var(--tblr-primary); outline-offset: 2px; }" in css
    assert ".disclosure > summary:focus-visible { outline: 0; box-shadow: inset 0 0 0 2px var(--tblr-primary); }" in css


def test_milestones_summary_and_header_icons_are_44px_on_touch():
    css = open(finders.find("css/app.css"), encoding="utf-8").read()
    assert ".eval-milestones > summary { min-height: 2.75rem;" in css
    assert "header .user-menu-toggle::after" in css and ".role-select { min-height: 2.75rem; }" in css


def test_the_pdf_viewer_takes_focus_back_from_the_plugin():
    js = open(finders.find("js/doc-viewer.js"), encoding="utf-8").read()
    assert "view.tabIndex = -1" in js and "window.addEventListener('blur'" in js and "setTimeout(refocus, 400)" in js


def test_link_buttons_answer_space():
    js = open(finders.find("js/photo-zoom.js"), encoding="utf-8").read()
    assert "e.key !== ' '" in js and 'a[role="button"].photo-remove' in js


def test_autosave_tells_a_signed_out_user_apart_from_a_lost_connection():
    js = open(finders.find("js/evaluation-sheet.js"), encoding="utf-8").read()
    assert "Your session ended. Sign in again in a new tab and retry." in js and "response.redirected" in js
    assert "Check your connection and retry." in js


def test_the_form_reads_the_documents_once(client, review_world, monkeypatch):
    calls = []
    real = services.submissions_for
    monkeypatch.setattr(services, "submissions_for", lambda *a: calls.append(a) or real(*a))
    _page(client, review_world)
    assert len(calls) == 1


# ------------------------------------------------------------------ locked remarks


def test_locked_remarks_read_as_text_not_a_disabled_box(client, review_world):
    w = review_world
    ev = services.get_or_start(w["shah"].user, w["r1"], w["b1"], "REVIEWER")
    type(ev).objects.filter(pk=ev.pk).update(status="SUBMITTED", remarks="Line one\nLine two")
    html = _page(client, w)
    assert '<textarea class="form-control" id="remarks"' not in html
    assert '<div class="form-control-plaintext" id="remarks">Line one<br>Line two</div>' in html
    assert "(optional)" not in html.split('id="remarks"', 1)[0].rsplit("eval-finish", 1)[1]


def test_locked_empty_remarks_say_so(client, review_world):
    w = review_world
    ev = services.get_or_start(w["shah"].user, w["r1"], w["b1"], "REVIEWER")
    type(ev).objects.filter(pk=ev.pk).update(status="SUBMITTED", remarks="")
    assert '<div class="form-control-plaintext" id="remarks">No remarks</div>' in _page(client, w)


def test_draft_remarks_stay_an_optional_textarea(client, review_world):
    html = _page(client, review_world)
    assert '<textarea class="form-control" id="remarks"' in html and "(optional)" in html


def test_round1_touch_and_focus_css():
    css = open(finders.find("css/app.css"), encoding="utf-8").read()
    assert ".navbar-vertical .navbar-toggler:focus-visible { outline: 2px solid #fff;" in css
    assert ".eval-register .card-footer a" in css
    assert ".eval-sheet .eval-ab { min-width: 2.75rem; }" in css
    assert ".card-table > tbody:last-child > tr:last-child > th { border-bottom-width: 0; }" in css


def test_the_reviewers_submitted_scores_sit_in_mentors_evidence_panel(client, published):  # noqa: F811
    from apps.evaluations.tests.test_evaluations import full_marks

    p = published
    ev = services.get_or_start(p["shah"], p["r1"], p["b1"], "REVIEWER")
    services.submit(p["shah"], ev, full_marks(ev), [])
    html = _form(client, p["kumar"], p, "mentor")
    assert html.index('id="eval-evidence"') < html.index("eval-other") < html.index('id="eval-form"')


# ------------------------------------------------------------------ round 3


def test_file_links_name_their_file(client, published):  # noqa: F811
    p = published
    v = services.upload(p["students"][0], p["r1"], p["b1"], p["r1"].documents.get(name="Slides"), upload())
    html = _form(client, p["shah"], p)
    hidden = f'<span class="visually-hidden"> Slides v{v.version_no}</span>'
    assert f"View{hidden}</a>" in html and f"Download{hidden}</a>" in html


def test_the_progress_register_title_is_a_heading(client, review_world):
    from apps.evaluations.tests.test_earlier_and_register import _log

    _log(review_world["b1"].project, 1)
    html = _page(client, review_world)
    summary = html.split('id="eval-register"', 1)[1].split("</summary>", 1)[0]
    assert '<h2 class="card-title">Progress register</h2>' in summary and "1 entry" in summary


def test_ab_and_status_have_their_own_columns(client, review_world):
    html = _page(client, review_world)
    row = html.split("<tr data-row=", 1)[1].split("</tr>", 1)[0]
    assert row.index("eval-student-identity") < row.index('name="absent"') < row.index("score-input")
    assert row.index("score-input") < row.index("data-student-status")


def test_phone_marks_go_to_one_column_with_large_text():
    css = open(finders.find("css/app.css"), encoding="utf-8").read()
    assert ".eval-grid td[data-label] { flex: 1 1 max(calc(50% - .5rem), min(100%, 9rem)); }" in css


def test_the_reviewers_remarks_keep_their_line_breaks(client, published):  # noqa: F811
    from apps.evaluations.tests.test_evaluations import full_marks

    p = published
    ev = services.get_or_start(p["shah"], p["r1"], p["b1"], "REVIEWER")
    services.submit(p["shah"], ev, full_marks(ev), [], "Good demo.\nFix the wiring.")
    html = _form(client, p["kumar"], p, "mentor")
    card = html.split("eval-other", 1)[1].split('class="eval-main"', 1)[0]
    assert "Good demo.<br>Fix the wiring." in card


def test_empty_marks_and_ab_boxes_have_a_visible_boundary():
    css = open(finders.find("css/app.css"), encoding="utf-8").read()
    assert ".score-input:enabled:not(:focus):not(.is-invalid), .eval-ab input:enabled" in css
    assert ".student-avatar-none { color: var(--tblr-secondary);" in css


def test_remarks_box_has_a_visible_boundary():
    css = open(finders.find("css/app.css"), encoding="utf-8").read()
    rule = next(line for line in css.splitlines() if line.startswith(".score-input:enabled:not(:focus)"))
    assert "textarea#remarks:enabled:not(:focus):not(.is-invalid)" in rule
    assert rule.endswith("{ border-color: oklch(0.62 0 0); }")


def test_student_score_appears_after_all_applicable_marks_are_saved(client, review_world):
    w = review_world
    reviewer = w["shah"].user
    ev = services.get_or_start(reviewer, w["r1"], w["b1"], "REVIEWER")
    first, second, *_ = services.members(w["b1"])
    individual, group = ev.rubric.sections.all()
    own_marks = {(c.pk, first.pk): n for c, n in zip(individual.criteria.all(), [4, 8, 8, 5], strict=True)}
    group_marks = {(c.pk, None): n for c, n in zip(group.criteria.all(), [4, 8, 8, 5], strict=True)}

    def row(html, member):
        return html.split(f'data-student-status="{member.pk}"', 1)[1].split("</td>", 1)[0]

    services.save_draft(reviewer, ev, own_marks, [second.pk])
    html = _page(client, w)
    assert "Waiting for group marks" in row(html, first) and "Waiting for group marks" in row(html, second)
    assert '<span data-remaining aria-live="polite">8 marks left</span>' in html
    services.save_draft(reviewer, ev, own_marks | group_marks, [second.pk])
    html = _page(client, w)
    assert f'<span data-score="{first.pk}">5</span>/6' in row(html, first)
    assert f'<span data-score="{second.pk}">3</span>/6' in row(html, second)
    assert "4 marks left" in html and 'data-eval-submit hidden' in html


# ------------------------------------------------------------------ shared header user menu and Milestones cue


def test_the_user_menu_is_kept_inside_a_phone_window(client, review_world):
    """At large text sizes the wrapped toggle sits near the left edge; menu-fit.js slides the menu back inside."""
    html = _page(client, review_world)
    assert "js/menu-fit.js" in html
    js = open(finders.find("js/menu-fit.js"), encoding="utf-8").read()
    assert "'shown.bs.dropdown'" in js and "'hidden.bs.dropdown'" in js and "classList.add('is-fitted')" in js
    css = open(finders.find("css/app.css"), encoding="utf-8").read()
    assert ".navbar .dropdown-menu.is-fitted, .navbar .dropdown-menu.is-fitted .dropdown-item { min-width: 0;" in css


def test_the_user_menu_toggle_is_named_by_its_visible_text(client, review_world):
    """No aria-label override: the shown name and role stay in the accessible name (WCAG 2.5.3)."""
    html = _page(client, review_world)
    toggle = html.split('class="nav-link user-menu-toggle', 1)[1].split("</a>", 1)[0]
    assert "aria-label" not in toggle.split(">", 1)[0]
    assert '<span class="visually-hidden">User menu</span>' in toggle
    assert toggle.index("d-none d-xl-block") < toggle.index("User menu")
    assert "Open user menu" not in html


def test_user_menu_items_get_touch_height():
    css = open(finders.find("css/app.css"), encoding="utf-8").read()
    assert ".navbar .dropdown-menu .dropdown-item { min-height: 2.75rem; display: flex; align-items: center; }" in css


def test_the_milestones_show_hide_cue_stays_out_of_the_summary_name():
    css = open(finders.find("css/app.css"), encoding="utf-8").read()
    assert 'content: " · Show" / ""' in css and 'content: " · Hide" / ""' in css


def test_ab_toggle_holds_typed_marks_instead_of_erasing_them():
    js = open(finders.find("js/evaluation-sheet.js"), encoding="utf-8").read()
    assert "field.dataset.held = field.value" in js and "field.value = field.dataset.held" in js


def test_the_evidence_panel_has_a_shortcut_to_its_files(client, review_world):
    html = _page(client, review_world)
    assert 'href="#eval-files" class="small" data-open-files>Files</a>' in html and 'id="eval-files"' in html


def test_register_title_wraps_beside_its_chevron():
    """At large text the title shrinks to whole words next to the chevron; only this card, not every disclosure."""
    css = open(finders.find("css/app.css"), encoding="utf-8").read()
    rule = next(line for line in css.splitlines() if line.startswith(".eval-register > summary .card-title {"))
    assert "flex: 1 1 0; min-width: min-content;" in rule


def test_the_head_gets_no_challenge_link_on_a_reviewer_form(client, published, head):  # noqa: F811
    p = published
    services.get_or_start(p["shah"], p["r1"], p["b1"], "REVIEWER")
    html = _form(client, head, p)
    assert 'id="eval-progress"' in html and "Challenge Milestone / TRL" not in html
