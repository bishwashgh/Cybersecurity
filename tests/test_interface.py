"""Tests for Feature 8: interface polish and error pages."""

from pathlib import Path

from conftest import create_account, login

TEMPLATES_DIR = Path(__file__).resolve().parents[1] / "app" / "templates"


def test_not_found_page_is_styled_and_has_a_way_back(client):
    response = client.get("/no-such-page")
    html = response.get_data(as_text=True)

    assert response.status_code == 404
    assert "Page not found" in html
    assert "The page you asked for does not exist." in html
    assert "Go to the start page" in html
    assert "/static/css/style.css" in html
    assert "X-Content-Type-Options" in response.headers
    assert "no-store" in response.headers["Cache-Control"]


def test_route_specific_bad_request_message_is_kept(client):
    create_account(client)
    login(client)

    response = client.post("/logout")
    html = response.get_data(as_text=True)

    assert response.status_code == 400
    assert "Bad request" in html
    assert "Your session has expired. Reload the account page and try again." in html


def test_wrong_method_shows_friendly_error_page(client):
    response = client.get("/logout")
    html = response.get_data(as_text=True)

    assert response.status_code == 405
    assert "Method not allowed" in html
    assert "That action is not allowed on this page." in html


def test_oversized_form_shows_friendly_error_page(client):
    response = client.post(
        "/login",
        data={
            "csrf_token": "x",
            "username": "a" * (17 * 1024),
            "password": "x",
        },
    )
    html = response.get_data(as_text=True)

    assert response.status_code == 413
    assert "Form too large" in html
    assert "The form or request is too large." in html


def test_unexpected_error_shows_friendly_error_page(app):
    def boom():
        raise RuntimeError("test failure")

    app.config["PROPAGATE_EXCEPTIONS"] = False
    app.add_url_rule("/boom", view_func=boom)
    response = app.test_client().get("/boom")
    html = response.get_data(as_text=True)

    assert response.status_code == 500
    assert "Something went wrong" in html
    assert "The server could not finish your request." in html
    assert "test failure" not in html


def test_pages_have_mobile_viewport_and_skip_link(client):
    create_account(client)
    login(client)

    for path in (
        "/register",
        "/login",
        "/registered",
        "/account",
        "/account/change-password",
    ):
        response = client.get(path)
        html = response.get_data(as_text=True)
        assert response.status_code in (200, 302)
        if response.status_code == 200:
            assert 'name="viewport"' in html
            assert 'class="skip-link"' in html
            assert 'id="main-content"' in html


def test_templates_have_no_inline_scripts_styles_or_handlers():
    for path in TEMPLATES_DIR.glob("*.html"):
        html = path.read_text(encoding="utf-8")
        assert "<script>" not in html, path.name
        assert "style=" not in html, path.name
        assert "onclick=" not in html, path.name
        assert "onload=" not in html, path.name
