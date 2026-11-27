"""Editing the whole rubric on one form: every section and criterion, one Save."""

from decimal import Decimal

import pytest
from django.urls import reverse

from apps.core.permissions import ActionNotAllowed
from apps.reviews import services


@pytest.fixture
def r2(review_world):
    """Review 2, still in set-up, one common rubric with the preset's sections."""
    return review_world["semester"].reviews.get(number=2)


def _post_data(rubric, blocks):
    """blocks: (section or None, code, name, kind, weight, [(criterion, max)], removed)."""
    data = {"action": "rubric", "rubric": rubric.pk, "sections-TOTAL": len(blocks)}
    for i, (section, code, name, kind, weight, criteria, removed) in enumerate(blocks):
        p = f"s{i}"
        if section is not None:
            data[f"{p}-id"] = section.pk
        data.update({f"{p}-code": code, f"{p}-name": name, f"{p}-kind": kind, f"{p}-weight_pct": weight})
        data.update({f"{p}-cr-TOTAL_FORMS": len(criteria), f"{p}-cr-INITIAL_FORMS": 0})
        for j, (c, m) in enumerate(criteria):
            data[f"{p}-cr-{j}-name"], data[f"{p}-cr-{j}-max_marks"] = c, m
        if removed:
            data[f"{p}-DELETE"] = "on"
    return data


def test_save_rubric_rebalances_reorders_adds_and_removes_in_one_save(review_world, r2):
    rubric = r2.rubrics.get()
    first, second = rubric.sections.order_by("order")[:2]
    others = list(rubric.sections.exclude(pk__in=[first.pk, second.pk]))
    services.save_rubric(
        review_world["head"],
        rubric,
        [
            {"section": second, "code": "M1", "name": "Group", "kind": "GROUP", "weight_pct": Decimal(50),
             "criteria": [("Demo", 10)]},
            {"section": None, "code": "M2", "name": "Viva", "kind": "INDIVIDUAL", "weight_pct": Decimal(50),
             "criteria": [("Answers", 5), ("Clarity", 5)]},
        ],
    )  # fmt: skip
    sections = list(rubric.sections.order_by("order"))
    assert [(s.code, s.weight_pct, s.order) for s in sections] == [("M1", 50, 1), ("M2", 50, 2)]
    assert sections[0].pk == second.pk and not rubric.sections.filter(pk__in=[first.pk, *[o.pk for o in others]])
    assert list(sections[1].criteria.values_list("name", "max_marks")) == [("Answers", 5), ("Clarity", 5)]
    assert services.rubric_problems(rubric) == []


def test_save_rubric_keeps_save_section_checks_and_saves_nothing_on_refusal(review_world, r2):
    rubric = r2.rubrics.get()
    before = list(rubric.sections.order_by("order").values_list("pk", "code", "weight_pct"))
    first = rubric.sections.order_by("order").first()
    with pytest.raises(ActionNotAllowed, match="between 0 and 100"):
        services.save_rubric(
            review_world["head"],
            rubric,
            [
                {"section": first, "code": "A", "name": "A", "kind": "GROUP", "weight_pct": Decimal(40),
                 "criteria": [("x", 1)]},
                {"section": None, "code": "B", "name": "B", "kind": "GROUP", "weight_pct": Decimal(140),
                 "criteria": [("y", 1)]},
            ],
        )  # fmt: skip
    assert list(rubric.sections.order_by("order").values_list("pk", "code", "weight_pct")) == before


def test_save_rubric_is_refused_once_scheduled(review_world):
    rubric = review_world["r1"].rubrics.get()
    with pytest.raises(ActionNotAllowed, match="fixed"):
        services.save_rubric(review_world["head"], rubric, [])


def test_whole_rubric_form_opens_and_saves(client, review_world, r2):
    w = review_world
    rubric = r2.rubrics.get()
    first, second = rubric.sections.order_by("order")[:2]
    url = reverse("reviews:detail", args=[r2.pk])
    client.force_login(w["head"])
    html = client.get(url + f"?rubric={rubric.pk}").content.decode()
    assert "data-rubric-form" in html and 'name="s0-code"' in html and "Save rubric" in html
    assert 'name="s__sec__-code"' in html  # "Add part" copies this block
    assert html.index("data-rubric-form") > html.index('card-title">Scoring')  # same place as when closed
    data = _post_data(
        rubric,
        [
            (first, first.code, first.name, first.kind, "30", [("Plan", 10)], False),
            (second, second.code, second.name, second.kind, "70", [("Build", 20)], False),
            (None, "M3", "Spare", "GROUP", "0", [], True),  # added on the page, then removed
        ],
    )
    response = client.post(url, data)
    assert response.status_code == 302 and response.url.endswith(f"#rubric-{rubric.pk}")
    assert list(rubric.sections.order_by("order").values_list("code", "weight_pct")) == [
        (first.code, 30),
        (second.code, 70),
    ]


def test_whole_rubric_form_comes_back_with_what_was_typed(client, review_world, r2):
    w = review_world
    rubric = r2.rubrics.get()
    first = rubric.sections.order_by("order").first()
    before = rubric.sections.count()
    client.force_login(w["head"])
    data = _post_data(rubric, [(first, first.code, "", first.kind, "55", [("Kept text", 7)], False)])
    response = client.post(reverse("reviews:detail", args=[r2.pk]), data)
    html = response.content.decode()
    assert response.status_code == 200 and "Check the marked fields" in html
    assert 'value="55"' in html and 'value="Kept text"' in html and "is-invalid" in html
    assert rubric.sections.count() == before  # nothing saved


def test_edit_all_sections_link_only_while_configurable(client, review_world, r2):
    w = review_world
    client.force_login(w["head"])
    assert "Edit all parts" in client.get(reverse("reviews:detail", args=[r2.pk])).content.decode()
    assert "Edit all parts" not in client.get(reverse("reviews:detail", args=[w["r1"].pk])).content.decode()
