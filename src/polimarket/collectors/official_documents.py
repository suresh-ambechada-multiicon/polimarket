"""Bounded raw capture of the highest-value official district documents.

Discovery finds thousands of links, but these records are the small, explicit
must-have set for Devbhumi Dwarka.  This collector only captures source bytes;
interpretation belongs in later, document-specific parsers.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from urllib.parse import unquote, urlsplit

from polimarket.db import repo
from polimarket.fetch import Fetcher
from polimarket.robots import RobotsDisallowed


@dataclass(frozen=True, slots=True)
class OfficialDocument:
    title: str
    category: str
    source_slug: str
    url: str
    landing_page: str
    relevance: str = "district"


_DP = "https://devbhumidwarkadp.gujarat.gov.in"
_DP_PUBLICATIONS = f"{_DP}/gu/Publication"
_SEC = "https://sec.gujarat.gov.in"
_CAG = "https://cag.gov.in"


def _dp(title: str, category: str, filename: str) -> OfficialDocument:
    return OfficialDocument(
        title, category, "district_panchayat",
        f"{_DP}/devbhoomidwarka/documents/{filename}", _DP_PUBLICATIONS,
    )


def _sec(
    title: str, category: str, path: str, landing_page: str, relevance: str = "state"
) -> OfficialDocument:
    return OfficialDocument(
        title, category, "gujarat_sec", f"{_SEC}/{path}",
        f"{_SEC}/{landing_page}", relevance,
    )


def _cag(title: str, path: str, relevance: str = "state") -> OfficialDocument:
    return OfficialDocument(
        title, "state_audit", "cag", f"{_CAG}/{path}",
        f"{_CAG}/en/audit-report?gt=49&state%5B0%5D=71", relevance,
    )


# URLs are copied from their official publication/index pages.  Deliberately
# absent: electoral rolls, MyNeta, gated sources, and cdn.s3waas.gov.in (whose
# robots.txt disallows all crawlers).
OFFICIAL_DOCUMENTS: tuple[OfficialDocument, ...] = (
    _dp("Devbhumi Dwarka District Panchayat budget 2026-27", "district_budget",
        "bajet-2026-27.pdf"),
    _dp("Devbhumi Dwarka District Panchayat budget 2022-23", "district_budget",
        "budget 2023.pdf"),
    _dp("Devbhumi Dwarka District Panchayat budget 2021-22", "district_budget",
        "devbhumi-dwarka-andajpatra-2021-21.pdf"),
    _dp("District statistical profile 2024-25", "district_statistics",
        "Jilla-Aakdakiy-rooprekha-2024-25.pdf"),
    _dp("District statistical profile 2023-24", "district_statistics",
        "Aakdakiya-roprekha 2023-24.pdf"),
    _dp("District statistical profile 2022-23", "district_statistics",
        "AkdakiyaRuprekha-2023.pdf"),
    _dp("District statistical profile 2021-22", "district_statistics",
        "Statical ruprekha 2021-22.pdf"),
    _dp("District statistical profile 2020-21", "district_statistics",
        "ankdakiya-ruprekha 2020-21.pdf"),
    _dp("District socioeconomic review 2024-25", "district_socioeconomic",
        "Samjik-Aathik-Samiksha-2024-25.pdf"),
    _dp("District socioeconomic review 2023-24", "district_socioeconomic",
        "saamajik aarthik-samixaa-2023-24.pdf"),
    _dp("District socioeconomic review 2022-23", "district_socioeconomic",
        "SocilaArthikSamixa-2023.pdf"),
    _dp("District socioeconomic review 2021-22", "district_socioeconomic",
        "Social welfare 2021-22.pdf"),
    _dp("District socioeconomic review 2020-21", "district_socioeconomic",
        "samajik-arthik-samiksha 2020-21.pdf"),
    _dp("District annual administrative report 2024-25", "district_annual_report",
        "AR-2024-25.pdf"),
    _dp("District annual administrative report 2023-24", "district_annual_report",
        "varshik-vahivati-23-24.pdf"),
    _dp("District annual administrative report 2022-23", "district_annual_report",
        "Annual-Report-2022-23.pdf"),
    _dp("District annual administrative report 2021-22", "district_annual_report",
        "Annual-Report-2021-22.pdf"),
    _dp("District annual administrative report 2020-21", "district_annual_report",
        "Annual-Report-2020-21.pdf"),
    _dp("District annual administrative report 2019-20", "district_annual_report",
        "annual-book 2019-20.pdf"),
    OfficialDocument(
        "15th Finance Commission grants to Panchayati Raj institutions (2025)",
        "district_finance_order", "district_panchayat",
        f"{_DP}/devbhoomidwarka/documents/panchayati-raj-2025.pdf",
        f"{_DP}/gu/Finance-Commission",
    ),
    OfficialDocument(
        "15th Finance Commission works-guideline amendment (2025)",
        "district_finance_order", "district_panchayat",
        f"{_DP}/devbhoomidwarka/documents/margdarshika-2025.pdf",
        f"{_DP}/gu/Finance-Commission",
    ),
    _sec("Okha Nagarpalika 2026 seat-reservation rotation order",
         "local_delimitation", "Portal/News/2566_1_20260728145308.pdf", "",
         "district"),
    _sec("Devbhumi Dwarka District Panchayat election results 2015",
         "local_election_result", "images/pdf/Devbhumidwarka-DP-2015.pdf",
         "district-panchayat-2015.htm", "district"),
    _sec("Devbhumi Dwarka Taluka Panchayat election results 2015",
         "local_election_result", "images/Devbhumi-dwarka-TPS-2015.pdf",
         "taluka-panchayat-2015.htm", "district"),
    _sec("Khambhaliya Nagarpalika election results 2015", "local_election_result",
         "images/Khambhaliya-Np.pdf", "nagarpalika-2015.htm", "district"),
    _sec("Nagarpalika final delimitation and reservation orders",
         "local_delimitation", "Portal/News/239_1_nagarpalika.pdf",
         "delimitation-rotation.htm"),
    _sec("District and Taluka Panchayat final delimitation and reservation orders",
         "local_delimitation", "Portal/News/237_1_taluka-jilla.pdf",
         "delimitation-rotation.htm"),
    _sec("District Panchayat divisions and reserved seats, election 2026",
         "local_reservation", "images/pdf/district-panchayat-2026.pdf",
         "imp-list-sc-st-obc.htm"),
    _sec("Taluka Panchayat divisions and reserved seats, election 2026",
         "local_reservation", "images/pdf/taluka-panchayat-election-2026.pdf",
         "imp-list-sc-st-obc.htm"),
    _sec("Nagarpalika general-election programme 2026", "local_election_programme",
         "Images/pdf/nagarpalika-election-2026.pdf", "election-results.htm", "district"),
    _sec("Nagarpalika general-election programme 2021", "local_election_programme",
         "Images/pdf/81-NP-feb-2021.pdf", "election-results.htm", "district"),
    _sec("SEC annual report 2021", "sec_statistics",
         "images/pdf/Annual-Report-full-2021.pdf", "annual-report-2021.htm"),
    _sec("SEC statistical report 2017-18", "sec_statistics",
         "images/Stat-Rep-sec-2017-18.pdf", "statistics-report-2017-18.htm"),
    _sec("SEC statistical report 2014-16", "sec_statistics",
         "images/Annual-Report-201416.pdf", "statistics-report-2014-16.htm"),
    _sec("SEC statistical report 2012-13", "sec_statistics",
         "images/Annual-Report-2013.pdf", "statistics-report-2012-13.htm"),
    _sec("SEC statistical report 2009-11", "sec_statistics",
         "images/sr-full-version.pdf", "statistics-report-2009-11.htm"),
    _sec("SEC statistical report 2007-08", "sec_statistics",
         "images/pdf/stc_report/07-08/2007-08_full.pdf", "statistics-report-2007-8.htm"),
    _sec("SEC statistical report 2004-06", "sec_statistics",
         "images/pdf/stc_report/04-06/2004-06_full.pdf", "statistics-report-2004-6.htm"),
    _cag("Gujarat State Finances Audit Report 2024-25",
         "webroot/uploads/download_audit_report/2026/English-SFAR-2024-25-069c50935ce13c9.55626515.pdf"),
    _cag("Gujarat State Finances Audit Report 2023-24",
         "webroot/uploads/download_audit_report/2025/Report-No.-1-of-2025-English-SFAR-2023-24-068c11ca17d08b3.79273636.pdf"),
    _cag("Gujarat Compliance Audit (Civil), Report 1 of 2026",
         "uploads/download_audit_report/2026/Report-No.-01-of-2026-06a69c0ff37dc99.02587918.pdf"),
    _cag("Gujarat Compliance Audit (Civil), Report 4 of 2025",
         "uploads/download_audit_report/2025/CA-REPORT-no.-4-of-2025-eng-069ce3987c52967.95148291.pdf"),
    _cag("Gujarat performance audit: conservation and management of coastal ecosystems",
         "uploads/icisa_it_reports/Report-No-03-of-2022-Government-of-Gujarat-06424091181f321-44104556-1-0664c5d259ca9e5-06479771.pdf",
         "district"),
    _cag("Gujarat performance audit: air-pollution control",
         "uploads/icisa_it_reports/Performance-Audit-of-Air-Pollution-Control-by-GoG-Report-No-02-of-2022-0632d8a52067c30-27727299-0664c5f19bab841-29782211.pdf",
         "district"),
    _cag("Gujarat audit of Integrated Child Development Services",
         "webroot/uploads/download_audit_report/2024/ICDS-English-067f8acbab26593.09812951.pdf"),
    _cag("Gujarat audit of Public Health Infrastructure and Management",
         "webroot/uploads/download_audit_report/2024/AG-Report-PHIMS-Eng-067f8b204b96f61.37967228.pdf"),
    _cag("Gujarat audit of National Social Assistance Programme",
         "webroot/uploads/download_audit_report/2024/AG-Report-NSAP-Eng-067f8b2d369c876.27877078.pdf"),
)


ALLOWED_HOST_SOURCES = {
    "devbhumidwarkadp.gujarat.gov.in": "district_panchayat",
    "sec.gujarat.gov.in": "gujarat_sec",
    "cag.gov.in": "cag",
}


def validate_manifest(documents: Sequence[OfficialDocument] = OFFICIAL_DOCUMENTS) -> None:
    """Fail closed if a future edit adds a non-official or mismatched URL."""
    urls: set[str] = set()
    for doc in documents:
        parts = urlsplit(doc.url)
        expected_source = ALLOWED_HOST_SOURCES.get(parts.hostname or "")
        if parts.scheme != "https" or expected_source != doc.source_slug:
            raise ValueError(f"non-allowlisted official document: {doc.url}")
        if doc.url in urls:
            raise ValueError(f"duplicate official document URL: {doc.url}")
        urls.add(doc.url)


def _snapshot_for(conn: sqlite3.Connection, doc: OfficialDocument) -> int | None:
    """Recognise snapshots made before this manifest, including encoded spaces."""
    source_id = repo.source_id(conn, doc.source_slug)
    wanted = unquote(doc.url)
    for row in conn.execute(
        "SELECT id, url FROM source_snapshot WHERE source_id=? ORDER BY id DESC",
        (source_id,),
    ):
        if unquote(row["url"]) == wanted:
            return int(row["id"])
    return None


def _register(conn: sqlite3.Connection, documents: Sequence[OfficialDocument]) -> None:
    """Put manifest entries in the shared document inventory without resetting progress."""
    for doc in documents:
        conn.execute(
            """INSERT INTO discovered_document
               (url, host, source_id, link_text, found_on, media_hint, relevance)
               VALUES (?,?,?,?,?,'pdf',?)
               ON CONFLICT(url) DO UPDATE SET
                   source_id=excluded.source_id,
                   link_text=COALESCE(NULLIF(discovered_document.link_text,''),
                                      excluded.link_text),
                   found_on=COALESCE(discovered_document.found_on, excluded.found_on),
                   media_hint='pdf', relevance=excluded.relevance""",
            (doc.url, urlsplit(doc.url).hostname, repo.source_id(conn, doc.source_slug),
             doc.title, doc.landing_page or f"{_SEC}/", doc.relevance),
        )
        snapshot_id = _snapshot_for(conn, doc)
        if snapshot_id is not None:
            conn.execute(
                """UPDATE discovered_document
                   SET fetch_status='FETCHED', snapshot_id=?, fetch_error=NULL
                   WHERE url=?""",
                (snapshot_id, doc.url),
            )


def collect(
    conn: sqlite3.Connection,
    fetcher: Fetcher,
    *,
    limit: int = 10,
    categories: Collection[str] | None = None,
    documents: Sequence[OfficialDocument] = OFFICIAL_DOCUMENTS,
) -> dict[str, object]:
    """Snapshot at most ``limit`` missing documents and resume from DB state.

    Failed documents stay retryable.  A robots rejection is permanently marked
    SKIPPED; the shared :class:`Fetcher` performs that check before HTTP access.
    """
    if limit < 0:
        raise ValueError("limit must be non-negative")
    validate_manifest(documents)
    wanted_categories = set(categories or ())
    available_categories = {doc.category for doc in documents}
    unknown = wanted_categories - available_categories
    if unknown:
        raise ValueError(f"unknown categories: {sorted(unknown)}")
    selected = tuple(
        doc for doc in documents
        if not wanted_categories or doc.category in wanted_categories
    )
    _register(conn, selected)

    rows = {
        row["url"]: row
        for row in conn.execute(
            "SELECT url, fetch_status, snapshot_id FROM discovered_document"
        )
        if row["url"] in {doc.url for doc in selected}
    }
    pending = [
        doc for doc in selected
        if rows[doc.url]["fetch_status"] in ("PENDING", "FAILED")
        or rows[doc.url]["snapshot_id"] is None
    ]
    # A prior robots/max-size decision is not silently undone here.
    pending = [doc for doc in pending if rows[doc.url]["fetch_status"] != "SKIPPED"]

    stats: dict[str, object] = {
        "manifest": len(selected),
        "already_available": sum(
            rows[d.url]["fetch_status"] == "FETCHED"
            and rows[d.url]["snapshot_id"] is not None
            for d in selected
        ),
        "attempted": 0,
        "fetched": 0,
        "unchanged": 0,
        "failed": 0,
        "skipped": sum(rows[d.url]["fetch_status"] == "SKIPPED" for d in selected),
        "bytes": 0,
        "errors": [],
    }
    for doc in pending[:limit]:
        stats["attempted"] = int(stats["attempted"]) + 1
        try:
            result = fetcher.get(doc.url, source_slug=doc.source_slug)
            if result.snapshot_id is None:
                raise RuntimeError("Fetcher returned no source snapshot")
        except RobotsDisallowed as exc:
            conn.execute(
                """UPDATE discovered_document SET fetch_status='SKIPPED', fetch_error=?
                   WHERE url=?""", (str(exc), doc.url),
            )
            stats["skipped"] = int(stats["skipped"]) + 1
            continue
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
            conn.execute(
                """UPDATE discovered_document SET fetch_status='FAILED', fetch_error=?
                   WHERE url=?""", (error, doc.url),
            )
            stats["failed"] = int(stats["failed"]) + 1
            stats["errors"] = list(stats["errors"]) + [
                {"title": doc.title, "url": doc.url, "error": error}
            ]
            continue

        conn.execute(
            """UPDATE discovered_document
               SET fetch_status='FETCHED', snapshot_id=?, byte_size=?, fetch_error=NULL
               WHERE url=?""",
            (result.snapshot_id, len(result.content), doc.url),
        )
        stats["fetched"] = int(stats["fetched"]) + 1
        stats["bytes"] = int(stats["bytes"]) + len(result.content)
        if result.from_cache:
            stats["unchanged"] = int(stats["unchanged"]) + 1

    stats["remaining"] = sum(
        (row["fetch_status"] in ("PENDING", "FAILED") or row["snapshot_id"] is None)
        and row["fetch_status"] != "SKIPPED"
        for doc in selected
        if (row := conn.execute(
            """SELECT fetch_status, snapshot_id FROM discovered_document WHERE url=?""",
            (doc.url,),
        ).fetchone()) is not None
    )
    return stats
