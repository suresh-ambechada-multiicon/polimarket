"""Public, aggregate-only local finance and audit acquisition."""

from __future__ import annotations

import json

import httpx

from polimarket.collectors import local_finance_raw as finance
from polimarket.db import repo, transaction
from polimarket.fetch import Fetched
from polimarket.robots import RobotsDisallowed


def _content(report: finance.PublicReport) -> bytes:
    if report.category == "accounting_completeness":
        level = "Block Wise Summary Report" if report.scope_level == "DISTRICT" \
            else "Village Wise Summary Report"
        name = finance.BLOCKS.get(report.scope_code, "")
        return f"{level} {finance.DISTRICT_NAME} {name}".encode()
    if report.category == "receipt_payment":
        level = "Block wise Receipt and Payment Statement" \
            if report.scope_level == "DISTRICT" \
            else "Village wise Receipt and Payment Statement"
        name = finance.BLOCKS.get(report.scope_code, "")
        return f"{level} {finance.DISTRICT_NAME} {name}".encode()
    if report.category == "monthly_receipt_expenditure":
        return f"Month wise Summary Report {finance.DISTRICT_NAME}".encode()
    if report.category == "audit_coverage":
        return json.dumps([
            {"id": n, "gpCount": 1, "auditeeCount": 1, "auditorCount": 0,
             "year": 0, "code": int(code), "name": name, "entityCode": 0}
            for n, (code, name) in enumerate(finance.BLOCKS.items(), 1)
        ]).encode()
    return json.dumps([
        {"local_body_type_name": "Panchayat", "category": "P"}
    ]).encode()


class SnapshotFetcher:
    def __init__(self, conn, *, invalid=(), robots=(), http_status=()):
        self.conn = conn
        self.calls: list[str] = []
        self.invalid = set(invalid)
        self.robots = set(robots)
        self.http_status = set(http_status)

    def get(self, url, *, source_slug, **kwargs):
        self.calls.append(url)
        report = next(report for report in finance.PUBLIC_REPORTS if report.url == url)
        if url in self.robots:
            raise RobotsDisallowed(url)
        if url in self.http_status:
            request = httpx.Request("GET", url)
            response = httpx.Response(404, request=request)
            raise httpx.HTTPStatusError("not found", request=request, response=response)
        content = b"public portal error page" if url in self.invalid else _content(report)
        snapshot_id = repo.record_snapshot(
            self.conn, source_slug=source_slug, url=url, content=content,
            http_status=200,
            media_type="application/json" if report.media_hint == "json"
            else "text/html",
        )
        return Fetched(snapshot_id, content, 200, False, url)


def test_manifest_is_district_only_aggregate_and_covers_both_portals():
    finance.validate_manifest()
    reports = finance.PUBLIC_REPORTS
    assert len(reports) == 89
    assert {report.source_slug for report in reports} == {
        "egramswaraj", "auditonline",
    }
    assert {report.scope_code for report in reports} == {
        finance.DISTRICT_CODE, *finance.BLOCKS,
    }
    assert {"accounting_completeness", "receipt_payment",
            "monthly_receipt_expenditure", "audit_coverage"} <= {
        report.category for report in reports
    }
    lowered = " ".join(report.url.lower() for report in reports)
    for forbidden in ("voucher", "beneficiary", "vendor", "owasp_csrftoken",
                      "auditorassigned", "auditgeneratedreport"):
        assert forbidden not in lowered


def test_source_rights_and_provenance_are_explicit(conn):
    rows = conn.execute(
        """SELECT slug, redistributable, licence FROM source
           WHERE slug IN ('egramswaraj','auditonline') ORDER BY slug"""
    ).fetchall()
    assert [row["slug"] for row in rows] == ["auditonline", "egramswaraj"]
    assert all(row["redistributable"] == 0 for row in rows)
    assert all("Research-only" in row["licence"] for row in rows)

    reports = tuple(report for report in finance.PUBLIC_REPORTS
                    if report.financial_year == "2025-2026")
    fetcher = SnapshotFetcher(conn)
    with transaction(conn):
        stats = finance.collect(conn, fetcher, limit=4, reports=reports)
    slugs = {
        row["slug"] for row in conn.execute(
            """SELECT DISTINCT s.slug FROM source_snapshot ss
               JOIN source s ON s.id=ss.source_id"""
        )
    }
    assert stats["fetched"] == 4
    assert slugs == {"egramswaraj", "auditonline"}


