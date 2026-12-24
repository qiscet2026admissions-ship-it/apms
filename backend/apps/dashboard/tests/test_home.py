from apps.core import roles


def test_dashboard_renders_with_layout(client, make_user):
    client.force_login(make_user(roles=[roles.HEAD], must_change_password=False))
    response = client.get("/")
    assert response.status_code == 200
    html = response.content.decode()
    assert 'class="menu-strip"' in html  # the menu from the base layout
    assert "No semester is running" in html


def test_menu_follows_the_signed_in_role(client, make_user):
    client.force_login(make_user(roles=[roles.ADMIN], must_change_password=False))
    assert any(area["label"] == "System" for area in client.get("/").context["menu"])
    client.force_login(make_user(roles=[roles.STUDENT], must_change_password=False))
    student = client.get("/")
    assert not any(area["label"] == "System" for area in student.context["menu"])
    assert "Audit Log" not in student.content.decode()
