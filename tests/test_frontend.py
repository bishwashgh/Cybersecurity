"""Tests for the separate frontend service pages and proxy fallback."""

import importlib.util
import sys
from pathlib import Path

FRONTEND_DIR = Path(__file__).resolve().parents[1] / "frontend"


def load_frontend_module():
    spec = importlib.util.spec_from_file_location(
        "frontend_service_app", FRONTEND_DIR / "app.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_frontend_app():
    return load_frontend_module().app


def test_frontend_pages_render_with_mobile_viewport_and_skip_link():
    frontend_app = load_frontend_app()
    client = frontend_app.test_client()

    for path, text in (
        ("/", "Secure accounts start here."),
        ("/register", "Create an account"),
        ("/login", "Sign in"),
        ("/registered", "Account created"),
        ("/account", "Your account"),
        ("/change-password", "Change password"),
    ):
        response = client.get(path)
        html = response.get_data(as_text=True)
        assert response.status_code == 200, path
        assert text in html, path
        assert 'name="viewport"' in html
        assert 'class="skip-link"' in html
        assert 'id="main-content"' in html
        assert "http://localhost:5000" not in html  # browser never calls backend directly
        assert "X-Content-Type-Options" in response.headers
        assert "no-store" in response.headers["Cache-Control"]


def test_frontend_register_page_has_all_three_captcha_modes():
    frontend_app = load_frontend_app()
    client = frontend_app.test_client()
    html = client.get("/register").get_data(as_text=True)

    assert 'data-captcha-kind="text"' in html
    assert 'data-captcha-kind="image"' in html
    assert 'data-captcha-kind="swipe"' in html
    assert 'id="captcha-choices"' in html
    assert 'id="captcha-swipe"' in html
    assert 'id="swipe-range"' in html
    assert 'id="captcha-image"' in html
    assert "js/register.js" in html
    assert "js/password-strength.js" in html


def test_frontend_static_files_are_served():
    frontend_app = load_frontend_app()
    client = frontend_app.test_client()

    for path in (
        "/static/css/style.css",
        "/static/js/api.js",
        "/static/js/register.js",
        "/static/js/login.js",
        "/static/js/account.js",
        "/static/js/change-password.js",
        "/static/js/password-strength.js",
    ):
        response = client.get(path)
        assert response.status_code == 200, path
        assert "default-src 'self'" in response.headers["Content-Security-Policy"]


def test_frontend_templates_have_no_inline_scripts_styles_or_handlers():
    for path in (FRONTEND_DIR / "templates").glob("*.html"):
        html = path.read_text(encoding="utf-8")
        assert "<script>" not in html, path.name
        assert "style=" not in html, path.name
        assert "onclick=" not in html, path.name
        assert "onload=" not in html, path.name


def test_frontend_health_and_api_show_503_when_backend_is_down(monkeypatch):
    frontend_app = load_frontend_app()
    frontend_app.config["BACKEND_URL"] = "http://127.0.0.1:9"
    client = frontend_app.test_client()

    health = client.get("/health")
    assert health.status_code == 503
    body = health.get_json()
    assert body["status"] == "error"
    assert body["backend"] == "down"
    assert body["reason"] == "backend not reachable"

    api = client.get("/api/csrf")
    assert api.status_code == 503
    assert "not reachable" in api.get_json()["error"]


def test_backend_url_normalisation():
    module = load_frontend_module()
    for raw, expected in (
        ("", "http://127.0.0.1:5000"),
        ("   ", "http://127.0.0.1:5000"),
        ("https://secure-register.onrender.com", "https://secure-register.onrender.com"),
        ("https://secure-register.onrender.com/", "https://secure-register.onrender.com"),
        ("secure-register.onrender.com", "https://secure-register.onrender.com"),
        ("secure-register.onrender.com:", "https://secure-register.onrender.com"),
        ("http://127.0.0.1:5000/", "http://127.0.0.1:5000"),
        ("127.0.0.1:5000", "http://127.0.0.1:5000"),
        ("localhost", "http://localhost:5000"),
        ("secure-register", "http://secure-register:10000"),
        ("secure-register:10000", "http://secure-register:10000"),
    ):
        assert module._backend_url(raw) == expected, raw


def test_frontend_unknown_page_shows_friendly_error():
    frontend_app = load_frontend_app()
    client = frontend_app.test_client()

    response = client.get("/no-such-page")
    html = response.get_data(as_text=True)
    assert response.status_code == 404
    assert "Page not found" in html
