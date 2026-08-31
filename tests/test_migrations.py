from __future__ import annotations

from pathlib import Path

from polimarket.db import init_db, repo, schema_version, transaction


def test_v9_verification_migration_repairs_false_stamps_and_duplicate_sources(conn):
    path = Path(conn.execute("PRAGMA database_list").fetchone()["file"])
    with transaction(conn):
        conn.execute("DROP INDEX ux_fact_second_source")
        false_stamp = repo.add_fact(
            conn, subject_type="person", subject_id=1,
            predicate="migration_false_stamp", value_text="same",
            source_slug="district_site", observed_at="2026-08-01",
        )
        verified = repo.add_fact(
            conn, subject_type="person", subject_id=1,
            predicate="migration_duplicate_source", value_text="same",
            source_slug="district_site", observed_at="2026-08-01",
        )
        conn.execute(
            "UPDATE fact SET last_verified_at='2026-08-03' WHERE id IN (?,?)",
            (false_stamp, verified),
        )
        corroborating = repo.source_id(conn, "eci_results")
        conn.executemany(
            """INSERT INTO verification
               (fact_id,outcome,method,corroborating_source_id,verified_at)
               VALUES (?,'CONFIRMED','SECOND_SOURCE',?,?)""",
            ((verified, corroborating, "2026-08-02 10:00:00"),
             (verified, corroborating, "2026-08-02 11:00:00")),
        )
        conn.execute("PRAGMA user_version=9")

    upgraded = init_db(path)
    try:
        assert schema_version(upgraded) == 10
        assert upgraded.execute(
            "SELECT last_verified_at FROM fact WHERE id=?", (false_stamp,)
        ).fetchone()[0] is None
        assert upgraded.execute(
            "SELECT last_verified_at FROM fact WHERE id=?", (verified,)
        ).fetchone()[0] == "2026-08-02 11:00:00"
        methods = [row[0] for row in upgraded.execute(
            "SELECT method FROM verification WHERE fact_id=? ORDER BY id", (verified,)
        )]
        assert methods == ["SECOND_SOURCE", "SOURCE_REFETCH"]
        assert upgraded.execute(
            "SELECT verification_count FROM v_fact_accuracy WHERE fact_id=?", (verified,)
        ).fetchone()[0] == 1
        assert upgraded.execute(
            "SELECT 1 FROM sqlite_master WHERE type='index' AND name='ux_fact_second_source'"
        ).fetchone()
    finally:
        upgraded.close()
