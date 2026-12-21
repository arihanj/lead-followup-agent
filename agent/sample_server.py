"""Serve sample_sites/ on 127.0.0.1 so the demo never depends on a real website."""

import functools
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

SITES_DIR = Path(__file__).resolve().parent.parent / "sample_sites"
PORT = 8765


class _QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):  # keep the console clean
        pass


def start(port: int = PORT) -> ThreadingHTTPServer | None:
    """Serve in a background thread. Returns None if the port is taken (e.g. `make serve` is already running)."""
    handler = functools.partial(_QuietHandler, directory=str(SITES_DIR))
    try:
        server = ThreadingHTTPServer(("127.0.0.1", port), handler)
    except OSError:
        return None
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server
