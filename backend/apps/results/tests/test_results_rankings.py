import datetime
from decimal import Decimal

import pytest
from django.urls import reverse

from apps.batches import services as batches
from apps.core import roles
from apps.core.permissions import ActionNotAllowed
from apps.disputes import services as disputes
from apps.evaluations import services as evals
from apps.notifications.models import Notification
from apps.projects import services as projects
from apps.rankings import services as rankings
from apps.results import services as results
from apps.reviews import scheduling
from apps.reviews import services as review_services
from apps.years import services as years
from conftest import mark_published

D = Decimal


def enr(o, *rolls):
    return [o.enrollments.get(student__roll_number=r).pk for r in rolls]


def marks(ev, individual, group, overrides=None):
    """individual: {roll: [4 marks]} for M1; group: [4 marks] for M2."""
    out = {}
    m1 = list(ev.rubric.sections.get(code="M1").criteria.all())
    m2 = list(ev.rubric.sections.get(code="M2").criteria.all())
    for c, v in zip(m2, group, strict=True):
        out[(c.pk, None)] = v
    for member in evals.members(ev.batch):
        for c, v in zip(m1, individual[member.enrollment.student.roll_number], strict=True):
            out[(c.pk, member.pk)] = v
    return out


FULL = [5, 10, 10, 5]


@pytest.fixture
def world(section, head, make_faculty, semester):
    """Review 1 published; Batch 1 (Kumar: 001-002) and Batch 2 (Menon: 003-004); Reviewer Shah for both."""
    o = section["offering"]
    b1 = batches.create_batch(section["kumar"], o, 1, enr(o, "22CS001", "22CS002"), enr(o, "22CS001")[0])
    b2 = batches.create_batch(
        section["menon"], o, 2, enr(o, "22CS003", "22CS004", "22CS005", "22CS006"), enr(o, "22CS003")[0]
    )
    shah = make_faculty("EMP1102", roles=[roles.REVIEWER])
    r1 = semester.reviews.get(number=1)
    review_services.update_settings(
        head,
        r1,
        mentor_score_max=4,
        reviewer_score_max=6,
        rubric_mode="COMMON",
        deadline=datetime.date(2099, 1, 1),
        expected_trl=None,
    )
    for b in (b1, b2):
        scheduling.assign_reviewer(head, r1, b, shah)
    mark_published(r1)
    r1.refresh_from_db()
    return {
        "o": o,
        "b1": b1,
        "b2": b2,
        "r1": r1,
        "shah": shah.user,
        "kumar": section["kumar"],
        "menon": section["menon"],
        "head": head,
        "semester": semester,
    }


def evaluate(w, batch, mentor_user, ind, grp, absent=()):
    for kind, user in (("MENTOR", mentor_user), ("REVIEWER", w["shah"])):
        ev = evals.get_or_start(user, w["r1"], batch, kind)
        absent_ids = [m.pk for m in evals.members(batch) if m.enrollment.student.roll_number in absent]
        evals.submit(user, ev, marks(ev, ind, grp), absent_ids)


def evaluate_all(w):
    # Batch 1: full marks (score 10 each). Batch 2: 003 strong individual, 004 weak, 005/006 middle.
    evaluate(w, w["b1"], w["kumar"], {"22CS001": FULL, "22CS002": FULL}, FULL)
    evaluate(
        w,
        w["b2"],
        w["menon"],
        {"22CS003": [5, 10, 10, 5], "22CS004": [0, 0, 0, 0], "22CS005": [4, 7, 8, 3], "22CS006": [4, 7, 8, 3]},
        [5, 10, 5, 0],
    )


# ------------------------------------------------------------------ release


