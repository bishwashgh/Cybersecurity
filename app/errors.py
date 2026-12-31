"""JSON error replies for the API-only backend.

There are no HTML error pages. Every HTTP error gets a short JSON body with
an ``error`` message.
"""

from flask import jsonify
from werkzeug.exceptions import default_exceptions

# Status code: default message.
_ERROR_MESSAGES = {
    400: "The request could not be understood. Go back and try again.",
    404: "The page you asked for does not exist. Check the address or go back.",
    405: "That action is not allowed on this page. Go back and use the link or button.",
    413: "The form or request is too large. Use fewer fields or shorter values.",
    429: "Wait a moment, then try again.",
    500: "The server could not finish your request. Try again in a moment.",
}


def _make_handler(status_code):
    default_message = _ERROR_MESSAGES[status_code]
    werkzeug_default = default_exceptions[status_code].description

    def handler(error):
        # Keep a specific message that a route passed to abort(), such as
        # "Your session has expired." for a bad logout form.
        message = error.description
        if not message or message == werkzeug_default:
            message = default_message
        return jsonify(error=message), status_code

    return handler


def init_app(app):
    """Make HTTP errors return JSON."""

    for status_code in _ERROR_MESSAGES:
        app.register_error_handler(status_code, _make_handler(status_code))
