"""Friendly, styled error pages.

Flask's default error pages have no site styles and little help for the user.
These handlers show the same page design as the rest of the site, with one
short title, one clear message and a link back to the start page.
"""

from flask import jsonify, render_template, request
from werkzeug.exceptions import default_exceptions

# Status code: (short title, default message).
_ERROR_PAGES = {
    400: (
        "Bad request",
        "The request could not be understood. Go back and try again.",
    ),
    404: (
        "Page not found",
        "The page you asked for does not exist. Check the address or go back.",
    ),
    405: (
        "Method not allowed",
        "That action is not allowed on this page. Go back and use the link or button.",
    ),
    413: (
        "Form too large",
        "The form or request is too large. Use fewer fields or shorter values.",
    ),
    429: (
        "Too many requests",
        "Wait a moment, then try again.",
    ),
    500: (
        "Something went wrong",
        "The server could not finish your request. Try again in a moment.",
    ),
}


def _make_handler(status_code):
    title, default_message = _ERROR_PAGES[status_code]
    werkzeug_default = default_exceptions[status_code].description

    def handler(error):
        # Keep a specific message that a route passed to abort(), such as
        # "Your session has expired." for a bad logout form.
        message = error.description
        if not message or message == werkzeug_default:
            message = default_message
        # The JSON API is used by the frontend service. It gets JSON too.
        if request.path.startswith("/api/"):
            return jsonify(error=message), status_code
        return render_template(
            "error.html", title=title, message=message
        ), status_code

    return handler


def init_app(app):
    """Make HTTP errors use the site error page."""

    for status_code in _ERROR_PAGES:
        app.register_error_handler(status_code, _make_handler(status_code))