def test_release_rules(world):
    w = world
    row = results.readiness(w["r1"])[0]
    assert "2 Mentor evaluations pending." in row["problems"] and "2 Reviewer evaluations pending." in row["problems"]
    evaluate_all(w)
    projects.set_trl(w["kumar"], w["b1"].project, 3)
    disputes.raise_challenge(w["shah"], w["r1"], w["b1"].project, None, 2)
    assert results.readiness(w["r1"])[0]["problems"] == ["1 unresolved Milestone/TRL issue."]
    with pytest.raises(ActionNotAllowed, match="unresolved"):
        results.release(w["head"], w["r1"], w["o"])
    disputes.accept(w["kumar"], w["b1"].project.challenges.get())
    with pytest.raises(ActionNotAllowed):
        results.release(w["kumar"], w["r1"], w["o"])  # Mentors cannot release
    results.release(w["head"], w["r1"], w["o"])
    w["r1"].refresh_from_db()
    assert w["r1"].status == "COMPLETED"  # every Section released
    student = w["b1"].members.first().enrollment.student.user
    assert Notification.objects.filter(user=student, notification_type="result.released").exists()
    with pytest.raises(ActionNotAllowed, match="already released"):
        results.release(w["head"], w["r1"], w["o"])


def test_students_see_only_their_own_marks_after_release(client, world):
    w = world
    evaluate_all(w)
    priya = w["b1"].members.get(enrollment__student__roll_number="22CS001").enrollment.student.user
    url = reverse("projects:detail", args=[w["b1"].project.pk]) + "?tab=results"
    client.force_login(priya)
    assert "Released marks" not in client.get(url).content.decode()
    results.release(w["head"], w["r1"], w["o"])
    page = client.get(url).content.decode()
    assert "Review 1: 10 / 10" in page and page.count("<tfoot>") == 1  # only her own marks table
    review = page.split('<h3 class="m-0">Review 1</h3>', 1)[1].split("</section>", 1)[0]
    assert "Released marks" in review and "<tfoot>" in review  # under its own review
    assert "<details" not in review  # the student's marks are already shown in the table
    printed = client.get(reverse("results:print", args=[w["r1"].pk, w["b1"].project.pk])).content.decode()
    assert "Print / Save as PDF" in printed
    client.force_login(w["shah"])
    page = client.get(url).content.decode()
    assert "Mentor marks are not shown to Reviewers." in page and '<th class="text-end">Mentor</th>' not in page


# ----------------------------------------------------------------- rankings


def released(w):
    evaluate_all(w)
    results.release(w["head"], w["r1"], w["o"])


def by_roll(rows):
    return {r.student.roll_number: r for r in rows}


def test_nothing_ranked_before_release(world):
    evaluate_all(world)
    r = rankings.compute(world["semester"])
    assert r.included_students == 0 and r.total_students == 6


def test_review_wise_scores_ties_and_dense_ranks(world):
    released(world)
    r = by_roll(rankings.compute(world["semester"], "1").students)
    assert r["22CS001"].score == D("10") and r["22CS002"].score == D("10") and r["22CS001"].rank == 1
    # 22CS003: individual 30, group 20 → total 0.4×30 + 0.6×20 = 24 → 24/30 × 10 = 8.00
    assert r["22CS003"].score == D("8.00") and r["22CS003"].rank == 2
    # 22CS005 and 22CS006 identical → same rank; 22CS004 last
    assert r["22CS005"].rank == r["22CS006"].rank == 3 and r["22CS004"].rank == 4


def test_final_formula_with_default_settings(world):
    w = world
    released(w)
    projects.approve_milestone(w["kumar"], projects.milestone_rows(w["b1"].project)[0])  # 1 of 3 milestones
    projects.set_trl(w["kumar"], w["b1"].project, 5)  # (5-1)/8 = 50%
    r = by_roll(rankings.compute(w["semester"]).students)["22CS001"]
    # Review: 10/10 = 100%; final = 100×0.6 + 50×0.2 + 33.33×0.2 = 76.67 → 77 (whole number)
    assert (r.review_pct, r.trl_pct.quantize(D("0.01")), r.score) == (D("100"), D("50.00"), D("77"))


def test_unresolved_challenge_zeroes_trl_and_milestones(world):
    w = world
    released(w)  # Review 1 is now completed; challenge in Review 2
    projects.set_trl(w["kumar"], w["b1"].project, 9)
    r2 = w["semester"].reviews.get(number=2)
    scheduling.assign_reviewer(w["head"], r2, w["b1"], w["shah"].faculty)
    mark_published(r2)
    r2.refresh_from_db()
    disputes.raise_challenge(w["shah"], r2, w["b1"].project, None, 2)
    r = by_roll(rankings.compute(w["semester"]).students)["22CS001"]
    assert r.challenged and r.trl_pct == 0 and r.milestone_pct == 0 and r.score == D("60")


