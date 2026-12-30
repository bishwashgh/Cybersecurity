"""Application factory for the secure registration prototype."""

import os
import secrets
from datetime import timedelta

from flask import Flask

from . import db
from . import errors
from . import security
from .auth import auth_bp


def create_app(test_config=None):
    """Create and configure the Flask application.

    Tests pass a small dictionary as ``test_config``. Normal runs use the
    defaults below and the ``instance/`` folder for local files.
    """

    app = Flask(__name__, instance_relative_config=True)

    app.config.from_mapping(
        # A random key per process is fine for local work. Production must set
        # SECRET_KEY in the environment so sessions survive a restart.
        SECRET_KEY=os.environ.get("SECRET_KEY") or secrets.token_hex(32),
        # DATA_DIR lets a host such as Render keep the database on a mounted
        # disk. When it is not set, the file stays in the instance/ folder.
        DATABASE=os.path.join(
            os.environ.get("DATA_DIR") or app.instance_path,
            "secure_register.sqlite3",
        ),
        # Session cookie flags. The cookie is signed, not encrypted, and it
        # never contains a password hash. Set SESSION_COOKIE_SECURE=1 under
        # HTTPS so the browser sends it only on encrypted connections.
        SESSION_COOKIE_NAME="secure_register_session",
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.environ.get("SESSION_COOKIE_SECURE", "0") == "1",
        SESSION_COOKIE_PATH="/",
        PERMANENT_SESSION_LIFETIME=timedelta(minutes=30),
        # Five failed sign-ins lock that username for 15 minutes.
        LOGIN_MAX_FAILED_ATTEMPTS=5,
        LOGIN_LOCKOUT_SECONDS=15 * 60,
        # Small forms never need large request bodies or many fields.
        MAX_CONTENT_LENGTH=16 * 1024,
        MAX_FORM_MEMORY_SIZE=16 * 1024,
        MAX_FORM_PARTS=20,
    )

    if test_config is not None:
        app.config.update(test_config)

    os.makedirs(os.path.dirname(app.config["DATABASE"]), exist_ok=True)

    db.init_app(app)
    errors.init_app(app)
    security.init_app(app)
    app.register_blueprint(auth_bp)

    # Templates call csrf_token() to put a hidden token in each form.
    app.jinja_env.globals["csrf_token"] = security.get_csrf_token

    with app.app_context():
        db.init_db()

    return app
