"""SQLite connection and migration handling."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from polimarket.config import settings

SCHEMA_PATH = Path(__file__).parent / "schema.sql"
SCHEMA_VERSION = 10


def connect(db_path: Path | None = None, *, readonly: bool = False) -> sqlite3.Connection:
    path = Path(db_path or settings.db_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    if readonly:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    else:
        conn = sqlite3.connect(path, isolation_level=None)  # explicit transactions

    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 10000")
    if not readonly:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA synchronous = NORMAL")
    return conn


def _table_columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}


def _migrate(conn: sqlite3.Connection) -> list[str]:
    """Pre-schema fixups that CREATE TABLE IF NOT EXISTS cannot perform.

    Only the OGD catalogue cache is dropped and rebuilt here -- it holds no
    provenance and a resync is free. Nothing in the fact lineage is ever
    destructive-migrated.
    """
    applied: list[str] = []
    existing = {row["name"] for row in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'"
    )}

    # ADR publishes whether a PAN was given as a Y/N flag (never the number).
    # That is a different fact from whether an ITR was filed, so it needs its
    # own column. ALTER TABLE is not idempotent, hence the guard.
    # v_person_canonical emitted every hop of a merge chain, duplicating facts
    # in the views built on it. Views are created IF NOT EXISTS, so the stale
    # definition has to be dropped for the corrected one to take effect.
    stale_views = {row["name"] for row in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='view' AND sql LIKE '%WITH RECURSIVE resolved%' "
        "AND sql NOT LIKE '%p.merged_into_id IS NULL%'")}
    if stale_views:
        for view in ("v_person_fact", "v_fact_resolved", "v_person_canonical"):
            conn.execute(f"DROP VIEW IF EXISTS {view}")
        applied.append("rebuilt v_person_canonical: chain hops were duplicating facts")

    publishable = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='view' AND name='v_publishable_fact'"
    ).fetchone()
    if publishable and "redistributable = 1" not in (publishable["sql"] or ""):
        conn.execute("DROP VIEW v_publishable_fact")
        applied.append("v_publishable_fact: enforced source redistributability")

    if "declared_income" in existing and "pan_given" not in _table_columns(conn, "declared_income"):
        conn.execute("ALTER TABLE declared_income ADD COLUMN pan_given INTEGER")
        conn.execute("UPDATE declared_income SET pan_given = itr_filed, itr_filed = NULL")
        applied.append("declared_income: split pan_given out of itr_filed")

    if "position_holding" in existing:
        holding_columns = _table_columns(conn, "position_holding")
        for column in ("observed_at", "last_checked_at", "last_verified_at"):
            if column not in holding_columns:
                conn.execute(f"ALTER TABLE position_holding ADD COLUMN {column} TEXT")
                applied.append(f"position_holding: added {column}")

    # A dynamic page can produce a new snapshot on every fetch. Repeated bytes
    # from one publisher are a refetch, not additional independent sources.
    if "holding_verification" in existing:
        conn.execute(
            """UPDATE holding_verification AS hv SET method='SOURCE_REFETCH'
               WHERE method='SECOND_SOURCE' AND corroborating_source_id=(
                   SELECT ph.source_id FROM position_holding ph WHERE ph.id=hv.holding_id
               )"""
        )
        conn.execute(
            """UPDATE holding_verification AS hv SET method='SOURCE_REFETCH'
               WHERE method='SECOND_SOURCE' AND EXISTS (
                   SELECT 1 FROM holding_verification earlier
                   WHERE earlier.holding_id=hv.holding_id
                     AND earlier.corroborating_source_id=hv.corroborating_source_id
                     AND earlier.outcome=hv.outcome AND earlier.id<hv.id
               )"""
        )
    if "verification" in existing:
        conn.execute(
            """UPDATE verification AS v SET method='SOURCE_REFETCH'
               WHERE method='SECOND_SOURCE' AND corroborating_source_id=(
                   SELECT f.source_id FROM fact f WHERE f.id=v.fact_id
               )"""
        )
    if "fact" in existing and "verification" in existing:
        before = conn.total_changes
        conn.execute(
            """UPDATE fact SET last_verified_at=NULL
               WHERE last_verified_at IS NOT NULL AND NOT EXISTS (
                   SELECT 1 FROM verification v WHERE v.fact_id=fact.id
               )"""
        )
        cleared = conn.total_changes - before
        if cleared:
            applied.append(
                f"facts: cleared {cleared} verification timestamps with no verification record"
            )
        before = conn.total_changes
        conn.execute(
            """UPDATE fact SET last_verified_at=(
                   SELECT max(v.verified_at) FROM verification v WHERE v.fact_id=fact.id
               )
               WHERE EXISTS (SELECT 1 FROM verification v WHERE v.fact_id=fact.id)
                 AND last_verified_at IS NOT (
                   SELECT max(v.verified_at) FROM verification v WHERE v.fact_id=fact.id
                 )"""
        )
        repaired = conn.total_changes - before
        if repaired:
            applied.append(f"facts: aligned {repaired} verification timestamps to audit rows")
        conn.execute(
            """UPDATE verification AS v SET method='SOURCE_REFETCH'
               WHERE method='SECOND_SOURCE' AND EXISTS (
                   SELECT 1 FROM verification earlier
                   WHERE earlier.fact_id=v.fact_id
                     AND earlier.corroborating_source_id=v.corroborating_source_id
                     AND earlier.outcome=v.outcome AND earlier.id<v.id
               )"""
        )

    officeholder = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='view' AND name='v_current_officeholder'"
    ).fetchone()
    if officeholder and "count(DISTINCT COALESCE" not in (officeholder["sql"] or ""):
        conn.execute("DROP VIEW IF EXISTS v_publishable_officeholder")
        conn.execute("DROP VIEW v_current_officeholder")
        applied.append("officeholders: count distinct verification sources")

    fact_accuracy = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='view' AND name='v_fact_accuracy'"
    ).fetchone()
    if fact_accuracy and "count(DISTINCT COALESCE" not in (fact_accuracy["sql"] or ""):
        conn.execute("DROP VIEW v_fact_accuracy")
        applied.append("fact accuracy: count distinct verification sources")

    if "ogd_resource" in existing and "raw" not in _table_columns(conn, "ogd_resource"):
        conn.executescript(
            "DROP TABLE IF EXISTS ogd_resource_fts;"
            "DROP TABLE IF EXISTS ogd_resource;"
        )
        applied.append("ogd_resource: rebuilt to store verbatim JSON (resync required)")

    return applied


def init_db(db_path: Path | None = None) -> sqlite3.Connection:
    """Create or upgrade the schema. Idempotent."""
    conn = connect(db_path)
    migrations = _migrate(conn)
    conn.executescript(SCHEMA_PATH.read_text())
    for note in migrations:
        print(f"migration: {note}")
    conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
    return conn


@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """IMMEDIATE so concurrent collectors fail fast instead of mid-write."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    else:
        conn.execute("COMMIT")


def schema_version(conn: sqlite3.Connection) -> int:
    return conn.execute("PRAGMA user_version").fetchone()[0]


__all__ = ["connect", "init_db", "transaction", "schema_version", "SCHEMA_VERSION"]
