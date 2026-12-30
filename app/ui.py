"""New interface pages and static files, served by the same Flask service.

The new interface is HTML, CSS and JavaScript. Its pages live under ``/app/``
and call the JSON API at ``/api/*`` on the same site, so the session cookie
needs no cross-site settings and there is no second service to deploy.

The old server-rendered pages stay at ``/register`` and the other old paths
so the earlier tests keep their expected behaviour.
"""

from pathlib import Path

from flask import Blueprint, render_template

FRONTEND_DIR = Path(__file__).resolve().parents[1] / "frontend"

ui_bp = Blueprint(
    "ui",
    __name__,
    url_prefix="/app",
    template_folder=str(FRONTEND_DIR / "templates"),
    static_folder=str(FRONTEND_DIR / "static"),
    static_url_path="/static",
)


@ui_bp.get("/")
def home():
    return render_template("ui_home.html", page="home")


@ui_bp.get("/register")
def register():
    return render_template("ui_register.html", page="register")


@ui_bp.get("/registered")
def registered():
    return render_template("ui_registered.html", page="registered")


@ui_bp.get("/login")
def login():
    return render_template("ui_login.html", page="login")


@ui_bp.get("/account")
def account():
    return render_template("ui_account.html", page="account")


@ui_bp.get("/change-password")
def change_password():
    return render_template("ui_change_password.html", page="change")
