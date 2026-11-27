"""Worklist rows: the deadline the evaluator works to, named rows and actions; marks rows dimmed for AB."""

import datetime

from django.contrib.staticfiles import finders
from django.template.loader import get_template
from django.urls import reverse
from django.utils import timezone

from apps.evaluations import services
from apps.evaluations.models import Evaluation


def _worklist(client, user):
    client.force_login(user)
    return client.get(reverse("evaluations:list")).content.decode()


def test_a_reopened_evaluation_shows_its_correction_date(client, review_world):
    w = review_world
    ev = services.get_or_start(w["shah"].user, w["r1"], w["b1"], "REVIEWER")
    until = timezone.now() + datetime.timedelta(days=3)
    Evaluation.objects.filter(pk=ev.pk).update(status="REOPENED", reopened_until=until)
    html = _worklist(client, w["shah"].user)
    row = html.split('<th scope="row" class="fw-normal worklist-batch">Batch 1</th>', 1)[1].split("</tr>", 1)[0]
    assert f"Correct by {timezone.localtime(until):%d %b %Y}" in row
    assert services.deadline_for(w["r1"], Evaluation.objects.get(pk=ev.pk)) == until


def test_the_review_deadline_is_said_once_in_the_group_header(client, review_world):
    w = review_world
    html = _worklist(client, w["shah"].user)
    header = html.split('<tr class="worklist-group">', 1)[1].split("</tr>", 1)[0]
    assert f"Due {w['r1'].evaluation_deadline:%d %b %Y}" in header
    row = html.split('<th scope="row" class="fw-normal worklist-batch">Batch 2</th>', 1)[1].split("</tr>", 1)[0]
    assert f"{w['r1'].evaluation_deadline:%d %b %Y}" not in row and "Correct by" not in row


def test_the_as_column_shows_only_when_both_roles_are_listed(client, review_world):
    html = _worklist(client, review_world["shah"].user)
    assert ">As</th>" not in html  # Reviewer work only


def test_each_row_is_named_and_its_action_says_which_batch(client, review_world):
    html = _worklist(client, review_world["shah"].user)
    assert html.count('<th scope="row" class="fw-normal worklist-batch">Batch ') == 2
    assert 'Evaluate<span class="visually-hidden"> Review 1, Batch 1 as Reviewer</span></a>' in html


def test_hidden_labels_cannot_widen_the_page():
    css = open(finders.find("css/app.css")).read()
    assert ".worklist-table { position: relative; }" in css


def test_the_action_column_stays_in_view_when_the_card_is_narrow(client, review_world):
    html = _worklist(client, review_world["shah"].user)
    assert '<div class="card worklist-card">' in html
    assert '<th class="worklist-action"><span class="visually-hidden">Action</span></th>' in html
    assert html.count('<td class="text-end worklist-action">') == 2
    css = open(finders.find("css/app.css")).read()
    phone = css.split(".worklist-table { position: relative; }", 1)[1].split("}\n}", 1)[0]
    # Pinned by the card's width, not the viewport, so large text on tablets and desktops gets it too.
    assert ".worklist-card { container: worklist / inline-size; }" in phone
    assert "@container worklist (max-width: 44rem)" in phone and "position: sticky; right: 0;" in phone
    assert "@media (max-width: 767.98px)" not in phone
    # The pinned cell shrinks to the button, so it does not cover the row header's Batch number.
    assert "tr td.worklist-action { width: 1%; padding-inline: .5rem;" in phone


def test_an_absent_students_marks_row_is_dimmed(client, review_world):
    w = review_world
    ev = services.get_or_start(w["shah"].user, w["r1"], w["b1"], "REVIEWER")
    member = services.members(w["b1"])[1]
    services.save_draft(w["shah"].user, ev, {}, [str(member.pk)], "")
    client.force_login(w["shah"].user)
    html = client.get(reverse("evaluations:form", args=[w["r1"].pk, w["b1"].pk, "reviewer"])).content.decode()
    assert f'<tr data-row="{member.pk}" class="absent">' in html
    source = get_template("evaluations/form.html").template.source
    assert "row.classList.toggle('absent', ab);" in source


def test_a_failed_save_clears_an_earlier_rejection():
    source = get_template("evaluations/form.html").template.source
    catch = source.split(".catch(function (e) {", 1)[1].split("});", 1)[0]
    assert "document.getElementById('autosave-error').replaceChildren();" in catch


def test_skip_link_is_44px_under_touch():
    css = open(finders.find("css/app.css")).read()
    assert "@media (pointer: coarse) { .skip-link { padding-block: .75rem; } }" in css


def test_the_phone_rule_lets_the_batch_list_fill_the_row():
    css = open(finders.find("css/app.css")).read()
    assert ".eval-nav .form-select { flex: 0 1 auto" not in css
    assert ".eval-nav .form-select { flex: 1 1 auto; min-width: 0; max-width: none; }" in css


def test_an_empty_role_names_the_other_roles_waiting_work(client, review_world):
    kumar = review_world["kumar"]  # Mentor of Batch 1, also holds Reviewer with nothing assigned
    client.force_login(kumar)
    client.post(reverse("accounts:switch_role"), {"role": "REVIEWER"})
    html = client.get(reverse("evaluations:list")).content.decode()
    assert "Nothing to evaluate" not in html
    assert "No Reviewer evaluations. 1 Mentor evaluation is waiting." in html
    assert '<button name="role" value="MENTOR" class="btn btn-primary">Switch to Mentor</button>' in html
    response = client.post(reverse("accounts:switch_role"), {"role": "MENTOR", "next": reverse("evaluations:list")})
    assert response.url == reverse("evaluations:list")
    assert "Batch 1" in client.get(response.url).content.decode()


def test_no_work_at_all_keeps_the_publish_hint(client, make_faculty):
    html = _worklist(client, make_faculty("EMP1999").user)
    assert "Nothing to evaluate. Evaluations appear here once a review is scheduled for your Sections." in html


def test_an_empty_role_does_not_call_submitted_work_waiting(client, review_world):
    kumar = review_world["kumar"]
    ev = services.get_or_start(kumar, review_world["r1"], review_world["b1"], "MENTOR")
    Evaluation.objects.filter(pk=ev.pk).update(status="SUBMITTED")
    client.force_login(kumar)
    client.post(reverse("accounts:switch_role"), {"role": "REVIEWER"})
    html = client.get(reverse("evaluations:list")).content.decode()
    assert "waiting" not in html
    assert "No Reviewer evaluations. 1 Mentor evaluation, submitted." in html
    assert "all submitted" not in html
    assert "Switch to Mentor</button>" in html


def test_group_headings_name_the_section_without_extra_queries(review_world, django_assert_num_queries):
    w = review_world
    section = str(w["o"])
    for user in (w["shah"].user, w["kumar"]):  # Reviewer and Mentor paths
        rows = services.my_worklist(user)
        assert rows
        with django_assert_num_queries(0):
            assert {str(r["batch"].offering) for r in rows} == {section}


def test_autosave_announces_saving_once_per_save():
    source = get_template("evaluations/form.html").template.source
    assert "if (state && !pending) state.innerHTML = '<span class=\"text-secondary\">Saving…</span>';" in source
    assert source.index("if (state && !pending)") < source.index("pending = true;")
