"""Dashboard visuals: each aggregate's numbers and each visual's text equivalent."""

import datetime
from types import SimpleNamespace

from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone

from apps.core import roles
from apps.dashboard import services, viz
from apps.dashboard.tests.test_dashboards import page, run  # noqa: F401  (fixture)
from apps.dashboard.tests.test_mentor_dashboard import _overdue
from apps.projects.models import MilestoneProgress, Project

# ------------------------------------------------------------------ Head


def test_batch_positions_count_each_step_and_its_overdue_share(run, semester):  # noqa: F811
    _overdue(run["b1"])  # every milestone of Batch 1 is past its date: current M1 overdue
    Project.objects.filter(pk=run["b2"].project.pk).update(status=Project.Status.COMPLETED)
    positions = viz.batch_positions(semester)
    m1 = positions["steps"][0]
    assert (m1["label"], m1["count"], m1["overdue"], m1["on_track"]) == ("M1", 1, 1, 0)
    assert positions["steps"][-1]["label"] == "Completed" and positions["steps"][-1]["count"] == 1
    assert (positions["total"], positions["overdue"]) == (2, 1)
    assert [s["label"] for s in positions["shown"]] == ["M1", "Completed"]
    assert positions["aria"] == "2 Batches: M1 1, 1 overdue; Completed 1."


def test_batch_positions_follow_approvals_without_per_batch_queries(run, semester, django_assert_max_num_queries):  # noqa: F811
    from apps.projects import services as projects

    for b in (run["b1"], run["b2"]):
        projects.ensure_progress(b.project)
    MilestoneProgress.objects.filter(project=run["b1"].project, definition__sequence_no=1).update(status="APPROVED")
    with django_assert_max_num_queries(2):
        positions = viz.batch_positions(semester)
    counts = {s["label"]: s["count"] for s in positions["shown"]}
    assert counts == {"M1": 1, "M2": 1}


def test_head_page_is_one_sections_register_with_a_review_column(client, run):  # noqa: F811
    response = page(client, run["head"], roles.HEAD)
    html = response.content.decode()
    assert response.context["selected"] == run["o"] and "Send alert" in html
    assert f"target=SECTION:{run['o'].pk}" in html  # the alert link names this Section as its audience
    assert response.context["register_review"] is not None and (
        "Reviewer</th>" in html or "· Reviewer " in html or "no Reviewer" in html
    )
    cells = [r["review_cell"] for r in response.context["matrix"]]
    assert len(cells) == 2 and all({"date", "reviewer", "needs_reviewer", "evaluated"} <= set(c) for c in cells)
    assert 'id="positions"' not in html and 'id="scheduling"' not in html  # the old cards are gone from the Head page
    assert not any("cannot be scheduled" in a["text"] for a in response.context["attention"])


def test_review_scheduling_rows_link_to_what_unblocks_them(semester):
    reviews = list(semester.reviews.order_by("number")[:1])
    review = reviews[0]
    sections = {review.pk: ({1: ["no sessions", "no Reviewers"], 2: ["no sessions"], 5: ["no active Mentor"]}, [3], 4)}
    (row,) = viz.review_scheduling(reviews, sections)
    counts = [(s["tone"], s["value"]) for s in row["segments"]]
    if row["setting_up"]:
        assert counts == [("scheduled", 4), ("ready", 1), ("waiting", 3)]
    else:  # sessions / Reviewers missing is "needs" (yellow); any other reason blocks (red)
        assert counts == [("scheduled", 4), ("ready", 1), ("needs", 2), ("blocked", 1)]
    # The row's action names its next step: finish the set-up, or open the Sections that need work.
    expected = "?tab=setup" if row["setting_up"] else "?tab=sections&status=needs"
    assert row["setup_link"].endswith(f"/reviews/{review.pk}/{expected}")
    # Only blockers are spelled out; missing sessions / Reviewers are the "needs" count already.
    assert row["reasons"] == "no active Mentor in 1 Section"
    summary = viz.scheduling_summary([row])
    assert summary["reasons"] == "" and row["show_reason"]  # one review: its reason stays on its row
    html = render_to_string("dashboard/_review_scheduling.html", {"scheduling": [row], "scheduling_summary": summary})
    assert f'aria-label="{row["aria"]}"' in html and f">{row['setup_text']}</a>" in html
    assert html.count("viz-legend") == 1


