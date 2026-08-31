"""Bounded raw capture of public local-finance and audit aggregates.

The allowlist is intentionally narrower than the portals themselves.  It covers
Devbhumi Dwarka district and its four blocks, never follows report links, and
does not request voucher, vendor, beneficiary, auditor, or auditee details.

eGramSwaraj's public finance pages are pre-generated HTML.  AuditOnline exposes
a small public JSON drill-down used by its home-page KPIs; richer exports use a
session CSRF workflow and are recorded as an explicit exclusion rather than
bypassed.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from urllib.parse import urlencode, urlsplit

import httpx

from polimarket.db import repo
from polimarket.fetch import Fetcher
from polimarket.robots import RobotsDisallowed

STATE_CODE = "24"
DISTRICT_CODE = "274431"
DISTRICT_NAME = "Devbhumi Dwarka"
BLOCKS = {
    "4484": "Bhanvad",
    "4490": "Kalyanpur",
    "4491": "Khambhalia",
    "4493": "Okhamandal",
}

EGRAM_YEARS = (
    "2026-2027", "2025-2026", "2024-2025", "2023-2024",
    "2022-2023", "2021-2022", "2020-2021",
)
AUDIT_YEARS = (
    "2025-2026", "2024-2025", "2023-2024", "2022-2023",
    "2021-2022", "2020-2021", "2019-2020",
)

_EGRAM = "https://egramswaraj.gov.in"
_AUDIT = "https://auditonline.gov.in"
_SOURCE_HOSTS = {
    "egramswaraj": "egramswaraj.gov.in",
    "auditonline": "auditonline.gov.in",
}
_FORBIDDEN_PATH_TERMS = (
    "voucher", "vendor", "beneficiary", "auditorassigned", "mappedauditor",
    "auditgeneratedreport", "paymentreport",
)
_AUDIT_BLOCK_FIELDS = {
    "id", "gpCount", "auditeeCount", "auditorCount", "year", "code",
    "name", "entityCode",
}
_AUDIT_BODY_FIELDS = {"local_body_type_name", "category"}

# These are status, not TODO, entries: the collector must never attempt them.
EXPLICIT_EXCLUSIONS = (
    "eGramSwaraj voucher/vendor/beneficiary and payment-detail routes",
    "AuditOnline auditor/auditee/person detail routes",
    "AuditOnline consolidated/report-document POST exports requiring session CSRF",
)


@dataclass(frozen=True, slots=True)
class PublicReport:
    key: str
    title: str
    source_slug: str
    category: str
    url: str
    landing_page: str
    media_hint: str
    financial_year: str | None
    scope_level: str
    scope_code: str
    expected_markers: tuple[str, ...] = ()
    expected_codes: tuple[str, ...] = ()


def _url(base: str, path: str, **params: str) -> str:
    return f"{base}/{path}?{urlencode(params, safe='/')}"


def _egram_reports(year: str) -> list[PublicReport]:
    summary_path = f"SummaryReport{year}/{STATE_CODE}/{DISTRICT_CODE}"
    expenditure_path = f"ExpenditureReport{year}/{STATE_CODE}/{DISTRICT_CODE}"
    reports = [
        PublicReport(
            f"egram:{year}:accounting:district",
            f"District accounting-completeness summary {year}", "egramswaraj",
            "accounting_completeness",
            _url(_EGRAM, "FileRedirect.jsp", FD=summary_path,
                 name=f"{DISTRICT_CODE}.html"),
            f"{_EGRAM}/financialProgressReport.do", "html", year, "DISTRICT",
            DISTRICT_CODE, ("Block Wise Summary Report", DISTRICT_NAME),
        ),
        PublicReport(
            f"egram:{year}:receipt-payment:district",
            f"District block-wise receipt and payment statement {year}",
            "egramswaraj", "receipt_payment",
            _url(_EGRAM, "FileRedirect.jsp", FD=expenditure_path,
                 name=f"{DISTRICT_CODE}.html"),
            f"{_EGRAM}/financialProgressReport.do", "html", year, "DISTRICT",
            DISTRICT_CODE,
            ("Block wise Receipt and Payment Statement", DISTRICT_NAME),
        ),
        PublicReport(
            f"egram:{year}:monthly:district",
            f"District month-wise receipts and expenditure {year}", "egramswaraj",
            "monthly_receipt_expenditure",
            _url(_EGRAM, "FileRedirect.jsp",
                 FD=f"FinancialYear{year}/{STATE_CODE}",
                 name=f"{DISTRICT_CODE}.html"),
            f"{_EGRAM}/financialProgressReport.do", "html", year, "DISTRICT",
            DISTRICT_CODE, ("Month wise Summary Report", DISTRICT_NAME),
        ),
    ]
    for block_code, block_name in BLOCKS.items():
        reports.extend((
            PublicReport(
                f"egram:{year}:accounting:block:{block_code}",
                f"{block_name} GP accounting-completeness summary {year}",
                "egramswaraj", "accounting_completeness",
                _url(_EGRAM, "FileRedirect.jsp", FD=summary_path,
                     name=f"{block_code}.html"),
                f"{_EGRAM}/financialProgressReport.do", "html", year, "BLOCK",
                block_code,
                ("Village Wise Summary Report", DISTRICT_NAME, block_name),
            ),
            PublicReport(
                f"egram:{year}:receipt-payment:block:{block_code}",
                f"{block_name} GP receipt and payment statement {year}",
                "egramswaraj", "receipt_payment",
                _url(_EGRAM, "FileRedirect.jsp", FD=expenditure_path,
                     name=f"{block_code}.html"),
                f"{_EGRAM}/financialProgressReport.do", "html", year, "BLOCK",
                block_code,
                ("Village wise Receipt and Payment Statement", DISTRICT_NAME,
                 block_name),
            ),
        ))
    return reports


def _audit_report(year: str) -> PublicReport:
    return PublicReport(
        f"audit:{year}:block-coverage",
        f"AuditOnline block-level audit coverage {year}", "auditonline",
        "audit_coverage",
        _url(_AUDIT, "centerLevelByYearAndDistrict.htm", year=year,
             districtCode=DISTRICT_CODE, stateId=STATE_CODE),
        f"{_AUDIT}/", "json", year, "DISTRICT", DISTRICT_CODE,
        expected_codes=tuple(BLOCKS),
    )


def _audit_body_reports() -> list[PublicReport]:
    bodies = [("DISTRICT", DISTRICT_CODE, "D", DISTRICT_NAME)] + [
        ("BLOCK", code, "I", name) for code, name in BLOCKS.items()
    ]
    return [
        PublicReport(
            f"audit:body:{code}", f"AuditOnline local-body metadata: {name}",
            "auditonline", "audit_local_body_metadata",
            _url(_AUDIT, "getPanchayatDetail.htm", panchayatType=body_type,
                 panchayatCode=code, stateCode=STATE_CODE),
            f"{_AUDIT}/", "json", None, level, code,
        )
        for level, code, body_type, name in bodies
    ]


def build_manifest() -> tuple[PublicReport, ...]:
    """Build a stable, useful-first allowlist without crawling either portal."""
    reports: list[PublicReport] = []
    for year in EGRAM_YEARS:
        reports.extend(_egram_reports(year))
        if year in AUDIT_YEARS:
            # Interleave the audit view so a small bounded run covers both portals.
            reports.insert(len(reports) - len(BLOCKS) * 2, _audit_report(year))
    reports.extend(_audit_body_reports())
    if AUDIT_YEARS[-1] not in EGRAM_YEARS:
        reports.append(_audit_report(AUDIT_YEARS[-1]))
    return tuple(reports)


PUBLIC_REPORTS = build_manifest()


def validate_manifest(reports: Sequence[PublicReport] = PUBLIC_REPORTS) -> None:
    keys: set[str] = set()
    urls: set[str] = set()
    for report in reports:
        parts = urlsplit(report.url)
        expected_host = _SOURCE_HOSTS.get(report.source_slug)
        if parts.scheme != "https" or parts.hostname != expected_host:
            raise ValueError(f"non-allowlisted public report: {report.url}")
        lowered = f"{parts.path}?{parts.query}".lower()
        if any(term in lowered for term in _FORBIDDEN_PATH_TERMS):
            raise ValueError(f"detail/PII route is forbidden: {report.url}")
        if "owasp_csrftoken" in lowered:
            raise ValueError(f"session-bound route is forbidden: {report.url}")
        if report.scope_code not in {DISTRICT_CODE, *BLOCKS}:
            raise ValueError(f"out-of-district scope: {report.scope_code}")
        if report.key in keys or report.url in urls:
            raise ValueError(f"duplicate manifest report: {report.key}")
        keys.add(report.key)
        urls.add(report.url)


def _register(conn: sqlite3.Connection, reports: Sequence[PublicReport]) -> None:
    for report in reports:
        conn.execute(
            """INSERT INTO discovered_document
               (url, host, source_id, link_text, found_on, media_hint, relevance)
               VALUES (?,?,?,?,?,?, 'district')
               ON CONFLICT(url) DO UPDATE SET
                   source_id=excluded.source_id,
                   link_text=excluded.link_text,
                   found_on=excluded.found_on,
                   media_hint=excluded.media_hint,
                   relevance='district'""",
            (report.url, urlsplit(report.url).hostname,
             repo.source_id(conn, report.source_slug), report.title,
             report.landing_page, report.media_hint),
        )


def _validation_error(report: PublicReport, content: bytes) -> str | None:
    if report.media_hint == "html":
        text = content.decode("utf-8", errors="replace")
        folded = text.casefold()
        missing = [
            marker for marker in report.expected_markers
            if marker.casefold() not in folded
        ]
        if missing:
            return f"unexpected report page; missing markers: {', '.join(missing)}"
        return None

    try:
        payload = json.loads(content)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        return f"invalid JSON response: {exc}"
    if not isinstance(payload, list):
        return "unexpected audit response; expected a JSON list"
    if report.category == "audit_coverage":
        if any(not isinstance(row, dict) for row in payload):
            return "unexpected audit response; rows must be objects"
        extra = set().union(*(set(row) for row in payload)) - _AUDIT_BLOCK_FIELDS
        if extra:
            return f"unexpected audit fields: {', '.join(sorted(extra))}"
        codes = {str(row.get("code")) for row in payload}
        missing = set(report.expected_codes) - codes
        if missing:
            return f"audit response missing block codes: {', '.join(sorted(missing))}"
    elif report.category == "audit_local_body_metadata":
        if not payload or any(not isinstance(row, dict) for row in payload):
            return "unexpected local-body metadata response"
        extra = set().union(*(set(row) for row in payload)) - _AUDIT_BODY_FIELDS
        if extra:
            return f"unexpected local-body metadata fields: {', '.join(sorted(extra))}"
    return None


def _selected(
    reports: Sequence[PublicReport], *, sources: Collection[str] | None,
    categories: Collection[str] | None, years: Collection[str] | None,
) -> tuple[PublicReport, ...]:
    wanted_sources = set(sources or ())
    wanted_categories = set(categories or ())
    wanted_years = set(years or ())
    known_sources = {report.source_slug for report in reports}
    known_categories = {report.category for report in reports}
    known_years = {report.financial_year for report in reports if report.financial_year}
    unknown = {
        "sources": wanted_sources - known_sources,
        "categories": wanted_categories - known_categories,
        "years": wanted_years - known_years,
    }
    invalid = {name: sorted(values) for name, values in unknown.items() if values}
    if invalid:
        raise ValueError(f"unknown manifest selectors: {invalid}")
    return tuple(
        report for report in reports
        if (not wanted_sources or report.source_slug in wanted_sources)
        and (not wanted_categories or report.category in wanted_categories)
        and (not wanted_years or report.financial_year in wanted_years)
    )


def collect(
    conn: sqlite3.Connection,
    fetcher: Fetcher,
    *,
    limit: int = 20,
    sources: Collection[str] | None = None,
    categories: Collection[str] | None = None,
    years: Collection[str] | None = None,
    reports: Sequence[PublicReport] = PUBLIC_REPORTS,
) -> dict[str, object]:
    """Snapshot at most ``limit`` allowlisted aggregate reports and resume."""
    if limit < 0:
        raise ValueError("limit must be non-negative")
    validate_manifest(reports)
    selected = _selected(reports, sources=sources, categories=categories, years=years)
    _register(conn, selected)

    rows = {
        row["url"]: row
        for row in conn.execute(
            "SELECT url, fetch_status, snapshot_id FROM discovered_document"
        )
        if row["url"] in {report.url for report in selected}
    }
    pending = [
        report for report in selected
        if (rows[report.url]["fetch_status"] in ("PENDING", "FAILED")
            or rows[report.url]["snapshot_id"] is None)
        and rows[report.url]["fetch_status"] != "SKIPPED"
    ]
    stats: dict[str, object] = {
        "manifest": len(reports),
        "selected": len(selected),
        "already_available": sum(
            rows[r.url]["fetch_status"] == "FETCHED"
            and rows[r.url]["snapshot_id"] is not None
            for r in selected
        ),
        "attempted": 0,
        "fetched": 0,
        "unchanged": 0,
        "unavailable": 0,
        "failed": 0,
        "blocked": sum(rows[r.url]["fetch_status"] == "SKIPPED" for r in selected),
        "bytes": 0,
        "errors": [],
        "explicit_exclusions": list(EXPLICIT_EXCLUSIONS),
    }

    for report in pending[:limit]:
        stats["attempted"] = int(stats["attempted"]) + 1
        try:
            result = fetcher.get(report.url, source_slug=report.source_slug)
            if result.snapshot_id is None:
                raise RuntimeError("Fetcher returned no source snapshot")
        except RobotsDisallowed as exc:
            conn.execute(
                """UPDATE discovered_document
                   SET fetch_status='SKIPPED', fetch_error=? WHERE url=?""",
                (f"blocked by robots policy: {exc}", report.url),
            )
            stats["blocked"] = int(stats["blocked"]) + 1
            continue
        except httpx.HTTPStatusError as exc:
            error = f"unavailable: HTTP {exc.response.status_code}"
            conn.execute(
                """UPDATE discovered_document
                   SET fetch_status='FAILED', fetch_error=? WHERE url=?""",
                (error, report.url),
            )
            stats["unavailable"] = int(stats["unavailable"]) + 1
            stats["errors"] = list(stats["errors"]) + [
                {"key": report.key, "url": report.url, "error": error}
            ]
            continue
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
            conn.execute(
                """UPDATE discovered_document
                   SET fetch_status='FAILED', fetch_error=? WHERE url=?""",
                (error, report.url),
            )
            stats["failed"] = int(stats["failed"]) + 1
            stats["errors"] = list(stats["errors"]) + [
                {"key": report.key, "url": report.url, "error": error}
            ]
            continue

        validation_error = _validation_error(report, result.content)
        if validation_error:
            conn.execute(
                """UPDATE discovered_document
                   SET fetch_status='FAILED', snapshot_id=?, byte_size=?, fetch_error=?
                   WHERE url=?""",
                (result.snapshot_id, len(result.content), validation_error, report.url),
            )
            stats["unavailable"] = int(stats["unavailable"]) + 1
            stats["errors"] = list(stats["errors"]) + [
                {"key": report.key, "url": report.url,
                 "error": validation_error}
            ]
            continue

        conn.execute(
            """UPDATE discovered_document
               SET fetch_status='FETCHED', snapshot_id=?, byte_size=?, fetch_error=NULL
               WHERE url=?""",
            (result.snapshot_id, len(result.content), report.url),
        )
        stats["fetched"] = int(stats["fetched"]) + 1
        stats["bytes"] = int(stats["bytes"]) + len(result.content)
        if result.from_cache:
            stats["unchanged"] = int(stats["unchanged"]) + 1

    stats["remaining"] = conn.execute(
        """SELECT count(*) c FROM discovered_document
           WHERE url IN (%s) AND fetch_status != 'SKIPPED'
             AND (fetch_status IN ('PENDING','FAILED') OR snapshot_id IS NULL)"""
        % ",".join("?" for _ in selected),
        tuple(report.url for report in selected),
    ).fetchone()["c"] if selected else 0
    return stats
