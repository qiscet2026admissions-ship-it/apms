from apps.core import roles


def test_dashboard_renders_with_layout(client, make_user):
    client.force_login(make_user(roles=[roles.HEAD], must_change_password=False))
    response = client.get("/")
    assert response.status_code == 200
    html = response.content.decode()
    assert "navbar-vertical" in html  # sidebar from base layout
    assert "No semester is running" in html


def test_menu_follows_the_signed_in_role(client, make_user):
    client.force_login(make_user(roles=[roles.ADMIN], must_change_password=False))
    assert any(item["label"] == "Audit Log" for item in client.get("/").context["menu"])
    client.force_login(make_user(roles=[roles.STUDENT], must_change_password=False))
    assert not any(item["label"] == "Audit Log" for item in client.get("/").context["menu"])
