"""Shared pytest fixtures.

Backend (API) tests use Flask's in-process test client — no real socket.
End-to-end page tests spin up the real app on a random port (werkzeug
``make_server``) and drive the system Chromium via Playwright.

All JSON state is isolated into a per-session temp dir; ``config_dir`` wipes it
before each test so every test starts in first-run setup mode with default
settings. ``NASPORTAL_CONFIG`` is set at import time (before ``app`` is first
imported, since ``config.py`` reads it at module load).
"""
import base64
import os
import pathlib
import sys
import tempfile
import threading

_HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE.parent / "backend"))

_SESSION_CONFIG = tempfile.mkdtemp(prefix="nasportal_test_")
os.environ["NASPORTAL_CONFIG"] = _SESSION_CONFIG

# Prefer the system Chromium (no browser download). If absent, Playwright
# falls back to its bundled browser — run `playwright install chromium`.
if os.path.exists("/usr/bin/chromium"):
    os.environ.setdefault("NASPORTAL_CHROMIUM", "/usr/bin/chromium")

import pytest  # noqa: E402
from werkzeug.serving import make_server  # noqa: E402


def login(client, password="testpw"):
    """Helper for backend tests: run the first-run setup login."""
    r = client.post("/api/auth/login", json={"password": password})
    assert r.status_code == 200, r.get_json()
    return r


@pytest.fixture
def config_dir():
    """Empty config dir per test -> setup mode + default settings."""
    cfg = pathlib.Path(_SESSION_CONFIG)
    for f in cfg.iterdir():
        if f.is_file():
            f.unlink()
    return cfg


@pytest.fixture
def app(config_dir):
    import app as app_module
    return app_module.create_app()


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def base_url(app):
    """Real HTTP server on a random port for browser tests."""
    server = make_server("127.0.0.1", 0, app, threaded=True)
    port = server.server_port
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{port}"
    server.shutdown()


@pytest.fixture
def page(base_url):
    """A Playwright browser page pointed at the running server."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        pytest.skip("playwright not installed (see requirements-dev.txt)")
    chromium_path = os.environ.get("NASPORTAL_CHROMIUM") or None
    with sync_playwright() as p:
        launch_kwargs = {"headless": True, "args": ["--no-sandbox", "--disable-crash-reporter"]}
        if chromium_path:
            launch_kwargs["executable_path"] = chromium_path
        browser = p.chromium.launch(**launch_kwargs)
        pg = browser.new_page()
        yield pg
        browser.close()


# A 1x1 PNG. Small enough to inline, real enough for the browser to decode.
_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


class IconOrigin:
    """A second origin that serves app icons, and records every hit.

    Icons are probed by the browser on the app's own origin, so a test needs a
    host other than the portal. ``hits`` is the request log: the only reliable
    way to assert what the browser asked for, because Playwright's request
    events miss images created by ``new Image()``.
    """

    def __init__(self):
        self.hits = []
        self.url = ""
        self.server = None
        self.served = set()

    def serve(self, *paths):
        """Start serving these paths (so a test can make an icon appear)."""
        self.served.update(paths)


def _icon_origin(served):
    origin = IconOrigin()
    origin.served.update(served)

    def wsgi(environ, start_response):
        path = environ.get("PATH_INFO", "")
        origin.hits.append(path)
        if path in origin.served:
            # Cacheable, like a real server. The browser then serves the
            # display insert from cache and `hits` stays a probe count.
            start_response("200 OK", [
                ("Content-Type", "image/png"),
                ("Content-Length", str(len(_PNG))),
                ("Cache-Control", "max-age=3600"),
            ])
            return [_PNG]
        start_response("404 Not Found", [
            ("Cache-Control", "no-store"),
            ("Content-Type", "text/plain"),
        ])
        return [b"not found"]

    server = make_server("127.0.0.1", 0, wsgi, threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    origin.server = server
    origin.url = f"http://127.0.0.1:{server.server_port}"
    return origin


@pytest.fixture
def icon_server():
    """Serves /favicon.ico, /app1/favicon.ico and two stored-icon paths."""
    origin = _icon_origin({"/favicon.ico", "/app1/favicon.ico", "/a.png", "/b.png"})
    yield origin
    origin.server.shutdown()


@pytest.fixture
def dead_icon_server():
    """404s everything, so every candidate fails and the browser keeps the
    letter glyph. Used for the negative-path and TTL tests."""
    origin = _icon_origin(set())
    yield origin
    origin.server.shutdown()


@pytest.fixture
def closed_url():
    """A URL nothing listens on. The browser's fetch rejects at the network
    layer, which is the "not reachable" signal the link probe keys on."""
    import socket
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))  # bound, never listening -> connection refused
    port = sock.getsockname()[1]
    yield f"http://127.0.0.1:{port}/"
    sock.close()


@pytest.fixture
def slow_url():
    """Accepts the connection but never answers. An image load against it
    hangs until the client's own timeout fires, which is what a blackholed
    route looks like."""
    import time

    def wsgi(environ, start_response):
        time.sleep(30)  # longer than IMAGE_TIMEOUT_MS, so the client gives up first
        start_response("200 OK", [("Content-Type", "image/png"), ("Content-Length", "0")])
        return [b""]

    server = make_server("127.0.0.1", 0, wsgi, threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/"
    server.shutdown()


@pytest.fixture
def cors_icon_server():
    """An app that declares its icon at a custom path and allows CORS. This is
    the only cross-origin read a browser permits, so it is how the client can
    discover an icon that the conventional paths do not cover."""
    html = (
        b"<!doctype html><html><head>"
        b'<link rel="icon" type="image/png" href="/odd/spot.png">'
        b"</head><body></body></html>"
    )

    def wsgi(environ, start_response):
        path = environ.get("PATH_INFO", "")
        cors = [("Access-Control-Allow-Origin", "*")]
        if path == "/app/":
            start_response("200 OK", cors + [
                ("Content-Type", "text/html"),
                ("Content-Length", str(len(html))),
            ])
            return [html]
        if path == "/odd/spot.png":
            start_response("200 OK", cors + [
                ("Content-Type", "image/png"),
                ("Content-Length", str(len(_PNG))),
                ("Cache-Control", "max-age=3600"),
            ])
            return [_PNG]
        start_response("404 Not Found", [
            ("Cache-Control", "no-store"),
            ("Content-Type", "text/plain"),
        ])
        return [b"not found"]

    server = make_server("127.0.0.1", 0, wsgi, threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    origin = IconOrigin()
    origin.server = server
    origin.url = f"http://127.0.0.1:{server.server_port}"
    yield origin
    server.shutdown()
