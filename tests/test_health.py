"""Tests for the health check endpoint used by uptime monitors."""

import psycopg


def test_health_returns_ok_and_json_when_database_is_up(client):
    response = client.get("/health")

    assert response.status_code == 200
    assert response.mimetype == "application/json"
    assert response.get_json() == {"status": "ok", "database": "ok"}


def test_health_needs_no_login_csrf_token_or_cookie(client):
    response = client.get("/health")

    assert response.status_code == 200
    assert "Set-Cookie" not in response.headers


def test_health_returns_503_when_database_is_down(client, monkeypatch):
    from app import db as db_module

    def broken_connection():
        raise psycopg.OperationalError("database is not reachable")

    monkeypatch.setattr(db_module, "get_db", broken_connection)
    response = client.get("/health")

    assert response.status_code == 503
    assert response.get_json() == {"status": "error", "database": "down"}
    assert "not reachable" not in response.get_data(as_text=True)
