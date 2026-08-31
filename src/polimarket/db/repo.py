"""Write paths. Every function here takes provenance; none takes a bare value.

The invariants live in schema.sql triggers; this module makes the correct call
the easy one -- upserts never clobber a differing value, they supersede it.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from collections import Counter
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from polimarket.config import settings
from polimarket.redaction import IDENTIFIER_PREDICATES, redact_record

Row = sqlite3.Row

_REDACTED = "<redacted>"
_SECRET_PARAM_NAMES = {
    "apikey", "key", "token", "accesstoken", "password", "secret",
    "subscriptionkey",
}


def _secret_param(name: object) -> bool:
    normalised = "".join(ch for ch in str(name).lower() if ch.isalnum())
    return normalised in _SECRET_PARAM_NAMES


def redact_request_params(params: Mapping[str, Any] | None) -> dict[str, Any] | None:
    """Return snapshot-safe request metadata without credentials."""
    if params is None:
        return None
    return {
        str(key): _REDACTED if _secret_param(key) else value
        for key, value in params.items()
    }


def redact_url(url: str) -> str:
    """Remove credentials from URL query parameters before persistence/logging."""
    parts = urlsplit(url)
    if not parts.query:
        return url
    query = [
        (key, _REDACTED if _secret_param(key) else value)
        for key, value in parse_qsl(parts.query, keep_blank_values=True)
    ]
    return urlunsplit((parts.scheme, parts.netloc, parts.path,
                       urlencode(query, doseq=True), parts.fragment))


def now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")


def _json(value: Any) -> str | None:
    return None if value is None else json.dumps(value, ensure_ascii=False, sort_keys=True)


# ------------------------------------------------------------------ ingest run

@contextmanager
def ingest_run(conn: sqlite3.Connection, collector: str) -> Iterator[int]:
    """Bracket a collector so partial failures are visible in the DB."""
    cur = conn.execute(
        "INSERT INTO ingest_run (collector, started_at) VALUES (?, ?)", (collector, now())
    )
    run_id = int(cur.lastrowid)
    try:
        yield run_id
    except BaseException as exc:
        conn.execute(
            "UPDATE ingest_run SET finished_at=?, status='FAILED', error=? WHERE id=?",
            (now(), f"{type(exc).__name__}: {exc}", run_id),
        )
        raise
    else:
        conn.execute(
            """UPDATE ingest_run SET finished_at=?,
                      status=CASE WHEN status='RUNNING' THEN 'OK' ELSE status END
               WHERE id=?""",
            (now(), run_id),
        )


def _stats_are_partial(value: Any, key: str | None = None) -> bool:
    """Recognise collector-reported failures without treating a bound as failure."""
    if key in {"errors", "failed", "skipped_robots", "skipped_oversize"} and value:
        return True
    if isinstance(value, Mapping):
        return any(_stats_are_partial(item, str(name)) for name, item in value.items())
    if isinstance(value, (list, tuple)):
        return any(_stats_are_partial(item) for item in value)
    return False


def set_run_stats(conn: sqlite3.Connection, run_id: int, **stats: Any) -> None:
    conn.execute(
        """UPDATE ingest_run SET stats=?,
                  status=CASE WHEN status='RUNNING' AND ? THEN 'PARTIAL' ELSE status END
           WHERE id=?""",
        (_json(stats), int(_stats_are_partial(stats)), run_id),
    )


# ------------------------------------------------------------------- provenance

def register_source(conn: sqlite3.Connection, **kw: Any) -> int:
    """Idempotent by slug. Licence and access_method are mandatory."""
    cols = (
        "slug", "name", "url", "tier", "access_method", "licence",
        "redistributable", "attribution_required", "attribution_text",
        "is_statutory", "coverage_from", "coverage_to", "known_gaps",
        "stale_after_days", "notes",
    )
    missing = {"slug", "name", "access_method", "licence"} - kw.keys()
    if missing:
        raise ValueError(f"register_source missing {sorted(missing)}")

    # Explicit NULLs would override the DDL defaults, so fill the
    # NOT NULL columns here instead of in every source spec.
    defaults = {"tier": 1, "redistributable": 0, "attribution_required": 0, "is_statutory": 0}
    values = {c: kw.get(c, defaults.get(c)) for c in cols}
    for col, default in defaults.items():
        if values[col] is None:
            values[col] = default
    placeholders = ", ".join("?" for _ in cols)
    updates = ", ".join(f"{c}=excluded.{c}" for c in cols if c != "slug")
    conn.execute(
        f"INSERT INTO source ({', '.join(cols)}) VALUES ({placeholders}) "
        f"ON CONFLICT(slug) DO UPDATE SET {updates}",
        tuple(values[c] for c in cols),
    )
    return source_id(conn, kw["slug"])


def source_id(conn: sqlite3.Connection, slug: str) -> int:
    row = conn.execute("SELECT id FROM source WHERE slug=?", (slug,)).fetchone()
    if row is None:
        raise KeyError(f"unknown source slug: {slug!r}")
    return int(row["id"])


def record_snapshot(
    conn: sqlite3.Connection,
    *,
    source_slug: str,
    url: str,
    content: bytes,
    http_status: int | None = None,
    media_type: str | None = None,
    request_params: Mapping[str, Any] | None = None,
    ingest_run_id: int | None = None,
    etag: str | None = None,
    last_modified: str | None = None,
    blob_root: Path | None = None,
) -> int:
    """Content-address the bytes, write once, return the snapshot id.

    Refetching identical bytes returns the existing snapshot -- that is how
    'unchanged since last check' is distinguished from 'never fetched'.
    """
    sid = source_id(conn, source_slug)
    url = redact_url(url)
    request_params = redact_request_params(request_params)
    digest = hashlib.sha256(content).hexdigest()
    root = Path(blob_root or settings.blob_root)
    rel = Path(digest[:2]) / digest[2:4] / digest
    target = root / rel

    existing = conn.execute(
        "SELECT id FROM source_snapshot WHERE source_id=? AND content_sha256=?", (sid, digest)
    ).fetchone()
    if existing:
        # A DB backup can be restored without its blob tree. An identical
        # refetch safely heals that hole because the digest was recomputed.
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
        conn.execute("UPDATE source SET last_checked_at=? WHERE id=?", (now(), sid))
        return int(existing["id"])

    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists():
        target.write_bytes(content)

    cur = conn.execute(
        """INSERT INTO source_snapshot
           (source_id, url, request_params, fetched_at, http_status, media_type,
            byte_size, content_sha256, content_path, etag, last_modified, ingest_run_id)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
        (sid, url, _json(dict(request_params) if request_params else None), now(),
         http_status, media_type, len(content), digest, str(rel), etag,
         last_modified, ingest_run_id),
    )
    conn.execute("UPDATE source SET last_checked_at=? WHERE id=?", (now(), sid))
    return int(cur.lastrowid)


