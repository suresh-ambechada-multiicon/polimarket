"""Document discovery provenance and raw-storage boundaries."""

from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace

from polimarket import discover
from polimarket.db import repo


class _AllowAll:
    def allowed(self, _url):
        return True


def test_ceo_plan_repairs_pending_document_provenance(conn):
    sec_id = repo.source_id(conn, "gujarat_sec")
    conn.execute(
        """INSERT INTO discovered_document
           (url, host, source_id, relevance, media_hint)
           VALUES (?,?,?,?,?)""",
        ("https://ceo.gujarat.gov.in/result.pdf", "ceo.gujarat.gov.in",
         sec_id, "district", "pdf"),
    )
    plan = next(p for p in discover.PLANS if p.host == "ceo.gujarat.gov.in")

    discover.crawl_host(conn, replace(plan, seeds=()), robots=_AllowAll(), client=None)

    slug = conn.execute(
        """SELECT s.slug FROM discovered_document d
           JOIN source s ON s.id=d.source_id WHERE d.host=?""",
        (plan.host,),
    ).fetchone()["slug"]
    assert slug == "ceo_gujarat"


def test_fetch_budget_precedes_snapshot_and_reports_dedup(conn, monkeypatch):
    source_id = repo.source_id(conn, "ceo_gujarat")
    urls = [f"https://ceo.gujarat.gov.in/{name}.pdf"
            for name in ("too-large", "copy-a", "copy-b")]
    conn.executemany(
        """INSERT INTO discovered_document
           (url, host, source_id, relevance, media_hint)
           VALUES (?,?,?,?,?)""",
        [(url, "ceo.gujarat.gov.in", source_id, "district", "pdf") for url in urls],
    )
    payloads = {urls[0]: b"123456", urls[1]: b"same", urls[2]: b"same"}

    class FakeFetcher:
        calls = []

        def __init__(self, _conn, **_kwargs):
            self.ingest_run_id = None

        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            pass

        def get(self, url, *, snapshot, **_kwargs):
            self.calls.append(snapshot)
            return SimpleNamespace(content=payloads[url], status=200, url=url)

    import polimarket.fetch as fetch

    monkeypatch.setattr(discover, "RobotsCache", lambda _agent: _AllowAll())
    monkeypatch.setattr(fetch, "Fetcher", FakeFetcher)

    stats = discover.fetch_documents(conn, limit=3, delay=0, max_bytes=5)

    rows = conn.execute(
        "SELECT fetch_status, snapshot_id, byte_size FROM discovered_document ORDER BY id"
    ).fetchall()
    assert (rows[0]["fetch_status"], rows[0]["snapshot_id"], rows[0]["byte_size"]) == (
        "SKIPPED", None, 6)
    assert rows[1]["fetch_status"] == rows[2]["fetch_status"] == "FETCHED"
    assert rows[1]["snapshot_id"] == rows[2]["snapshot_id"]
    assert conn.execute("SELECT count(*) FROM source_snapshot").fetchone()[0] == 1
    assert FakeFetcher.calls == [False, False, False]
    assert stats["skipped_oversize"] == 1
    assert stats["fetched"] == 2
    assert stats["stored_bytes"] == 4
    assert stats["deduplicated"] == 1