def test_collection_is_bounded_selectable_and_resumable(conn):
    reports = finance.PUBLIC_REPORTS[:5]
    fetcher = SnapshotFetcher(conn)
    with transaction(conn):
        first = finance.collect(conn, fetcher, limit=2, reports=reports)
    assert first["selected"] == 5
    assert first["attempted"] == first["fetched"] == 2
    assert first["remaining"] == 3

    with transaction(conn):
        second = finance.collect(conn, fetcher, limit=10, reports=reports)
    assert second["already_available"] == 2
    assert second["attempted"] == second["fetched"] == 3
    assert second["remaining"] == 0

    with transaction(conn):
        third = finance.collect(conn, fetcher, limit=10, reports=reports)
    assert third["already_available"] == 5
    assert third["attempted"] == 0
    assert len(fetcher.calls) == 5


def test_source_year_and_category_filters_register_only_selected(conn):
    fetcher = SnapshotFetcher(conn)
    with transaction(conn):
        stats = finance.collect(
            conn, fetcher, limit=0, sources=("auditonline",),
            categories=("audit_coverage",), years=("2024-2025",),
        )
    assert stats["selected"] == 1
    assert stats["remaining"] == 1
    row = conn.execute(
        """SELECT s.slug, d.media_hint, d.relevance
           FROM discovered_document d JOIN source s ON s.id=d.source_id"""
    ).fetchone()
    assert tuple(row) == ("auditonline", "json", "district")
    assert not fetcher.calls


def test_unavailable_and_robots_statuses_are_explicit_and_no_bypass_occurs(conn):
    reports = finance.PUBLIC_REPORTS[:3]
    fetcher = SnapshotFetcher(
        conn, invalid={reports[0].url}, robots={reports[1].url},
        http_status={reports[2].url},
    )
    with transaction(conn):
        stats = finance.collect(conn, fetcher, limit=3, reports=reports)
    assert stats["unavailable"] == 2
    assert stats["blocked"] == 1
    assert stats["fetched"] == 0
    assert len(stats["explicit_exclusions"]) == 3

    rows = conn.execute(
        """SELECT url, fetch_status, fetch_error FROM discovered_document
           ORDER BY id"""
    ).fetchall()
    assert [row["fetch_status"] for row in rows] == [
        "FAILED", "SKIPPED", "FAILED",
    ]
    assert "missing markers" in rows[0]["fetch_error"]
    assert "robots policy" in rows[1]["fetch_error"]
    assert "HTTP 404" in rows[2]["fetch_error"]

    retry = SnapshotFetcher(conn)
    with transaction(conn):
        again = finance.collect(conn, retry, limit=3, reports=reports)
    assert again["fetched"] == 2
    assert reports[1].url not in retry.calls


def test_invalid_selectors_and_bounds_fail_closed(conn):
    fetcher = SnapshotFetcher(conn)
    for kwargs in (
        {"limit": -1},
        {"sources": ("not-a-source",)},
        {"categories": ("voucher_detail",)},
        {"years": ("1999-2000",)},
    ):
        try:
            finance.collect(conn, fetcher, **kwargs)
        except ValueError:
            pass
        else:
            raise AssertionError(f"selector should fail: {kwargs}")
    assert not fetcher.calls


def test_egram_marker_validation_is_case_insensitive():
    report = next(r for r in finance.PUBLIC_REPORTS if r.source_slug == "egramswaraj")
    content = " ".join(marker.upper() for marker in report.expected_markers).encode()
    assert finance._validation_error(report, content) is None
