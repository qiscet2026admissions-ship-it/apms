from django.urls import reverse

from apps.notifications import services
from apps.notifications.models import Notification


def test_notify_once_per_recipient_and_count_unread(make_user):
    a, b = make_user(), make_user()
    services.notify([a, b, a], "review.published", "Review 2 published", link="/reviews/")
    assert Notification.objects.count() == 2
    assert services.unread_count(a) == 1


def test_opening_marks_read_and_follows_link(client, make_user):
    user = make_user()
    (n,) = services.notify([user], "review.published", "Review 2 published", link="/reviews/")
    client.force_login(user)
    response = client.get(reverse("notifications:open", args=[n.pk]))
    assert response.status_code == 302 and response.url == "/reviews/"
    n.refresh_from_db()
    assert n.is_read and services.unread_count(user) == 0


def test_users_cannot_open_others_notifications(client, make_user):
    owner, other = make_user(), make_user()
    (n,) = services.notify([owner], "x", "Private")
    client.force_login(other)
    assert client.get(reverse("notifications:open", args=[n.pk])).status_code == 404


def test_clear_all_hides_from_own_view_only(client, make_user):
    a, b = make_user(), make_user()
    services.notify([a, b], "x", "Hello")
    client.force_login(a)
    client.post(reverse("notifications:clear_all"))
    assert Notification.objects.filter(user=a).visible().count() == 0
    assert Notification.objects.filter(user=b).visible().count() == 1


def test_header_shows_unread_count(client, make_user):
    user = make_user()
    services.notify([user], "x", "One")
    services.notify([user], "x", "Two")
    client.force_login(user)
    html = client.get(reverse("notifications:list")).content.decode()
    assert 'badge-notification badge-pill" aria-hidden="true">2<' in html


def test_list_folds_one_event_into_one_row_and_pages(client, make_user):
    user = make_user()
    for n in range(3):
        services.notify([user], "batches.final", f"Batches for Section {n} are final")
    services.notify([user], "review.published", "Review 2 published")
    client.force_login(user)
    response = client.get(reverse("notifications:list"))
    runs = response.context["runs"]
    assert [len(r["items"]) for r in runs] == [1, 3]
    html = response.content.decode()
    assert "and 2 more like it" in html and "status-dot-animated" not in html
    assert html.count('<span class="visually-hidden">Unread: </span>') == 5  # two row heads, three inside the fold
    assert response.context["page"].paginator.num_pages == 1
