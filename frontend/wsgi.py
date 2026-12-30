"""Production entry point for the frontend service.

Gunicorn runs this file with ``--chdir frontend wsgi:app``.
"""

from app import app
