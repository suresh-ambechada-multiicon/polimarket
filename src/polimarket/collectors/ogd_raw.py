"""Bounded raw OGD collection for Devbhumi Dwarka.

The catalogue is discovery metadata, not evidence.  This module selects active
API resources from that local catalogue and snapshots the API response pages
verbatim.  It deliberately does not insert or normalise any returned record.

Two kinds of resources are useful:

* resources whose title/description names the district (or one of its talukas);
* wider resources exposing a district field, queried with district spelling
  variants and, when possible, a Gujarat state filter.

Collection is bounded by resources, records, and page size.  ``next_cursor`` is
safe to pass back to a later run; it identifies either the last completed
catalogue row or the exact resource/filter/offset still in progress.
"""

from __future__ import annotations

import json
import re
import sqlite3
import uuid
from dataclasses import dataclass
from typing import Any, Mapping

from polimarket import config
from polimarket.collectors.ogd import BASE, SOURCE_SLUG
from polimarket.fetch import Fetcher

DEFAULT_PAGE_SIZE = 100
MAX_PAGE_SIZE = 1_000
DEFAULT_MAX_RESOURCES = 25
DEFAULT_MAX_RECORDS = 10_000

DISTRICT_ALIASES = (
    "Devbhumi Dwarka",
    "Devbhoomi Dwarka",
    "Dev Bhumi Dwarka",
    "Dev Bhoomi Dwarka",
)
LOCALITY_ALIASES = (
    "Bhanvad",
    "Kalyanpur",
    "Khambhalia",
    "Khambhaliya",
    "Jam Khambhalia",
    "Okhamandal",
    "Okha",
    "Dwarka",
)
ULB_CODES = ("251127", "251129", "251130", "251131", "251136", "253143")

# FTS narrows 285k catalogue rows before Python checks exact metadata and
# field structure.  ``district`` catches national/state-wide filterable APIs.
_FTS_QUERY = " OR ".join(
    f'"{term}"'
    for term in ("district", "devbhumi", "devbhoomi", *LOCALITY_ALIASES)
)
_NAMED_FTS_QUERY = " OR ".join(
    f'"{term}"' for term in (*DISTRICT_ALIASES, *LOCALITY_ALIASES)
)
_SPACE = re.compile(r"[^a-z0-9]+")


@dataclass(frozen=True)
class ResourcePlan:
    """One eligible catalogue resource and the API queries needed for it."""

    rowid: int
    resource_id: str
    title: str
    reason: str
    filters: tuple[dict[str, str], ...]


# Reviewed high-value resources are intentionally explicit and ordered.  They
# work without a catalogue sync and should be fetched before generic discovery.
CURATED_RESOURCES = (
    ResourcePlan(
        1, "37231365-78ba-44d5-ac22-3deec40b9197", "LGD districts",
        "curated_lgd_districts",
        ({"state_name_english": "Gujarat",
          "district_name_english": "Devbhumi Dwarka"},),
    ),
    ResourcePlan(
        2, "6be51a29-876a-403a-a6da-42fde795e751", "LGD sub-districts",
        "curated_lgd_subdistricts",
        ({"state_name_english": "Gujarat",
          "district_name_english": "Devbhumi Dwarka"},),
    ),
    ResourcePlan(
        3, "c967fe8f-69c4-42df-8afc-8a2c98057437", "LGD villages",
        "curated_lgd_villages",
        ({"stateNameEnglish": "Gujarat",
          "districtNameEnglish": "Devbhumi Dwarka"},),
    ),
    ResourcePlan(
        4, "1a6c26ed-d67c-40ea-aa20-d38d35f341a5", "LGD local bodies",
        "curated_lgd_local_bodies",
        tuple({"stateNameEnglish": "Gujarat", "localBodyCode": code}
              for code in ULB_CODES),
    ),
    ResourcePlan(
        5, "005e68a0-9354-423f-82f9-ae900bfdd52d",
        "Census 2011 Jamnagar village amenities",
        "curated_census_2011_jamnagar_village_amenities", ({},),
    ),
    ResourcePlan(
        6, "a4308330-6b4d-4e61-b108-46b1f47146e0",
        "Devbhoomi Dwarka rural sanitation",
        "curated_devbhoomi_dwarka_sanitation", ({},),
    ),
)