def test_a_reason_shared_by_every_review_is_said_once(semester):
    reviews = list(semester.reviews.order_by("number")[:2])
    sections = {r.pk: ({1: ["no sessions"], 2: ["Batches not finalised"]}, [], 0) for r in reviews}
    rows = viz.review_scheduling(reviews, sections)
    summary = viz.scheduling_summary(rows)
    assert len(rows) == 2 and summary["reasons"] == "Batches not finalised in 1 Section"
    assert not any(r["show_reason"] for r in rows)


# ------------------------------------------------------------------ Mentor


def test_section_bars_put_the_worst_section_first():
    late = SimpleNamespace(display="Overdue")
    card = lambda current: {"summary": {"current": current}}  # noqa: E731
    rows = viz.section_bars([("A", [card(None), card(late)]), ("B", [card(late), card(late), card(None)])])
    assert [(r["offering"], r["overdue"], r["on_track"]) for r in rows] == [("B", 2, 1), ("A", 1, 1)]
    assert rows[0]["aria"] == "B: 2 of 3 Batches overdue, 1 on track."


def test_mentor_sections_show_bars_and_milestone_icons(client, run):  # noqa: F811
    _overdue(run["b1"])
    response = page(client, run["kumar"], roles.MENTOR)
    html = response.content.decode()
    (sec,) = response.context["sections"]
    assert f'aria-label="{sec["aria"]}"' not in html and sec["overdue"] == 1  # no split, no bar: the count says it once
    (card,) = sec["cards"]
    assert card["milestones_aria"].startswith("Milestones: 0 of ") and "M1 overdue" in card["milestones_aria"]
    assert 'class="ms-grid" role="img"' in html and "0 of 8 ·" not in html


def test_evaluations_meter_counts_submitted():
    m = viz.meter(3, 5, "Evaluations submitted")
    assert (m["text"], m["aria"], m["width"], m["full"]) == (
        "3 of 5 (60%)",
        "Evaluations submitted: 3 of 5 (60%)",
        "60.00",
        False,
    )
    assert viz.meter(5, 5, "x")["full"] and viz.meter(0, 0, "x")["percent"] == 0


# ------------------------------------------------------------------ Student


def test_student_sees_a_milestone_track_documents_and_member_initials(client, run):  # noqa: F811
    _overdue(run["b1"])
    priya = run["b1"].members.get(enrollment__student__roll_number="22CS001").enrollment.student.user
    response = page(client, priya, roles.STUDENT)
    html = response.content.decode()
    track = response.context["track"]
    assert [s["state"] for s in track["steps"]][:2] == ["overdue", "upcoming"]
    assert track["aria"].startswith("Milestones: 0 of ") and "is overdue, due " in track["aria"]
    assert f'aria-label="{track["aria"]}"' in html and "Milestones 0 of" not in html
    members = response.context["members"]
    assert [m["leader"] for m in members] == [True, False]
    leader = members[0]
    assert f'<span class="visually-hidden">{leader["name"]}, {leader["roll"]}, Leader</span>' in html
    assert "Names and roll numbers" in html  # roll numbers stay one click away
    (review,) = response.context["reviews"]
    docs = review["documents"]
    assert docs["aria"].startswith(f"Documents: {docs['uploaded']} of {docs['total']} uploaded")


def test_documents_summary_names_what_is_missing():
    doc = lambda name, required=True: SimpleNamespace(name=name, required=required)  # noqa: E731
    rows = [(doc("Slides"), None, object()), (doc("Report"), None, None), (doc("Extra", False), None, None)]
    d = viz.documents(rows)
    assert (d["uploaded"], d["missing"], d["total"]) == (1, 1, 2)
    assert d["aria"] == "Documents: 1 of 2 uploaded; missing: Report."


def test_initials():
    assert viz.initials("Aditi R") == "AR" and viz.initials("Bhavana Sai Kumar") == "BK" and viz.initials("") == "?"


# ------------------------------------------------------------------ Admin


def test_backup_age_tones():
    now = timezone.now()
    ago = lambda **kw: viz.backup_age(now - datetime.timedelta(**kw), now)  # noqa: E731
    assert ago(hours=5)["tone"] == "recent" and ago(hours=5)["age"] == "5 hours ago"
    assert ago(days=3)["tone"] == "neutral" and ago(days=3)["age"] == "3 days ago"
    assert ago(days=9)["tone"] == "stale" and ago(days=9)["state"] == "Out of date"
    assert viz.backup_age(None)["tone"] == "stale"