def snapshot_bytes(conn: sqlite3.Connection, snapshot_id: int, blob_root: Path | None = None) -> bytes:
    row = conn.execute(
        "SELECT content_path, content_sha256 FROM source_snapshot WHERE id=?", (snapshot_id,)
    ).fetchone()
    if row is None:
        raise KeyError(f"no snapshot {snapshot_id}")
    data = (Path(blob_root or settings.blob_root) / row["content_path"]).read_bytes()
    if hashlib.sha256(data).hexdigest() != row["content_sha256"]:
        raise ValueError(f"blob for snapshot {snapshot_id} does not match its recorded hash")
    return data


# -------------------------------------------------------------------- geography

def upsert_geography(
    conn: sqlite3.Connection,
    *,
    level: str,
    name: str,
    source_slug: str,
    lgd_code: str | None = None,
    name_local: str | None = None,
    census_code: str | None = None,
    parent_id: int | None = None,
    extra: Mapping[str, Any] | None = None,
) -> int:
    """Keyed on lgd_code when present, else (level, name, parent)."""
    sid = source_id(conn, source_slug)
    if lgd_code:
        row = conn.execute(
            "SELECT id FROM geography WHERE level=? AND lgd_code=?", (level, lgd_code)
        ).fetchone()
    else:
        row = conn.execute(
            "SELECT id FROM geography WHERE level=? AND name=? AND parent_id IS ?",
            (level, name, parent_id),
        ).fetchone()

    if row:
        conn.execute(
            """UPDATE geography SET name=?, name_local=COALESCE(?, name_local),
                   lgd_code=COALESCE(?, lgd_code), census_code=COALESCE(?, census_code),
                   parent_id=COALESCE(?, parent_id), extra=COALESCE(?, extra)
               WHERE id=?""",
            (name, name_local, lgd_code, census_code, parent_id, _json(extra), row["id"]),
        )
        return int(row["id"])

    cur = conn.execute(
        """INSERT INTO geography
           (level, name, name_local, lgd_code, census_code, parent_id, source_id, extra)
           VALUES (?,?,?,?,?,?,?,?)""",
        (level, name, name_local, lgd_code, census_code, parent_id, sid, _json(extra)),
    )
    return int(cur.lastrowid)