def test_settings_change_the_calculation(world):
    w = world
    released(w)
    sem = w["semester"]
    projects.set_trl(w["kumar"], w["b1"].project, 1)
    years.set_ranking_weights(w["head"], sem, 60, 20, 20, trl_scale="FROM_ONE", final_decimals=2)
    r = by_roll(rankings.compute(sem).students)["22CS001"]
    assert r.trl_pct.quantize(D("0.01")) == D("11.11") and r.score == D("62.22")  # 60 + 11.11 × 0.2
    m1, m2, m3 = sem.milestones.all()
    years.save_milestones(
        w["head"],
        sem,
        [
            {"id": m.pk, "name": m.name, "deadline": m.default_deadline.date(), "description": "", "ranking_weight": wt}
            for m, wt in ((m1, D(3)), (m2, D(1)), (m3, D(1)))
        ],
    )
    years.set_ranking_weights(
        w["head"], sem, 60, 20, 20, milestone_method="WEIGHTED", trl_scale="FROM_ZERO", final_decimals=0
    )
    projects.approve_milestone(w["kumar"], projects.milestone_rows(w["b1"].project)[0])
    r = by_roll(rankings.compute(sem).students)["22CS001"]
    assert r.milestone_pct == D("60") and r.score == D("72")  # 100×0.6 + 0 + 60×0.2


def test_weighted_reviews_need_weights_totalling_100(world):
    w = world
    years.set_ranking_weights(w["head"], w["semester"], 60, 20, 20, review_combination_method="WEIGHTED")
    assert "Review weights total 0%; they must total 100%." in years.ranking_problems(w["semester"])


def test_no_tie_break_gives_equal_ranks(world):
    released(world)
    years.set_ranking_weights(world["head"], world["semester"], 100, 0, 0, student_tiebreak="NONE")
    r = by_roll(rankings.compute(world["semester"], "1").students)
    assert r["22CS001"].rank == r["22CS002"].rank == 1


def test_batches_rank_by_average_and_filters_keep_rank(client, world, make_user):
    released(world)
    b = rankings.compute(world["semester"], "1").batches
    assert [(x.batch.number, x.rank) for x in b] == [(1, 1), (2, 2)]
    client.force_login(world["b1"].members.first().enrollment.student.user)
    page = client.get(reverse("rankings:index") + "?stage=1&q=22CS004").content.decode()
    assert "data-roll>22CS004" in page and "data-roll>22CS001" not in page
    assert '<td class="fw-bold text-nowrap" data-rank>4</td>' in page  # overall rank kept while filtered
    assert "Formula" not in page  # students do not see the formula
    assert client.get(reverse("rankings:index") + "?export=xlsx").status_code == 403
    client.force_login(world["head"])
    page = client.get(reverse("rankings:index")).content.decode()
    assert "<strong>Formula</strong>" in page
    xlsx = client.get(reverse("rankings:index") + "?export=xlsx")
    assert xlsx.status_code == 200 and xlsx["Content-Type"].startswith("application/vnd.openxml")


def test_each_criterion_appears_once_with_both_marks(world):
    released(world)
    data = results.batch_results(world["r1"], world["b1"])
    row = data["rows"][0]
    assert len(row["criteria"]) == 8  # 4 Individual + 4 Group, not 16
    assert all(len(line["cells"]) == 2 for line in row["criteria"])


def test_ranking_links_only_to_projects_the_viewer_may_open(client, world):
    released(world)
    own = reverse("projects:detail", args=[world["b1"].project.pk])
    other = reverse("projects:detail", args=[world["b2"].project.pk])
    client.force_login(world["head"])
    page = client.get(reverse("rankings:index") + "?stage=1").content.decode()
    assert f'href="{own}"' in page and f'href="{other}"' in page
    client.force_login(world["b1"].members.first().enrollment.student.user)
    page = client.get(reverse("rankings:index") + "?stage=1").content.decode()
    assert f'href="{own}"' in page and f'href="{other}"' not in page
    assert client.get(other).status_code == 403