def test_consecutive_actions_by_one_person_share_a_row():
    at = timezone.now()
    e = lambda user, code: SimpleNamespace(user_id=user, user=user, action_code=code, created_at=at)  # noqa: E731
    entries = [
        e(1, "batch.finalise"),
        e(1, "batch.finalise"),
        e(1, "batch.finalise"),
        e(2, "batch.finalise"),
        e(1, "review.add"),
        e(1, "review.add"),
        e(3, "login"),
    ]
    rows = viz.group_activity(entries, limit=8)
    assert [(r["user"], r["text"]) for r in rows] == [
        (1, "Finalised Batches in 3 Sections"),
        (2, "Finalised Batches in 1 Section"),
        (1, "Review: add · 2 times"),
        (3, "Login"),
    ]
    assert len(viz.group_activity(entries, limit=2)) == 2


def test_admin_page_shows_the_sign_in_meter_and_backup_age(client, make_user):
    admin = make_user("EMP0001", roles=[roles.ADMIN])
    response = page(client, admin, roles.ADMIN)
    html = response.content.decode()
    tile = next(s for s in response.context["stats"] if s["label"] == "Users Who Have Signed In")
    assert tile["meter"]["aria"].startswith("Active users who have signed in: ")
    assert f'aria-label="{tile["meter"]["aria"]}"' in html
    assert "viz-age viz-age-" in html


def test_attention_count_takes_the_tone_of_its_most_serious_item():
    from apps.dashboard.templatetags.dashviz import attention_tone

    assert attention_tone([{"level": "info"}, {"level": "danger"}]) == "red"
    assert attention_tone([{"level": "info"}, {"level": "warning"}]) == "yellow"
    assert attention_tone([{"level": "info"}]) == "blue" and attention_tone([]) == "secondary"
    html = render_to_string("dashboard/_attention.html", {"attention": [{"text": "x", "link": "/", "level": "info"}]})
    assert '<span class="badge bg-blue-lt ms-2">1</span>' in html
    # "results ready to release" is ready to act: teal, not the green of done
    assert attention_tone([{"level": "success"}]) == "teal"
    ready = render_to_string("dashboard/_attention_item.html", {"a": {"text": "x", "link": "/", "level": "success"}})
    assert "text-teal" in ready and "text-success" not in ready and "Ready: " in ready


def test_a_partly_scheduled_review_shows_its_counts_not_the_scheduled_badge(semester):
    from apps.reviews.models import Review

    review = semester.reviews.order_by("number").first()
    review.status = Review.Status.PUBLISHED
    (row,) = viz.review_scheduling([review], {review.pk: ({1: ["no sessions"]}, [], 3)})
    assert row["partly_scheduled"]
    html = render_to_string("dashboard/_review_scheduling.html", {"scheduling": [row], "scheduling_summary": {}})
    # The scheduled count is said once, in the counts under the bar, not again in the row head.
    assert "<strong>3</strong> scheduled" in html and "Sections scheduled" not in html and ">Scheduled<" not in html
    (done,) = viz.review_scheduling([review], {review.pk: ({}, [], 4)})
    assert not done["partly_scheduled"]


def test_draft_evaluations_show_a_continue_action():
    row = {
        "review": SimpleNamespace(name="Review 1", pk=1, evaluation_deadline=None),
        "batch": SimpleNamespace(number=1, pk=1, offering="IV Year"),
        "kind": "MENTOR",
        "missing": [],
        "evaluation": SimpleNamespace(status="DRAFT", get_status_display=lambda: "Draft"),
        "done": False,
    }
    html = render_to_string(
        "dashboard/_evaluations.html", {"evaluations": [row], "evaluation_groups": services.evaluation_groups([row])}
    )
    assert ">Continue</a>" in html and ">In progress</span>" not in html and ">Draft</span>" not in html


def test_head_page_survives_a_bad_or_unknown_section_and_a_section_without_a_session(client, run):  # noqa: F811
    run["r1"].sessions.filter(offering=run["o"]).update(status="CANCELLED")
    page(client, run["head"], roles.HEAD)  # logs the Head in
    url = reverse("dashboard:home")
    for value in ("zzz", "0", "999999", ""):
        response = client.get(url, {"section": value})
        assert response.status_code == 200 and response.context["selected"] is not None
    response = client.get(url, {"section": run["o"].pk})
    assert response.status_code == 200 and response.context["selected"] == run["o"]
    assert response.context["register_session"] is None
    html = response.content.decode()
    assert f"Schedule {response.context['register_review'].name}" in html


def test_all_clear_line_says_else_when_evaluations_are_on_the_page():
    assert "Nothing needs attention." in render_to_string("dashboard/_attention.html", {"attention": []})
    html = render_to_string("dashboard/_attention.html", {"attention": [], "to_evaluate": 2})
    assert "Nothing else needs attention." in html
