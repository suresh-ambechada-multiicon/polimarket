"""data.gov.in OGD API client.

Two constraints from the spec that shape this module:
  * there is NO resource search API -- the catalogue is synced once and
    resource ids are stored locally, then called by id;
  * LGD block/panchayat resources return obsolete data -- use the LGD site
    for those, not this API.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from typing import Any

from polimarket.config import settings
from polimarket.db import repo
from polimarket.fetch import Fetcher

SOURCE_SLUG = "ogd_api"
BASE = "https://api.data.gov.in/resource"
PAGE_SIZE = 100


def register(conn: sqlite3.Connection) -> int:
    return repo.register_source(
        conn,
        slug=SOURCE_SLUG,
        name="Open Government Data Platform India API",
        url=BASE,
        tier=1,
        access_method="REST_API",
        licence="GODL-India",
        redistributable=1,
        attribution_required=1,
        attribution_text="Source: data.gov.in, Government of India (GODL-India)",
        stale_after_days=90,
        known_gaps="No resource search API. LGD block/panchayat resources are obsolete.",
    )


def fetch_resource(
    fetcher: Fetcher,
    resource_id: str,
    *,
    filters: dict[str, Any] | None = None,
    fields: list[str] | None = None,
    limit: int = PAGE_SIZE,
    max_records: int | None = None,
) -> Iterator[dict[str, Any]]:
    """Page through one resource id. Yields raw records; snapshots each page."""
    if not settings.open_data_api_key:
        raise RuntimeError("OPEN_DATA_API_KEY is not set")

    offset = 0
    seen = 0
    while True:
        params: dict[str, Any] = {
            "api-key": settings.open_data_api_key,
            "format": "json",
            "offset": offset,
            "limit": limit,
        }
        if fields:
            params["fields"] = ",".join(fields)
        for key, value in (filters or {}).items():
            params[f"filters[{key}]"] = value

        result = fetcher.get(f"{BASE}/{resource_id}", source_slug=SOURCE_SLUG, params=params)
        payload = json.loads(result.text())
        records = payload.get("records") or []
        if not records:
            return

        for record in records:
            yield record
            seen += 1
            if max_records is not None and seen >= max_records:
                return

        total = int(payload.get("total") or 0)
        offset += len(records)
        if offset >= total or len(records) < limit:
            return


# ------------------------------------------------------------------- catalogue

LISTS = "https://api.data.gov.in/lists"


def sync_catalogue(
    conn: sqlite3.Connection,
    fetcher: Fetcher,
    *,
    page_size: int = 500,
    max_pages: int | None = None,
    start_offset: int = 0,
) -> dict[str, int]:
    """Page /lists into ogd_resource, storing each record as verbatim JSON.

    No field coercion: live records type org/org_type/sector inconsistently, and
    the useful columns are cheaper to project later with json_extract than to
    guess at now. Resumable via start_offset -- a full sync is ~570 pages.

    Do not pass filters[] to /lists; the server-side filter on that endpoint
    times out.
    """
    if not settings.open_data_api_key:
        raise RuntimeError("OPEN_DATA_API_KEY is not set")

    offset = start_offset
    pages = 0
    stored = 0
    skipped = 0
    total = 0

    while True:
        params = {
            "api-key": settings.open_data_api_key,
            "format": "json",
            "limit": page_size,
            "offset": offset,
        }
        # Catalogue pages are ~1.3 MB each and ~570 pages deep; blobbing them
        # would cost ~450 MB for an index no fact is ever sourced from.
        result = fetcher.get(LISTS, source_slug=SOURCE_SLUG, params=params, snapshot=False)
        payload = json.loads(result.text())
        total = int(payload.get("total") or total)
        records = payload.get("records") or []
        if not records:
            break

        rows = []
        for rec in records:
            index_name = rec.get("index_name")
            if not index_name:
                skipped += 1
                continue
            rows.append((
                index_name,
                rec.get("title"),
                rec.get("desc"),
                json.dumps(rec, ensure_ascii=False, sort_keys=True),
            ))

        if rows:
            conn.executemany(
                """INSERT INTO ogd_resource (index_name, title, description, raw, synced_at)
                   VALUES (?,?,?,?,datetime('now'))
                   ON CONFLICT(index_name) DO UPDATE SET
                       title=excluded.title, description=excluded.description,
                       raw=excluded.raw, synced_at=excluded.synced_at""",
                rows,
            )
            stored += len(rows)

        offset += len(records)
        pages += 1
        if offset >= total or (max_pages is not None and pages >= max_pages):
            break

    conn.execute("INSERT INTO ogd_resource_fts(ogd_resource_fts) VALUES('rebuild')")
    return {"pages": pages, "stored": stored, "skipped": skipped,
            "catalogue_total": total, "offset": offset}


def search_catalogue(conn: sqlite3.Connection, query: str, limit: int = 20) -> list[sqlite3.Row]:
    """Local full-text search over the synced catalogue, raw record included."""
    return conn.execute(
        """SELECT r.index_name, r.title, r.description, r.raw,
                  json_extract(r.raw, '$.active') AS active,
                  json_extract(r.raw, '$.updated') AS updated_ts
           FROM ogd_resource_fts f JOIN ogd_resource r ON r.index_name = f.index_name
           WHERE ogd_resource_fts MATCH ? ORDER BY bm25(ogd_resource_fts) LIMIT ?""",
        (query, limit),
    ).fetchall()
