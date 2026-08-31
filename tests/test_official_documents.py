"""Official-document manifest and bounded raw acquisition."""

from __future__ import annotations

from polimarket.collectors import official_documents as official
from polimarket.db import repo, transaction
from polimarket.fetch import Fetched
from polimarket.robots import RobotsDisallowed


class SnapshotFetcher:
    """Offline Fetcher stand-in that still exercises the real snapshot store."""

    def __init__(self, conn, fail_once=(), robots_block=()):
        self.conn = conn
        self.calls: list[str] = []
        self.fail_once = set(fail_once)
        self.robots_block = set(robots_block)

    def get(self, url, *, source_slug, **kwargs):
        self.calls.append(url)
        if url in self.robots_block:
            raise RobotsDisallowed(url)
        if url in self.fail_once:
            self.fail_once.remove(url)
            raise RuntimeError("temporary failure")
        content = f"raw:{url}".encode()
        snapshot_id = repo.record_snapshot(
            self.conn, source_slug=source_slug, url=url, content=content,
            media_type="application/pdf",
        )
        return Fetched(snapshot_id, content, 200, False, url)


def test_manifest_is_official_unique_and_covers_priority_families():
    official.validate_manifest()
    docs = official.OFFICIAL_DOCUMENTS
    assert len(docs) >= 40
    assert len({doc.url for doc in docs}) == len(docs)
    assert {doc.source_slug for doc in docs} == {
        "district_panchayat", "gujarat_sec", "cag",
    }
    categories = {doc.category for doc in docs}
    assert {"district_budget", "district_statistics", "district_annual_report",
            "local_delimitation", "local_election_result", "state_audit"} <= categories
    assert any("Okha Nagarpalika" in doc.title for doc in docs)
    assert all("myneta" not in doc.url.lower() for doc in docs)


def test_collection_is_bounded_and_resumes_without_refetching(conn):
    docs = official.OFFICIAL_DOCUMENTS[:3]
    fetcher = SnapshotFetcher(conn)

    with transaction(conn):
        first = official.collect(conn, fetcher, limit=2, documents=docs)
    assert first["attempted"] == first["fetched"] == 2
    assert first["remaining"] == 1
    assert len(fetcher.calls) == 2

    with transaction(conn):
        second = official.collect(conn, fetcher, limit=2, documents=docs)
    assert second["already_available"] == 2
    assert second["attempted"] == second["fetched"] == 1
    assert second["remaining"] == 0

    with transaction(conn):
        third = official.collect(conn, fetcher, limit=2, documents=docs)
    assert third["already_available"] == 3
    assert third["attempted"] == third["fetched"] == 0
    assert len(fetcher.calls) == 3
    assert conn.execute("SELECT count(*) FROM source_snapshot").fetchone()[0] == 3
    assert conn.execute(
        "SELECT count(*) FROM discovered_document WHERE fetch_status='FETCHED'"
    ).fetchone()[0] == 3


def test_failed_documents_are_retryable_and_do_not_stop_the_batch(conn):
    docs = official.OFFICIAL_DOCUMENTS[:2]
    fetcher = SnapshotFetcher(conn, fail_once={docs[0].url})

    with transaction(conn):
        first = official.collect(conn, fetcher, limit=2, documents=docs)
    assert first["failed"] == 1
    assert first["fetched"] == 1
    assert first["remaining"] == 1

    with transaction(conn):
        second = official.collect(conn, fetcher, limit=1, documents=docs)
    assert second["fetched"] == 1
    assert second["failed"] == 0
    assert second["remaining"] == 0


def test_robots_rejection_is_recorded_and_not_retried(conn):
    docs = official.OFFICIAL_DOCUMENTS[:1]
    fetcher = SnapshotFetcher(conn, robots_block={docs[0].url})

    with transaction(conn):
        first = official.collect(conn, fetcher, limit=1, documents=docs)
    with transaction(conn):
        second = official.collect(conn, fetcher, limit=1, documents=docs)

    assert first["skipped"] == second["skipped"] == 1
    assert second["attempted"] == 0
    assert second["already_available"] == second["remaining"] == 0
    assert fetcher.calls == [docs[0].url]
    row = conn.execute(
        "SELECT fetch_status, fetch_error FROM discovered_document WHERE url=?",
        (docs[0].url,),
    ).fetchone()
    assert row["fetch_status"] == "SKIPPED"
    assert docs[0].url in row["fetch_error"]


def test_preexisting_encoded_snapshot_is_recognised(conn):
    doc = official.OFFICIAL_DOCUMENTS[1]  # URL contains a space.
    with transaction(conn):
        snapshot_id = repo.record_snapshot(
            conn, source_slug=doc.source_slug,
            url=doc.url.replace(" ", "%20"), content=b"existing raw PDF",
            media_type="application/pdf",
        )
        stats = official.collect(
            conn, SnapshotFetcher(conn), limit=0, documents=(doc,),
        )

    assert stats["already_available"] == 1
    assert stats["remaining"] == 0
    assert conn.execute(
        "SELECT snapshot_id FROM discovered_document WHERE url=?", (doc.url,),
    ).fetchone()[0] == snapshot_id
