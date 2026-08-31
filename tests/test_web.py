from __future__ import annotations

import threading
from pathlib import Path
from urllib.request import urlopen

from polimarket.db import transaction
from polimarket.web import make_server, render


def _db_path(conn) -> Path:
    return Path(conn.execute("PRAGMA database_list").fetchone()["file"])


def test_browser_routes_render_semantic_html(seeded):
    path = _db_path(seeded)
    for route in ("/", "/data", "/sources", "/snapshots", "/documents", "/people",
                  "/people/1", "/elections", "/facts", "/reviews"):
        status, page = render(route, {}, path)
        assert status == 200, route
        assert "<!doctype html>" in page
        assert "<main>" in page and "<nav" in page
        assert "<div" not in page


def test_legacy_holding_without_verification_is_not_labelled_verified(seeded):
    status, page = render("/", {}, _db_path(seeded))
    assert status == 200
    assert "UNVERIFIED" in page
    assert "No captured evidence" in page


def test_browser_escapes_stored_and_query_text(seeded):
    with transaction(seeded):
        seeded.execute(
            "INSERT INTO person (canonical_name) VALUES (?)",
            ("<script>alert('x')</script>",),
        )
    status, page = render("/people", {"q": ["<script>"]}, _db_path(seeded))
    assert status == 200
    assert "<script>alert" not in page
    assert "&lt;script&gt;" in page


def test_browser_serves_local_http_with_security_headers(seeded):
    server = make_server("127.0.0.1", 0, _db_path(seeded))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with urlopen(f"http://127.0.0.1:{server.server_port}/facts?q=assets") as response:
            assert response.status == 200
            assert response.headers["Cache-Control"] == "no-store"
            assert response.headers["Content-Security-Policy"].startswith("default-src 'none'")
            assert b"Internal research data" in response.read()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
