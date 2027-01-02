"""Application factory for the secure registration prototype.

This service is the JSON API only. The user interface is a separate React
site in ``frontend-react/``.
"""

import os
import secrets
from datetime import timedelta

from flask import Flask

from . import db
from . import errors
from . import security
from .admin import admin_bp
from .api import api_bp
from .captcha_routes import captcha_bp
from .health import health_bp
from .store import store_bp


def create_app(test_config=None):
    """Create and configure the Flask application.

    Tests pass a small dictionary as ``test_config``. Normal runs use the
    defaults below and the PostgreSQL address in ``DATABASE_URL``.
    """

    # This service has no HTML pages or static files.
    app = Flask(
        __name__,
        instance_relative_config=True,
        static_folder=None,
        template_folder=None,
    )

    # The React static site is on another origin. Set FRONTEND_ORIGIN to its
    # address to allow CORS from that site only. Cross-origin cookies need
    # SameSite=None, and browsers accept them only over HTTPS.
    frontend_origin = os.environ.get("FRONTEND_ORIGIN", "").strip().rstrip("/")
    custom_frontend_url = "https://aegisid.bishwasghimire.com.np"
    old_render_frontend_url = "https://secure-register-frontend.onrender.com"
    frontend_url = os.environ.get("FRONTEND_URL", "").strip().rstrip("/")
    if frontend_url == old_render_frontend_url:
        frontend_url = custom_frontend_url
    elif not frontend_url and frontend_origin:
        first_origin = frontend_origin.split(",")[0].strip().rstrip("/")
        if first_origin == old_render_frontend_url:
            frontend_url = custom_frontend_url
        else:
            frontend_url = first_origin

    app.config.from_mapping(
        # A random key per process is fine for local work. Production must set
        # SECRET_KEY in the environment so sessions survive a restart.
        SECRET_KEY=os.environ.get("SECRET_KEY") or secrets.token_hex(32),
        # PostgreSQL connection text. Render fills DATABASE_URL from its
        # PostgreSQL service. The default is for a local database.
        DATABASE_URL=os.environ.get(
            "DATABASE_URL",
            "postgresql://postgres:postgres@localhost:5432/secure_register",
        ),
        # Session cookie flags. The cookie is signed, not encrypted, and it
        # never contains a password hash. Set SESSION_COOKIE_SECURE=1 under
        # HTTPS so the browser sends it only on encrypted connections.
        SESSION_COOKIE_NAME="secure_register_session",
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="None" if frontend_origin else "Lax",
        SESSION_COOKIE_SECURE=os.environ.get("SESSION_COOKIE_SECURE", "0") == "1",
        SESSION_COOKIE_PATH="/",
        # Allowed browser origin for the JSON API. Empty means same-origin
        # only.
        FRONTEND_ORIGIN=frontend_origin,
        PERMANENT_SESSION_LIFETIME=timedelta(minutes=30),
        # Five failed sign-ins lock that username for 15 minutes.
        LOGIN_MAX_FAILED_ATTEMPTS=5,
        LOGIN_LOCKOUT_SECONDS=15 * 60,
        # Small forms never need large request bodies or many fields.
        MAX_CONTENT_LENGTH=16 * 1024,
        MAX_FORM_MEMORY_SIZE=16 * 1024,
        MAX_FORM_PARTS=20,
        # Verification email delivery with Brevo. Leave the key empty to
        # turn sending off. EMAIL_FROM must be a sender that is verified in
        # Brevo.
        BREVO_API_KEY=os.environ.get("BREVO_API_KEY", "").strip(),
        EMAIL_FROM=os.environ.get("EMAIL_FROM", "").strip(),
        # Public address of the React site. The verification link points
        # here so the browser opens the React page.
        FRONTEND_URL=(frontend_url or frontend_origin or "http://localhost:5173"),
        # Google reCAPTCHA v2 keys. Set both on the server to replace the old
        # built-in CAPTCHA with Google reCAPTCHA.
        RECAPTCHA_SITE_KEY=os.environ.get("RECAPTCHA_SITE_KEY", "").strip(),
        RECAPTCHA_SECRET_KEY=os.environ.get("RECAPTCHA_SECRET_KEY", "").strip(),
        # Admin dashboard login. These are environment-only credentials.
        ADMIN_EMAIL=os.environ.get("ADMIN_EMAIL", "").strip(),
        ADMIN_PASSWORD=os.environ.get("ADMIN_PASSWORD", ""),
    )

    if test_config is not None:
        app.config.update(test_config)

    db.init_app(app)
    errors.init_app(app)
    security.init_app(app)
    app.register_blueprint(health_bp)
    app.register_blueprint(api_bp)
    app.register_blueprint(store_bp)
    app.register_blueprint(captcha_bp)
    app.register_blueprint(admin_bp)

    with app.app_context():
        db.init_db()

    return app