def link_gp_village(conn: sqlite3.Connection, gp_id: int, village_id: int, source_slug: str) -> None:
    """A GP may cover several villages. Never assume 1:1."""
    conn.execute(
        "INSERT OR IGNORE INTO gp_village (gp_id, village_id, source_id) VALUES (?,?,?)",
        (gp_id, village_id, source_id(conn, source_slug)),
    )


# ----------------------------------------------------------------------- people

def upsert_party(conn: sqlite3.Connection, abbr: str, name: str, source_slug: str,
                 kind: str | None = None) -> int:
    conn.execute(
        """INSERT INTO party (abbr, name, kind, source_id) VALUES (?,?,?,?)
           ON CONFLICT(abbr) DO UPDATE SET name=excluded.name,
               kind=COALESCE(excluded.kind, party.kind)""",
        (abbr, name, kind, source_id(conn, source_slug)),
    )
    return int(conn.execute("SELECT id FROM party WHERE abbr=?", (abbr,)).fetchone()["id"])


def upsert_person(
    conn: sqlite3.Connection,
    *,
    canonical_name: str,
    source_slug: str,
    father_or_husband_name: str | None = None,
    gender: str | None = None,
    dob: str | None = None,
    photo_url: str | None = None,
    home_geography_id: int | None = None,
    status: str = "PROBABLE",
) -> int:
    """No fuzzy matching here. Entity resolution is a reviewed step, not a side
    effect of insertion -- exact name, with a compatible father/husband name.

    "Compatible" matters: a candidate list gives the name only, and the father's
    name arrives later from the affidavit page. Requiring an exact match on a
    NULL would then create a second person for the same candidate on every
    subsequent election -- which is precisely the cross-election identity the
    product depends on. So a stored NULL matches anything, and an incoming NULL
    matches an existing value; a genuine conflict between two different names
    still creates a separate person and is left for review.
    """
    row = conn.execute(
        """SELECT id, father_or_husband_name FROM person
           WHERE canonical_name=?
             AND (father_or_husband_name IS NULL
                  OR ? IS NULL
                  OR father_or_husband_name=?)
           ORDER BY id LIMIT 1""",
        (canonical_name, father_or_husband_name, father_or_husband_name),
    ).fetchone()
    if row:
        conn.execute(
            """UPDATE person SET gender=COALESCE(?, gender), dob=COALESCE(?, dob),
                   photo_url=COALESCE(?, photo_url),
                   father_or_husband_name=COALESCE(father_or_husband_name, ?),
                   home_geography_id=COALESCE(?, home_geography_id),
                   status=CASE WHEN status='PROBABLE' AND ?='VERIFIED'
                               THEN 'VERIFIED' ELSE status END,
                   updated_at=?
               WHERE id=?""",
            (gender, dob, photo_url, father_or_husband_name,
             home_geography_id, status, now(), row["id"]),
        )
        return int(row["id"])

    cur = conn.execute(
        """INSERT INTO person (canonical_name, father_or_husband_name, gender, dob,
                               photo_url, home_geography_id, status)
           VALUES (?,?,?,?,?,?,?)""",
        (canonical_name, father_or_husband_name, gender, dob, photo_url,
         home_geography_id, status),
    )
    add_alias(conn, int(cur.lastrowid), canonical_name, source_slug, kind="BALLOT")
    return int(cur.lastrowid)


