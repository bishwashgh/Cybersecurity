"""Local development entry point.

Run with:  python run.py
Set FLASK_DEBUG=1 only on your own machine to turn on the reloader.
"""

import os

from app import create_app

app = create_app()

if __name__ == "__main__":
    app.run(debug=os.environ.get("FLASK_DEBUG", "0") == "1")
