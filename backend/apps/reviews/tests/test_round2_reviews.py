"""Review set-up and Reviews list: one filled button while a section form is open; phone rows."""

from django.urls import reverse


def _get(client, user, url):
    client.force_login(user)
    return client.get(url).content.decode()


def _scoring(html):
    return html.split('id="scoring"', 1)[1].split("</form>", 1)[0]


def test_scoring_save_steps_back_while_a_section_form_is_open(client, review_world):
    w = review_world
    review = w["semester"].reviews.get(number=2)
    url = reverse("reviews:detail", args=[review.pk])
    assert '<button class="btn btn-primary">Save</button>' in _scoring(_get(client, w["head"], url + "?tab=setup"))
    section = review.rubrics.first().sections.order_by("order").first()
    editing = _get(client, w["head"], url + f"?section={section.pk}")
    assert '<button class="btn">Save</button>' in _scoring(editing)


def test_reviews_list_puts_status_and_deadline_under_the_name_on_phones(client, review_world):
    w = review_world
    html = _get(client, w["head"], reverse("reviews:list") + f"?semester={w['semester'].pk}")
    assert '<th class="text-end d-none d-lg-table-cell">Mentor</th>' in html
    assert '<th class="text-end d-none d-lg-table-cell">Reviewer</th>' in html
    first = html.split("<tbody>", 1)[1].split("</td>", 1)[0]
    assert 'class="d-md-none mt-1"' in first and "Due " in first
    assert 'data-auto="false" data-compact="true"' in html