def add_alias(conn: sqlite3.Connection, person_id: int, alias: str, source_slug: str,
              script: str = "Latn", kind: str | None = None) -> None:
    """Record a name variant.

    Refuses an alias that is another live person's canonical name. Without this
    guard the MLA for 82-Dwarka ended up as an alias of the MP for 12-Jamnagar,
    so his name surfaced on her profile -- a male MLA's identity attached to a
    female MP's record. An alias must never assert an identity the merge graph
    does not.
    """
    clash = conn.execute(
        """SELECT id FROM person
           WHERE canonical_name = ? AND status != 'MERGED' AND id != ?
             AND COALESCE(merged_into_id, id) != (
                 SELECT COALESCE(merged_into_id, id) FROM person WHERE id = ?)""",
        (alias, person_id, person_id)).fetchone()
    if clash is not None:
        queue_review(
            conn,
            reason=(f"refused alias {alias!r} on person #{person_id}: it is the canonical "
                    f"name of live person #{clash['id']}"),
            subject_type="person", subject_id=person_id, priority=2)
        return

    conn.execute(
        """INSERT OR IGNORE INTO person_alias (person_id, alias, script, kind, source_id)
           VALUES (?,?,?,?,?)""",
        (person_id, alias, script, kind, source_id(conn, source_slug)),
    )


# ----------------------------------------------------------------------- office

def upsert_position(
    conn: sqlite3.Connection,
    *,
    title: str,
    level: str,
    source_slug: str,
    body: str | None = None,
    geography_id: int | None = None,
    constituency_id: int | None = None,
    seat_label: str | None = None,
    is_elected: bool = True,
) -> int:
    key = (title, body, geography_id, constituency_id, seat_label)
    row = conn.execute(
        """SELECT id FROM position WHERE title=? AND body IS ? AND geography_id IS ?
               AND constituency_id IS ? AND seat_label IS ?""",
        key,
    ).fetchone()
    if row:
        return int(row["id"])
    cur = conn.execute(
        """INSERT INTO position (title, level, body, geography_id, constituency_id,
                                 seat_label, is_elected, source_id)
           VALUES (?,?,?,?,?,?,?,?)""",
        (title, level, body, geography_id, constituency_id, seat_label,
         int(is_elected), source_id(conn, source_slug)),
    )
    return int(cur.lastrowid)


