import pytest
from django.urls import reverse

from apps.core.permissions import ActionNotAllowed
from apps.saved import following, services
from apps.saved.models import Follow, FollowDefaults

MAJOR = {"milestones", "trl", "achievements", "completion"}


def wanted(user, project):
    follow = Follow.objects.get(user=user, project=project)
    return following.wanted(follow, FollowDefaults.objects.filter(user=user).first())


def test_defaults_are_the_four_major_categories(people, project):
    services.set_follow(people.cse_staff, project, True)
    assert wanted(people.cse_staff, project) == MAJOR
    assert list(following.CATEGORIES) == [
        "milestones", "trl", "achievements", "completion", "hours", "submissions", "overdue", "results", "discussion",
    ]  # fmt: skip


def test_project_setting_beats_defaults_until_reset(people, project):
    user = people.cse_staff
    services.set_follow(user, project, True)
    services.save_defaults(user, ["trl"])
    assert wanted(user, project) == {"trl"}
    services.save_categories(user, project, [])  # nothing at all is a valid choice
    assert wanted(user, project) == set()
    services.save_categories(user, project, None)
    assert wanted(user, project) == {"trl"}


def test_only_someone_who_can_open_the_project_can_follow(people, project):
    with pytest.raises(ActionNotAllowed):
        services.set_follow(people.cse_student, project, True)
    services.set_follow(people.cse_hod, project, True)
    services.set_follow(people.cse_hod, project, True)
    assert Follow.objects.count() == 1


def test_unfollow_works_after_access_is_lost(people, project):
    Follow.objects.create(user=people.cse_student, project=project)
    services.set_follow(people.cse_student, project, False)
    assert not Follow.objects.exists()


def test_unknown_category_is_refused(people):
    with pytest.raises(ActionNotAllowed):
        services.save_defaults(people.owner, ["trl", "everything"])


def test_follow_button_shows_only_where_the_project_can_be_opened(signed_in, people, project):
    titles, button = reverse("reports:titles"), f'formaction="{reverse("saved:follow", args=[project.pk])}"'
    params = {"year": "", "branch": "", "section": ""}
    assert button in signed_in(people.owner).get(titles, params).content.decode()
    html = signed_in(people.cse_student).get(titles, params).content.decode()
    assert "Smart Irrigation" in html and button not in html
    assert button in signed_in(people.owner).get(reverse("projects:detail", args=[project.pk])).content.decode()


def test_following_tab_shows_custom_and_default(signed_in, people, project):
    client, url = signed_in(people.owner), reverse("saved:following")
    client.post(reverse("saved:follow", args=[project.pk]), {"on": "1"})
    assert "Default updates" in client.get(url).content.decode()
    settings = reverse("saved:follow_settings", args=[project.pk])
    client.post(settings, {"categories": ["hours", "results"]})
    assert "Custom updates" in client.get(url).content.decode()
    assert wanted(people.owner, project) == {"hours", "results"}
    client.post(settings, {"use_defaults": "1", "categories": ["hours"]})
    assert "Default updates" in client.get(url).content.decode()
    client.post(reverse("saved:follow_defaults"), {"categories": ["discussion"]})
    assert wanted(people.owner, project) == {"discussion"}


def test_another_persons_follow_cannot_be_changed(signed_in, people, project):
    services.set_follow(people.owner, project, True)
    response = signed_in(people.admin).post(
        reverse("saved:follow_settings", args=[project.pk]), {"categories": ["hours"]}
    )
    assert response.status_code == 404
    assert Follow.objects.get().categories is None


def test_closed_semester_says_there_are_no_more_updates(signed_in, people, project, close_semester):
    services.set_follow(people.owner, project, True)
    client = signed_in(people.owner)
    close_semester()
    assert "Semester closed. No more updates." in client.get(reverse("saved:following")).content.decode()