@dataclass(frozen=True)
class ResumeCursor:
    """Position immediately after a resource, or within one resource query."""

    rowid: int = 0
    query_index: int | None = None
    offset: int = 0

    def encode(self) -> str:
        if self.query_index is None:
            return f"after:{self.rowid}"
        return f"resource:{self.rowid}:{self.query_index}:{self.offset}"

    @classmethod
    def parse(cls, value: str | None) -> ResumeCursor:
        if not value:
            return cls()
        parts = value.split(":")
        try:
            if len(parts) == 2 and parts[0] == "after":
                cursor = cls(rowid=int(parts[1]))
            elif len(parts) == 4 and parts[0] == "resource":
                cursor = cls(rowid=int(parts[1]), query_index=int(parts[2]),
                             offset=int(parts[3]))
            else:
                raise ValueError
        except ValueError as exc:
            raise ValueError(
                "cursor must be 'after:ROWID' or 'resource:ROWID:QUERY:OFFSET'"
            ) from exc
        if cursor.rowid < 0 or cursor.offset < 0 or (
            cursor.query_index is not None and cursor.query_index < 0
        ):
            raise ValueError("cursor values must be non-negative")
        return cursor


def _normalise(value: object) -> str:
    return _SPACE.sub(" ", str(value or "").lower()).strip()


def _truthy(value: object) -> bool:
    return str(value).strip().lower() in {"1", "true", "yes"}


def _falsey(value: object) -> bool:
    return str(value).strip().lower() in {"0", "false", "no"}


def _field_id(raw: Mapping[str, Any], needle: str) -> str | None:
    fields = raw.get("field")
    if not isinstance(fields, list):
        return None
    for field in fields:
        if not isinstance(field, Mapping):
            continue
        field_id = field.get("id")
        searchable = _normalise(f"{field_id or ''} {field.get('name') or ''}")
        if needle in searchable.replace(" ", "") and field_id:
            return str(field_id)
    return None


def _api_eligible(resource_id: str, raw: Mapping[str, Any]) -> bool:
    """Reject retired, private, external-service, and non-resource entries."""
    if not _truthy(raw.get("active")):
        return False
    if raw.get("is_public") is not None and _falsey(raw.get("is_public")):
        return False
    if _truthy(raw.get("external_ws")):
        return False
    try:
        uuid.UUID(resource_id)
    except (ValueError, AttributeError):
        return False
    # Indexed API resources currently carry a target bucket.  External links,
    # catalog pages, and downloadable files do not.
    return isinstance(raw.get("target_bucket"), Mapping)


def _plan(row: sqlite3.Row) -> ResourcePlan | None:
    try:
        raw = json.loads(row["raw"])
    except (TypeError, json.JSONDecodeError):
        return None
    if not isinstance(raw, Mapping) or not _api_eligible(row["index_name"], raw):
        return None

    title = str(row["title"] or "")
    metadata = _normalise(f"{title} {row['description'] or ''}")
    district_phrases = tuple(_normalise(name) for name in DISTRICT_ALIASES)
    if any(name in metadata for name in district_phrases):
        return ResourcePlan(int(row["catalogue_rowid"]), row["index_name"], title,
                            "district_named", ({},))

    locality_phrases = tuple(_normalise(name) for name in LOCALITY_ALIASES)
    if "gujarat" in metadata and any(name in metadata for name in locality_phrases):
        return ResourcePlan(int(row["catalogue_rowid"]), row["index_name"], title,
                            "district_locality_named", ({},))

    district_field = _field_id(raw, "district")
    if not district_field:
        return None
    state_field = _field_id(raw, "state")
    filters = []
    for district in DISTRICT_ALIASES:
        query = {district_field: district}
        if state_field:
            query[state_field] = "Gujarat"
        filters.append(query)
    return ResourcePlan(int(row["catalogue_rowid"]), row["index_name"], title,
                        "district_field", tuple(filters))


def _identify_resources(
    conn: sqlite3.Connection,
    *,
    cursor: ResumeCursor | str | None = None,
    limit: int = DEFAULT_MAX_RESOURCES,
    fts_query: str = _FTS_QUERY,
    allowed_reasons: frozenset[str] | None = None,
) -> list[ResourcePlan]:
    """Return selected resources in stable catalogue order."""
    if limit < 0:
        raise ValueError("limit must be non-negative")
    position = cursor if isinstance(cursor, ResumeCursor) else ResumeCursor.parse(cursor)
    if limit == 0:
        return []

    count = conn.execute("SELECT count(*) c FROM ogd_resource").fetchone()["c"]
    if not count:
        raise RuntimeError("OGD catalogue is empty; run 'polimarket ogd-sync' first")

    operator = ">=" if position.query_index is not None else ">"
    rows = conn.execute(
        f"""SELECT r.rowid AS catalogue_rowid, r.index_name, r.title,
                   r.description, r.raw
              FROM ogd_resource_fts
              JOIN ogd_resource r ON r.rowid=ogd_resource_fts.rowid
             WHERE ogd_resource_fts MATCH ?
               AND ogd_resource_fts.rowid {operator} ?
             ORDER BY ogd_resource_fts.rowid""",
        (fts_query, position.rowid),
    )
    plans: list[ResourcePlan] = []
    for row in rows:
        plan = _plan(row)
        if plan is None or (
            allowed_reasons is not None and plan.reason not in allowed_reasons
        ):
            continue
        # A within-resource cursor must point to that exact eligible row.
        if position.query_index is not None and plan.rowid != position.rowid:
            raise ValueError(f"cursor resource row {position.rowid} is not eligible")
        plans.append(plan)
        if len(plans) >= limit:
            break
    if position.query_index is not None and not plans:
        raise ValueError(f"cursor resource row {position.rowid} was not found")
    return plans