def add_holding(
    conn: sqlite3.Connection,
    *,
    person_id: int,
    position_id: int,
    source_slug: str,
    party_id: int | None = None,
    term_no: int | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    how_started: str | None = None,
    how_ended: str | None = None,
    confidence: float = 0.8,
    status: str = "PROBABLE",
    snapshot_id: int | None = None,
    observed_at: str | None = None,
    last_checked_at: str | None = None,
    last_verified_at: str | None = None,
) -> int:
    """Append-only. A re-election is a new row, not an edited end_date --
    that is what preserves an eight-term, three-party career intact."""
    existing = conn.execute(
        """SELECT id FROM position_holding
           WHERE person_id=? AND position_id=? AND start_date IS ? AND status!='RETRACTED'""",
        (person_id, position_id, start_date),
    ).fetchone()
    if existing:
        conn.execute(
            """UPDATE position_holding
               SET observed_at=COALESCE(observed_at, ?),
                   last_checked_at=CASE
                       WHEN ? IS NOT NULL AND (last_checked_at IS NULL OR last_checked_at < ?)
                       THEN ? ELSE last_checked_at END,
                   last_verified_at=COALESCE(last_verified_at, ?)
               WHERE id=?""",
            (observed_at, last_checked_at, last_checked_at, last_checked_at,
             last_verified_at, existing["id"]),
        )
        return int(existing["id"])

    cur = conn.execute(
        """INSERT INTO position_holding
           (person_id, position_id, party_id, term_no, start_date, end_date,
            how_started, how_ended, confidence, status, source_id, snapshot_id,
            observed_at, last_checked_at, last_verified_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (person_id, position_id, party_id, term_no, start_date, end_date,
         how_started, how_ended, confidence, status, source_id(conn, source_slug),
         snapshot_id, observed_at, last_checked_at, last_verified_at),
    )
    return int(cur.lastrowid)


def verify_holding(
    conn: sqlite3.Connection,
    *,
    holding_id: int,
    outcome: str,
    method: str,
    corroborating_source_slug: str | None = None,
    corroborating_snapshot_id: int | None = None,
    verified_by: str | None = None,
    verified_at: str | None = None,
    notes: str | None = None,
) -> int:
    """Verify an office holding without erasing its original provenance."""
    stamp = verified_at or now()
    corroborating_id = (
        source_id(conn, corroborating_source_slug) if corroborating_source_slug else None
    )
    if method == "SECOND_SOURCE":
        primary = conn.execute(
            "SELECT source_id FROM position_holding WHERE id=?", (holding_id,)
        ).fetchone()
        if primary is None:
            raise KeyError(f"no holding {holding_id}")
        if corroborating_id is None:
            raise ValueError("SECOND_SOURCE verification requires a corroborating source")
        if corroborating_id == primary["source_id"]:
            raise ValueError("SECOND_SOURCE must differ from the holding's primary source")
    cur = conn.execute(
        """INSERT INTO holding_verification
           (holding_id, outcome, method, corroborating_source_id,
            corroborating_snapshot_id, verified_by, verified_at, notes)
           VALUES (?,?,?,?,?,?,?,?)""",
        (holding_id, outcome, method, corroborating_id,
         corroborating_snapshot_id, verified_by, stamp, notes),
    )
    status = {"CONFIRMED": "VERIFIED", "REJECTED": "RETRACTED",
              "UNRESOLVED": "DISPUTED"}[outcome]
    conn.execute(
        """UPDATE position_holding
           SET status=?, last_verified_at=?
           WHERE id=?""",
        (status, stamp, holding_id),
    )
    return int(cur.lastrowid)


# ------------------------------------------------------------------ fact store

_VALUE_COLS = ("value_text", "value_num", "value_date", "value_json")


def add_fact(
    conn: sqlite3.Connection,
    *,
    subject_type: str,
    subject_id: int,
    predicate: str,
    source_slug: str,
    observed_at: str,
    value_text: str | None = None,
    value_num: float | None = None,
    value_date: str | None = None,
    value_json: Any = None,
    unit: str | None = None,
    snapshot_id: int | None = None,
    valid_from: str | None = None,
    valid_to: str | None = None,
    confidence: float = 0.6,
    status: str = "PROBABLE",
    extraction_method: str | None = None,
    queue_reason: str | None = None,
    priority: int = 5,
) -> int:
    """Insert a fact, superseding the current one when the value differs.

    An unchanged value returns the existing row. Re-observation is not
    verification: only ``verify_fact`` may set ``last_verified_at``.
    """
    encoded_json = _json(value_json)
    if all(v is None for v in (value_text, value_num, value_date, encoded_json)):
        raise ValueError(f"{predicate}: fact needs at least one value")

    # Structured identifiers are exempt: they are codes, and the free-text
    # rules can only mis-fire on them (a 6-digit LGD code is not a PIN).
    if value_text is not None and predicate not in IDENTIFIER_PREDICATES:
        clean, hits = redact_record({"value_text": value_text})
        value_text = clean.get("value_text")
        if hits:
            log_redaction(conn, snapshot_id=snapshot_id, table_name="fact",
                          field_name="value_text", hits=hits)

    current = conn.execute(
        """SELECT * FROM fact WHERE subject_type=? AND subject_id=? AND predicate=?
               AND is_current=1 AND status!='RETRACTED'""",
        (subject_type, subject_id, predicate),
    ).fetchone()

    incoming = (value_text, value_num, value_date, encoded_json)
    if current is not None:
        if tuple(current[c] for c in _VALUE_COLS) == incoming:
            return int(current["id"])

    cur = conn.execute(
        """INSERT INTO fact
           (subject_type, subject_id, predicate, value_text, value_num, value_date,
            value_json, unit, source_id, snapshot_id, observed_at, valid_from, valid_to,
            confidence, status, extraction_method, supersedes_id)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (subject_type, subject_id, predicate, value_text, value_num, value_date,
         encoded_json, unit, source_id(conn, source_slug), snapshot_id, observed_at,
         valid_from, valid_to, confidence, status, extraction_method,
         current["id"] if current is not None else None),
    )
    fact_id = int(cur.lastrowid)

    if current is not None:
        queue_review(conn, fact_id=fact_id, reason=queue_reason or "value changed vs previous source",
                     priority=min(priority, 3))
    elif queue_reason:
        queue_review(conn, fact_id=fact_id, reason=queue_reason, priority=priority)

    return fact_id


