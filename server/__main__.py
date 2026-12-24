"""Run the server with waitress (a small, production-grade WSGI server).

Usage:
    python -m server
Honors KAM_HOST / KAM_PORT (see server/config.py).
"""
from __future__ import annotations

from waitress import serve

from . import config, create_app
from .library import library


def main() -> None:
    app = create_app()
    if config.RESCAN_MINUTES > 0:
        library.scan_every(config.RESCAN_MINUTES)
    print(f"Kids Audio Machine")
    print(f"  music:  {config.MUSIC_DIR}")
    print(f"  data:   {config.DATA_DIR}")
    print(f"  serving http://{config.HOST}:{config.PORT}")
    serve(app, host=config.HOST, port=config.PORT, threads=8)


if __name__ == "__main__":
    main()
