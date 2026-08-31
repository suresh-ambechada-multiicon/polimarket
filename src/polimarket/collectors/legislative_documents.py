"""Bounded capture of district legislators' reusable legislative records.

PRS publishes the member pages below under CC BY 4.0, so their raw HTML may be
snapshotted with attribution.  Digital Sansad, Parliament Digital Library, and
NeVA have narrower reuse terms.  Their public pages are kept as URL references
only: this module does not mirror them, call private APIs, log in, or traverse
from them.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import Literal, Sequence
from urllib.parse import urlsplit

from polimarket.db import repo
from polimarket.fetch import Fetcher
from polimarket.robots import RobotsDisallowed

CapturePolicy = Literal["CC_BY_4_SNAPSHOT", "REFERENCE_ONLY"]


@dataclass(frozen=True, slots=True)
class LegislativeDocument:
    title: str
    person: str
    seat: str
    term: str
    source_slug: str
    url: str
    found_on: str
    policy: CapturePolicy
    coverage_from: str | None = None


_PRS_MP = "https://prsindia.org/mptrack"
_PRS_MLA = "https://prsindia.org/mlatrack"
_SANSAD = "https://sansad.in"
_EPARLIB = "https://eparlib.sansad.in"
_NEVA = "https://gujarat.neva.gov.in"

# PRS pages explicitly display the Creative Commons Attribution 4.0 notice.
# Historical MP terms and Manek's preceding Assembly term are included because
# the URL is term-specific and the district's career spine crosses those terms.
PRS_DOCUMENTS: tuple[LegislativeDocument, ...] = (
    LegislativeDocument(
        "Poonamben Hematbhai Maadam — 18th Lok Sabha activity",
        "Poonamben Hematbhai Maadam", "PC 12 Jamnagar", "18th Lok Sabha",
        "prs", f"{_PRS_MP}/18-lok-sabha/poonamben-hematbhai-maadam",
        _PRS_MP, "CC_BY_4_SNAPSHOT", "2024-06-24",
    ),
    LegislativeDocument(
        "Poonamben Hematbhai Maadam — 17th Lok Sabha activity",
        "Poonamben Hematbhai Maadam", "PC 12 Jamnagar", "17th Lok Sabha",
        "prs", f"{_PRS_MP}/17-lok-sabha/poonamben-hematbhai-maadam",
        _PRS_MP, "CC_BY_4_SNAPSHOT", "2019-06-01",
    ),
    LegislativeDocument(
        "Poonamben Hematbhai Maadam — 16th Lok Sabha activity",
        "Poonamben Hematbhai Maadam", "PC 12 Jamnagar", "16th Lok Sabha",
        "prs", f"{_PRS_MP}/16-lok-sabha/poonambenhematbhaimaadam",
        _PRS_MP, "CC_BY_4_SNAPSHOT", "2014-06-01",
    ),
    LegislativeDocument(
        "Mulubhai Hardasbhai Bera Ayar — 15th Gujarat Assembly activity",
        "Mulubhai Hardasbhai Bera Ayar", "AC 81 Khambhalia",
        "15th Gujarat Assembly", "prs",
        f"{_PRS_MLA}/mulubhai-hardasbhai-bera-ayar", _PRS_MLA,
        "CC_BY_4_SNAPSHOT", "2022-12-08",
    ),
    LegislativeDocument(
        "Pabubha Virambha Manek — 15th Gujarat Assembly activity",
        "Pabubha Virambha Manek", "AC 82 Dwarka", "15th Gujarat Assembly",
        "prs", f"{_PRS_MLA}/pabubha-virambha-manek-1", _PRS_MLA,
        "CC_BY_4_SNAPSHOT", "2022-12-08",
    ),
    LegislativeDocument(
        "Pabubha Virambha Manek — 14th Gujarat Assembly activity",
        "Pabubha Virambha Manek", "AC 82 Dwarka", "14th Gujarat Assembly",
        "prs", f"{_PRS_MLA}/pabubha-virambha-manek", _PRS_MLA,
        "CC_BY_4_SNAPSHOT", "2018-02-19",
    ),
)

# These are high-value research entry points, not a mirror manifest.  Digital
# Sansad disallows reproduction without permission; PDL limits reproduction of
# debates; NeVA's copyright policy requires permission.  Stable member URLs are
# retained so an analyst can cite the primary record and request permission.
RESEARCH_REFERENCES: tuple[LegislativeDocument, ...] = (
    LegislativeDocument(
        "Digital Sansad member record — Poonamben Hematbhai Maadam",
        "Poonamben Hematbhai Maadam", "PC 12 Jamnagar", "16th–18th Lok Sabha",
        "sansad", f"{_SANSAD}/ls/members?mpsno=4268",
        f"{_SANSAD}/ls/members", "REFERENCE_ONLY", "2014-05-18",
    ),
    LegislativeDocument(
        "Digital Sansad questions and answers research index",
        "Poonamben Hematbhai Maadam", "PC 12 Jamnagar", "16th–18th Lok Sabha",
        "sansad", f"{_SANSAD}/ls/questions/questions-and-answers",
        f"{_SANSAD}/ls", "REFERENCE_ONLY", "2014-05-18",
    ),
    LegislativeDocument(
        "Parliament Digital Library questions and answers collection",
        "Poonamben Hematbhai Maadam", "PC 12 Jamnagar", "16th–18th Lok Sabha",
        "sansad", f"{_EPARLIB}/handle/123456789/9",
        f"{_EPARLIB}/handle/123456789/8", "REFERENCE_ONLY", "2014-05-18",
    ),
    LegislativeDocument(
        "Gujarat NeVA member record — Mulubhai Hardasbhai Bera",
        "Mulubhai Hardasbhai Bera", "AC 81 Khambhaliya",
        "15th Gujarat Assembly", "neva_gujarat",
        f"{_NEVA}/Member/Details/289?AssemblyID=15",
        f"{_NEVA}/ContactDirectory/MenuContactDirec", "REFERENCE_ONLY",
        "2023-09-13",
    ),
    LegislativeDocument(
        "Gujarat NeVA member record — Pabubha Virambha Manek",
        "Pabubha Virambha Manek", "AC 82 Dwarka", "15th Gujarat Assembly",
        "neva_gujarat", f"{_NEVA}/Member/Details/104?AssemblyID=15",
        f"{_NEVA}/ContactDirectory/MenuContactDirec", "REFERENCE_ONLY",
        "2023-09-13",
    ),
    LegislativeDocument(
        "Gujarat NeVA public questions index (September 2023 onward)",
        "Mulubhai Bera; Pabubha Virambha Manek", "AC 81; AC 82",
        "15th Gujarat Assembly", "neva_gujarat", f"{_NEVA}/Questions",
        f"{_NEVA}/Home/Index", "REFERENCE_ONLY", "2023-09-13",
    ),
)

LEGISLATIVE_DOCUMENTS = PRS_DOCUMENTS + RESEARCH_REFERENCES

_HOST_SOURCES = {
    "prsindia.org": "prs",
    "sansad.in": "sansad",
    "eparlib.sansad.in": "sansad",
    "gujarat.neva.gov.in": "neva_gujarat",
}

_REFERENCE_REASON = {
    "sansad": "reference only: Parliament reuse requires permission outside private research",
    "neva_gujarat": "reference only: NeVA copyright policy requires permission to reproduce",
}


def validate_manifest(
    documents: Sequence[LegislativeDocument] = LEGISLATIVE_DOCUMENTS,
) -> None:
    """Fail closed on non-public hosts, duplicate URLs, or policy drift."""
    urls: set[str] = set()
    for doc in documents:
        parts = urlsplit(doc.url)
        if parts.scheme != "https" or _HOST_SOURCES.get(parts.hostname or "") != doc.source_slug:
            raise ValueError(f"non-allowlisted legislative URL: {doc.url}")
        if doc.url in urls:
            raise ValueError(f"duplicate legislative URL: {doc.url}")
        urls.add(doc.url)
        if doc.policy == "CC_BY_4_SNAPSHOT" and doc.source_slug != "prs":
            raise ValueError(f"only PRS is approved for reusable snapshots: {doc.url}")
        if doc.policy == "REFERENCE_ONLY" and doc.source_slug == "prs":
            raise ValueError(f"PRS CC BY page incorrectly marked reference-only: {doc.url}")
        if "login" in parts.path.lower() or parts.hostname == "cms.neva.gov.in":
            raise ValueError(f"authenticated route is out of scope: {doc.url}")


def _snapshot_for(conn: sqlite3.Connection, doc: LegislativeDocument) -> int | None:
    row = conn.execute(
        """SELECT id FROM source_snapshot
           WHERE source_id=? AND url=? ORDER BY id DESC LIMIT 1""",
        (repo.source_id(conn, doc.source_slug), doc.url),
    ).fetchone()
    return None if row is None else int(row["id"])


def _register(conn: sqlite3.Connection, documents: Sequence[LegislativeDocument]) -> None:
    for doc in documents:
        snapshot_id = _snapshot_for(conn, doc)
        reference_reason = _REFERENCE_REASON.get(doc.source_slug)
        status = "FETCHED" if snapshot_id is not None else (
            "SKIPPED" if doc.policy == "REFERENCE_ONLY" else "PENDING"
        )
        conn.execute(
            """INSERT INTO discovered_document
               (url, host, source_id, link_text, found_on, media_hint, relevance,
                snapshot_id, fetch_status, fetch_error)
               VALUES (?,?,?,?,?,'html','district',?,?,?)
               ON CONFLICT(url) DO UPDATE SET
                   host=excluded.host,
                   source_id=excluded.source_id,
                   link_text=excluded.link_text,
                   found_on=excluded.found_on,
                   media_hint='html',
                   relevance='district',
                   snapshot_id=COALESCE(discovered_document.snapshot_id,
                                        excluded.snapshot_id),
                   fetch_status=CASE
                       WHEN COALESCE(discovered_document.snapshot_id,
                                     excluded.snapshot_id) IS NOT NULL THEN 'FETCHED'
                       WHEN excluded.fetch_status='SKIPPED' THEN 'SKIPPED'
                       ELSE discovered_document.fetch_status
                   END,
                   fetch_error=CASE
                       WHEN COALESCE(discovered_document.snapshot_id,
                                     excluded.snapshot_id) IS NOT NULL THEN NULL
                       WHEN excluded.fetch_status='SKIPPED' THEN excluded.fetch_error
                       ELSE discovered_document.fetch_error
                   END""",
            (doc.url, parts.hostname if (parts := urlsplit(doc.url)) else "",
             repo.source_id(conn, doc.source_slug), doc.title, doc.found_on,
             snapshot_id, status, reference_reason),
        )


def collect(
    conn: sqlite3.Connection,
    fetcher: Fetcher,
    *,
    limit: int = 3,
    documents: Sequence[LegislativeDocument] = LEGISLATIVE_DOCUMENTS,
) -> dict[str, object]:
    """Register every reference and snapshot at most ``limit`` reusable pages."""
    if limit < 0:
        raise ValueError("limit must be non-negative")
    validate_manifest(documents)
    _register(conn, documents)

    reusable = [doc for doc in documents if doc.policy == "CC_BY_4_SNAPSHOT"]
    rows = {
        row["url"]: row
        for row in conn.execute(
            """SELECT url, fetch_status, snapshot_id
               FROM discovered_document WHERE url IN ({})""".format(
                ",".join("?" for _ in documents)
            ),
            tuple(doc.url for doc in documents),
        )
    } if documents else {}
    pending = [
        doc for doc in reusable
        if rows[doc.url]["fetch_status"] in ("PENDING", "FAILED")
        or rows[doc.url]["snapshot_id"] is None
    ]
    pending = [doc for doc in pending if rows[doc.url]["fetch_status"] != "SKIPPED"]

    stats: dict[str, object] = {
        "manifest": len(documents),
        "reusable": len(reusable),
        "reference_only": len(documents) - len(reusable),
        "already_available": sum(
            rows[doc.url]["fetch_status"] == "FETCHED"
            and rows[doc.url]["snapshot_id"] is not None
            for doc in reusable
        ),
        "attempted": 0,
        "fetched": 0,
        "unchanged": 0,
        "failed": 0,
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
                """UPDATE discovered_document
                   SET fetch_status='SKIPPED', fetch_error=? WHERE url=?""",
                (str(exc), doc.url),
            )
            continue
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
            conn.execute(
                """UPDATE discovered_document
                   SET fetch_status='FAILED', fetch_error=? WHERE url=?""",
                (error, doc.url),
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
        for doc in reusable
        if (row := conn.execute(
            "SELECT fetch_status, snapshot_id FROM discovered_document WHERE url=?",
            (doc.url,),
        ).fetchone()) is not None
    )
    return stats
