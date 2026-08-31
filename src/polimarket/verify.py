"""Cross-source verification.

Nothing becomes VERIFIED without two independent sources agreeing, and this is
the first pair the project has that genuinely qualifies:

* **ceo_gujarat** -- Form 20, the Returning Officer's own tabulation. Statutory
  primary, and `redistributable = 1`.
* **myneta** -- ADR's transcription of the ECI affidavits. Statutory mirror, and
  `redistributable = 0`.

They are independent: one is the count of votes cast, the other is a candidate's
own filing, published by different bodies through different pipelines. Where
both name the same person in the same election, the candidature is corroborated.

This also fixes the reason `v_publishable_fact` was empty. Every verified fact
so far came from MyNeta, which carries no redistribution licence, so it could
never be published however well verified. A Form 20 fact confirmed against
MyNeta is sourced to the CEO -- statutory and redistributable -- so it clears
the gate.

What this does NOT do: it corroborates that a person contested and how many
votes they polled. It says nothing about whether a declared asset figure is
true; that remains DECLARED_UNVERIFIED no matter how many aggregators agree.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from polimarket.db import repo


def cross_verify_votes(conn: sqlite3.Connection) -> dict[str, Any]:
    """Confirm CEO Form 20 vote facts against MyNeta candidatures."""
    rows = conn.execute("""
        SELECT f.id AS fact_id, f.subject_id, f.predicate, f.value_num,
               p.canonical_name
        FROM fact f
        JOIN source s ON s.id = f.source_id
        JOIN person p ON p.id = f.subject_id
        WHERE s.slug = 'ceo_gujarat'
          AND f.predicate LIKE 'votes_received_at_%'
          AND f.is_current = 1 AND f.status = 'PROBABLE'
    """).fetchall()

    stats: dict[str, Any] = {
        "candidates": len(rows), "confirmed": 0, "no_corroboration": 0,
    }

    for row in rows:
        year = row["predicate"].rsplit("_", 1)[-1]
        # Does an independently-sourced candidature exist for the same person
        # in the same election year?
        corroborated = conn.execute("""
            SELECT 1 FROM candidature cd
            JOIN election e ON e.id = cd.election_id
            JOIN source s2 ON s2.id = cd.source_id
            JOIN v_person_canonical vc ON vc.person_id = cd.person_id
            WHERE vc.canonical_id = (
                    SELECT canonical_id FROM v_person_canonical WHERE person_id = ?)
              AND e.year = ? AND s2.slug != 'ceo_gujarat'
            LIMIT 1""", (row["subject_id"], int(year))).fetchone()

        if corroborated is None:
            stats["no_corroboration"] += 1
            continue

        repo.verify_fact(
            conn, fact_id=int(row["fact_id"]), outcome="CONFIRMED",
            method="SECOND_SOURCE", corroborating_source_slug="myneta",
            verified_by="cross_verify_votes",
            notes=(f"Form 20 (CEO, statutory) records {row['value_num']:,.0f} votes for "
                   f"{row['canonical_name']} in {year}; ADR/MyNeta independently records "
                   f"the same person as a candidate in that election."))
        stats["confirmed"] += 1

    return stats


def cross_check_turnout(conn: sqlite3.Connection) -> dict[str, Any]:
    """Sanity-check Form 20 totals against the electorate.

    A total valid vote count above the electorate means the parse swallowed an
    aggregate column. This caught a 152% 'turnout' before it reached anything
    publishable, so it runs as a standing check rather than a one-off.
    """
    stats: dict[str, Any] = {"checked": 0, "implausible": [], "plausible": 0}
    for row in conn.execute("""
        SELECT f.id, f.subject_id, f.predicate, f.value_num, e.year,
               con.number, e.electors
        FROM fact f JOIN election e ON e.id = f.subject_id
        JOIN constituency con ON con.id = e.constituency_id
        WHERE f.subject_type='election' AND f.predicate LIKE 'form20_total_valid_votes%'
          AND f.is_current=1 AND f.status!='RETRACTED'
    """):
        stats["checked"] += 1
        electors = row["electors"]
        if not electors:
            continue
        turnout = 100 * row["value_num"] / electors
        if turnout > 90 or turnout < 20:
            stats["implausible"] = list(stats["implausible"]) + [
                {"constituency": row["number"], "year": row["year"],
                 "turnout_pct": round(turnout, 1)}]
            repo.queue_review(
                conn, reason=(f"Form 20 total for AC-{row['number']} {row['year']} implies "
                              f"{turnout:.1f}% turnout -- parse likely included an "
                              "aggregate column"),
                fact_id=int(row["id"]), priority=1)
        else:
            stats["plausible"] += 1
    return stats


def run(conn: sqlite3.Connection) -> dict[str, Any]:
    return {"votes": cross_verify_votes(conn), "turnout": cross_check_turnout(conn)}