def verify_fact(
    conn: sqlite3.Connection,
    *,
    fact_id: int,
    outcome: str,
    method: str,
    verified_by: str | None = None,
    corroborating_source_slug: str | None = None,
    corroborating_snapshot_id: int | None = None,
    notes: str | None = None,
) -> int:
    """Record the check, then move status. Cross-verification is the 40-60%
    stage of the cascade -- most facts stay single-sourced and PROBABLE."""
    corroborating_id = (
        source_id(conn, corroborating_source_slug) if corroborating_source_slug else None
    )
    if method == "SECOND_SOURCE":
        primary = conn.execute(
            "SELECT source_id FROM fact WHERE id=?", (fact_id,)
        ).fetchone()
        if primary is None:
            raise KeyError(f"no fact {fact_id}")
        if corroborating_id is None:
            raise ValueError("SECOND_SOURCE verification requires a corroborating source")
        if corroborating_id == primary["source_id"]:
            raise ValueError("SECOND_SOURCE must differ from the fact's primary source")
    cur = conn.execute(
        """INSERT INTO verification
           (fact_id, outcome, method, corroborating_source_id, corroborating_snapshot_id,
            verified_by, verified_at, notes)
           VALUES (?,?,?,?,?,?,?,?)""",
        (fact_id, outcome, method, corroborating_id, corroborating_snapshot_id,
         verified_by, now(), notes),
    )
    new_status = {
        "CONFIRMED": "VERIFIED",
        "REJECTED": "RETRACTED",
        "CORRECTED": "DISPUTED",
        "UNRESOLVED": "DISPUTED",
    }[outcome]
    conn.execute(
        "UPDATE fact SET status=?, last_verified_at=? WHERE id=?", (new_status, now(), fact_id)
    )
    if outcome == "CONFIRMED":
        conn.execute(
            "UPDATE review_queue SET state='DONE', resolved_at=?, resolution='confirmed' "
            "WHERE fact_id=? AND state IN ('OPEN','CLAIMED')",
            (now(), fact_id),
        )
    return int(cur.lastrowid)


def queue_review(conn: sqlite3.Connection, *, reason: str, fact_id: int | None = None,
                 subject_type: str | None = None, subject_id: int | None = None,
                 priority: int = 5) -> int:
    if fact_id is not None:
        dup = conn.execute(
            "SELECT id FROM review_queue WHERE fact_id=? AND reason=? AND state IN ('OPEN','CLAIMED')",
            (fact_id, reason),
        ).fetchone()
        if dup:
            return int(dup["id"])
    cur = conn.execute(
        """INSERT INTO review_queue (fact_id, subject_type, subject_id, reason, priority)
           VALUES (?,?,?,?,?)""",
        (fact_id, subject_type, subject_id, reason, priority),
    )
    return int(cur.lastrowid)


def log_redaction(conn: sqlite3.Connection, *, hits: Counter[str],
                  snapshot_id: int | None = None, table_name: str | None = None,
                  field_name: str | None = None) -> None:
    conn.executemany(
        """INSERT INTO redaction_log (snapshot_id, table_name, field_name, rule, occurrences)
           VALUES (?,?,?,?,?)""",
        [(snapshot_id, table_name, field_name, rule, n) for rule, n in hits.items()],
    )
