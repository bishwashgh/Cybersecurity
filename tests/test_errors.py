"""Tests for JSON error replies."""


def test_unknown_page_returns_json_404_with_security_headers(client):
    response = client.get("/no-such-page")
    data = response.get_json()

    assert response.status_code == 404
    assert response.mimetype == "application/json"
    assert "does not exist" in data["error"]
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert "no-store" in response.headers["Cache-Control"]


def test_wrong_method_returns_json_405(client):
    response = client.get("/api/login")

    assert response.status_code == 405
    assert response.mimetype == "application/json"
    assert "not allowed" in response.get_json()["error"]


def test_oversized_body_returns_json_413(client):
    csrf = client.get("/api/csrf").get_json()["csrfToken"]
    response = client.post(
        "/api/login",
        headers={"X-CSRF-Token": csrf},
        json={"username": "a" * (17 * 1024), "password": "x"},
    )

    assert response.status_code == 413
    assert response.mimetype == "application/json"
    assert "too large" in response.get_json()["error"]


def test_unexpected_error_returns_json_without_details(app):
    def boom():
        raise RuntimeError("test failure")

    app.config["PROPAGATE_EXCEPTIONS"] = False
    app.add_url_rule("/boom", view_func=boom)
    response = app.test_client().get("/boom")
    data = response.get_json()

    assert response.status_code == 500
    assert response.mimetype == "application/json"
    assert "Something went wrong" not in data["error"]
    assert "server could not finish" in data["error"]
    assert "test failure" not in response.get_data(as_text=True)
