"""Health check endpoint for Render and uptime monitors.

UptimeRobot (or any uptime monitor) sends a GET request here at a set
interval. A visit keeps the free web service awake. The check is public and
read-only: it runs one small query and returns JSON, with no login, no CSRF
token and no database rows.
"""

import psycopg
from flask import Blueprint, jsonify

from . import db

health_bp = Blueprint("health", __name__)


@health_bp.get("/health")
def health():
    """Return 200 when the service and database are ready, else 503."""

    try:
        connection = db.get_db()
        connection.execute("SELECT 1")
    except psycopg.Error:
        # Report only that the database is down. Never send details or secrets.
        response = jsonify(status="error", database="down")
        response.status_code = 503
        return response

    return jsonify(status="ok", database="ok")
