"""Production entry point for Gunicorn and Render.

Gunicorn runs this file with ``wsgi:app``. The app object is made here once
for each worker. ``run.py`` is still used for local development.
"""

from app import create_app

app = create_app()
