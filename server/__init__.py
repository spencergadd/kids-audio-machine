"""Flask application factory for the kids audio machine."""
from __future__ import annotations

from flask import Flask

from . import config
from .library import library
from .routes import bp


def create_app() -> Flask:
    config.ensure_dirs()
    app = Flask(
        __name__,
        static_folder=str(config.ROOT / "static"),
        static_url_path="",
    )
    app.config["JSON_SORT_KEYS"] = False
    app.register_blueprint(bp)

    # Build the library index once at startup.
    library.scan()
    return app