def identify_resources(
    conn: sqlite3.Connection,
    *,
    cursor: ResumeCursor | str | None = None,
    limit: int = DEFAULT_MAX_RESOURCES,
) -> list[ResourcePlan]:
    """Return all eligible district-relevant resources in stable row order."""
    return _identify_resources(conn, cursor=cursor, limit=limit)


def identify_named_resources(
    conn: sqlite3.Connection,
    *,
    cursor: ResumeCursor | str | None = None,
    limit: int = DEFAULT_MAX_RESOURCES,
) -> list[ResourcePlan]:
    """Return APIs whose own metadata explicitly names this district/locality."""
    return _identify_resources(
        conn,
        cursor=cursor,
        limit=limit,
        fts_query=_NAMED_FTS_QUERY,
        allowed_reasons=frozenset({"district_named", "district_locality_named"}),
    )


def _safe_error(exc: Exception, api_key: str) -> str:
    """Errors are persisted in run stats, so defensively remove the key."""
    message = f"{type(exc).__name__}: {exc}"
    return message.replace(api_key, "<redacted>") if api_key else message


def _payload(result: Any) -> tuple[list[Any], int | None]:
    parsed = json.loads(result.text())
    if not isinstance(parsed, Mapping):
        raise ValueError("OGD response is not a JSON object")
    records = parsed.get("records") or []
    if not isinstance(records, list):
        raise ValueError("OGD response records is not a list")
    try:
        total = int(parsed["total"]) if parsed.get("total") is not None else None
    except (TypeError, ValueError) as exc:
        raise ValueError("OGD response total is not an integer") from exc
    return records, total


def _validate_bounds(max_resources: int, max_records: int, page_size: int) -> None:
    if max_resources < 0 or max_records < 0:
        raise ValueError("max_resources and max_records must be non-negative")
    if not 1 <= page_size <= MAX_PAGE_SIZE:
        raise ValueError(f"page_size must be between 1 and {MAX_PAGE_SIZE}")


def _collect_plans(
    fetcher: Fetcher,
    plans: list[ResourcePlan],
    position: ResumeCursor,
    *,
    max_resources: int,
    max_records: int,
    page_size: int,
) -> dict[str, Any]:
    stats: dict[str, Any] = {
        "resources": 0,
        "resources_completed": 0,
        "queries": 0,
        "pages": 0,
        "records": 0,
        "errors": [],
        "next_cursor": position.encode(),
    }
    if max_resources == 0 or max_records == 0:
        return stats

    api_key = config.settings.open_data_api_key
    if not api_key:
        raise RuntimeError("OPEN_DATA_API_KEY is not set")

    for plan in plans[:max_resources]:
        stats["resources"] += 1
        start_query = position.query_index if plan.rowid == position.rowid \
            and position.query_index is not None else 0
        if start_query >= len(plan.filters):
            raise ValueError(
                f"cursor query {start_query} is outside resource row {plan.rowid}"
            )

        resource_complete = True
        for query_index in range(start_query, len(plan.filters)):
            offset = position.offset if (
                plan.rowid == position.rowid and query_index == start_query
                and position.query_index is not None
            ) else 0
            filters = plan.filters[query_index]
            stats["queries"] += 1

            while True:
                remaining = max_records - stats["records"]
                if remaining <= 0:
                    stats["next_cursor"] = ResumeCursor(
                        plan.rowid, query_index, offset
                    ).encode()
                    return stats
                request_limit = min(page_size, remaining)
                params: dict[str, Any] = {
                    "api-key": api_key,
                    "format": "json",
                    "offset": offset,
                    "limit": request_limit,
                }
                for key, value in filters.items():
                    params[f"filters[{key}]"] = value

                try:
                    result = fetcher.get(
                        f"{BASE}/{plan.resource_id}",
                        source_slug=SOURCE_SLUG,
                        params=params,
                    )
                    records, total = _payload(result)
                except Exception as exc:  # continue bulk collection after one bad API
                    stats["errors"].append({
                        "resource_id": plan.resource_id,
                        "query_index": query_index,
                        "offset": offset,
                        "error": _safe_error(exc, api_key),
                    })
                    resource_complete = False
                    break

                stats["pages"] += 1
                stats["records"] += len(records)
                next_offset = offset + len(records)
                query_complete = (
                    not records
                    or len(records) < request_limit
                    or (total is not None and next_offset >= total)
                )
                if stats["records"] >= max_records:
                    if not query_complete:
                        next_position = ResumeCursor(plan.rowid, query_index, next_offset)
                    elif query_index + 1 < len(plan.filters):
                        next_position = ResumeCursor(plan.rowid, query_index + 1, 0)
                    else:
                        next_position = ResumeCursor(plan.rowid)
                    stats["next_cursor"] = next_position.encode()
                    return stats
                if query_complete:
                    break
                offset = next_offset

        if resource_complete:
            stats["resources_completed"] += 1
        stats["next_cursor"] = ResumeCursor(plan.rowid).encode()

    if len(plans) <= max_resources:
        stats["next_cursor"] = None
    return stats


