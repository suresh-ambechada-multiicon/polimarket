"""Bounded legislative raw-data manifest."""

from __future__ import annotations

from polimarket.collectors import legislative_documents as legislative
from polimarket.db import repo, transaction
from polimarket.fetch import Fetched


class SnapshotFetcher:
    def __init__(self, conn, fail_once=()):
        self.conn = conn
        self.calls: list[tuple[str, str]] = []
        self.fail_once = set(fail_once)

    def get(self, url, *, source_slug, **kwargs):
        self.calls.append((url, source_slug))
        if url in self.fail_once:
            self.fail_once.remove(url)
            raise RuntimeError("temporary failure")
        content = f"raw:{url}".encode()
        snapshot_id = repo.record_snapshot(
            self.conn, source_slug=source_slug, url=url, content=content,
            media_type="text/html",
        )
        return Fetched(snapshot_id, content, 200, False, url)


def test_manifest_is_allowlisted_person_specific_and_rights_separated():
    legislative.validate_manifest()
    docs = legislative.LEGISLATIVE_DOCUMENTS
    assert len(docs) == 12
    assert len({doc.url for doc in docs}) == len(docs)
    assert {doc.source_slug for doc in docs} == {"prs", "sansad", "neva_gujarat"}
    assert {doc.seat for doc in legislative.PRS_DOCUMENTS} >= {
        "PC 12 Jamnagar", "AC 81 Khambhalia", "AC 82 Dwarka",
    }
    assert all(doc.source_slug == "prs" for doc in legislative.PRS_DOCUMENTS)
    assert all(
        doc.policy == "CC_BY_4_SNAPSHOT" for doc in legislative.PRS_DOCUMENTS
    )
    assert all(
        doc.policy == "REFERENCE_ONLY" for doc in legislative.RESEARCH_REFERENCES
    )
    assert all("login" not in doc.url.lower() for doc in docs)
    assert all("cms.neva.gov.in" not in doc.url for doc in docs)


def test_collection_fetches_only_cc_by_pages_and_is_bounded(conn):
    fetcher = SnapshotFetcher(conn)
    with transaction(conn):
        first = legislative.collect(conn, fetcher, limit=2)

    assert first["manifest"] == 12
    assert first["reusable"] == first["reference_only"] == 6
    assert first["attempted"] == first["fetched"] == 2
    assert first["remaining"] == 4
    assert len(fetcher.calls) == 2
    assert {source for _, source in fetcher.calls} == {"prs"}

    refs = conn.execute(
        """SELECT d.fetch_status, d.fetch_error, s.slug
           FROM discovered_document d JOIN source s ON s.id=d.source_id
           WHERE s.slug IN ('sansad','neva_gujarat')"""
    ).fetchall()
    assert len(refs) == 6
    assert {row["fetch_status"] for row in refs} == {"SKIPPED"}
    assert all("reference only" in row["fetch_error"] for row in refs)


def test_collection_resumes_and_retries_failures(conn):
    docs = legislative.PRS_DOCUMENTS[:2]
    fetcher = SnapshotFetcher(conn, fail_once={docs[0].url})

    with transaction(conn):
        first = legislative.collect(conn, fetcher, limit=2, documents=docs)
    assert first["failed"] == 1
    assert first["fetched"] == 1
    assert first["remaining"] == 1

    with transaction(conn):
        second = legislative.collect(conn, fetcher, limit=2, documents=docs)
    assert second["already_available"] == 1
    assert second["attempted"] == second["fetched"] == 1
    assert second["remaining"] == 0

    with transaction(conn):
        third = legislative.collect(conn, fetcher, limit=2, documents=docs)
    assert third["attempted"] == third["fetched"] == 0
    assert len(fetcher.calls) == 3


def test_preexisting_prs_snapshot_is_recognised(conn):
    doc = legislative.PRS_DOCUMENTS[0]
    with transaction(conn):
        conn.execute(
            """INSERT INTO discovered_document
               (url, host, source_id, link_text, found_on, media_hint, relevance,
                fetch_status, fetch_error)
               VALUES (?,?,?,?,?,'html','district','FAILED','old transient failure')""",
            (doc.url, "prsindia.org", repo.source_id(conn, "prs"), doc.title,
             doc.found_on),
        )
        snapshot_id = repo.record_snapshot(
            conn, source_slug="prs", url=doc.url, content=b"existing PRS HTML",
            media_type="text/html",
        )
        stats = legislative.collect(
            conn, SnapshotFetcher(conn), limit=0, documents=(doc,),
        )

    assert stats["already_available"] == 1
    assert stats["remaining"] == 0
    assert conn.execute(
        "SELECT snapshot_id FROM discovered_document WHERE url=?", (doc.url,),
    ).fetchone()[0] == snapshot_id