def collect_raw(
    conn: sqlite3.Connection,
    fetcher: Fetcher,
    *,
    max_resources: int = DEFAULT_MAX_RESOURCES,
    max_records: int = DEFAULT_MAX_RECORDS,
    page_size: int = DEFAULT_PAGE_SIZE,
    cursor: ResumeCursor | str | None = None,
) -> dict[str, Any]:
    """Snapshot bounded catalogue-discovered API pages.

    ``max_records`` is global for the run. Each request limit is reduced to the
    remaining allowance, so normal OGD responses cannot cross the bound.
    """
    _validate_bounds(max_resources, max_records, page_size)
    position = cursor if isinstance(cursor, ResumeCursor) else ResumeCursor.parse(cursor)
    if max_resources == 0 or max_records == 0:
        return _collect_plans(fetcher, [], position, max_resources=max_resources,
                              max_records=max_records, page_size=page_size)
    # One extra distinguishes catalogue exhaustion from a resource-bound stop.
    plans = identify_resources(conn, cursor=position, limit=max_resources + 1)
    return _collect_plans(fetcher, plans, position, max_resources=max_resources,
                          max_records=max_records, page_size=page_size)


def collect_named_raw(
    conn: sqlite3.Connection,
    fetcher: Fetcher,
    *,
    max_resources: int = DEFAULT_MAX_RESOURCES,
    max_records: int = DEFAULT_MAX_RECORDS,
    page_size: int = DEFAULT_PAGE_SIZE,
    cursor: ResumeCursor | str | None = None,
) -> dict[str, Any]:
    """Snapshot APIs explicitly naming Devbhumi Dwarka or its localities."""
    _validate_bounds(max_resources, max_records, page_size)
    position = cursor if isinstance(cursor, ResumeCursor) else ResumeCursor.parse(cursor)
    if max_resources == 0 or max_records == 0:
        return _collect_plans(fetcher, [], position, max_resources=max_resources,
                              max_records=max_records, page_size=page_size)
    plans = identify_named_resources(conn, cursor=position, limit=max_resources + 1)
    return _collect_plans(fetcher, plans, position, max_resources=max_resources,
                          max_records=max_records, page_size=page_size)


def collect_curated_raw(
    conn: sqlite3.Connection,
    fetcher: Fetcher,
    *,
    max_resources: int = DEFAULT_MAX_RESOURCES,
    max_records: int = DEFAULT_MAX_RECORDS,
    page_size: int = DEFAULT_PAGE_SIZE,
    cursor: ResumeCursor | str | None = None,
) -> dict[str, Any]:
    """Snapshot the deterministic high-value manifest before generic scanning.

    Curated cursors use the existing ``after:``/``resource:`` syntax, but their
    row numbers refer to manifest positions 1..6 and are mode-specific.
    """
    del conn  # kept in the signature to match collect_raw and CLI call sites
    _validate_bounds(max_resources, max_records, page_size)
    position = cursor if isinstance(cursor, ResumeCursor) else ResumeCursor.parse(cursor)
    plans = [
        plan for plan in CURATED_RESOURCES
        if plan.rowid >= position.rowid
        if position.query_index is not None or plan.rowid > position.rowid
    ][:max_resources + 1]
    if position.query_index is not None and (
        not plans or plans[0].rowid != position.rowid
    ):
        raise ValueError(f"cursor curated resource {position.rowid} was not found")
    return _collect_plans(fetcher, plans, position, max_resources=max_resources,
                          max_records=max_records, page_size=page_size)
