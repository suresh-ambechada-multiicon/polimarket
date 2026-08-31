"""The seeded baseline is the schema's acceptance test (spec §2, §9)."""

from __future__ import annotations

import json

from polimarket.db import repo, transaction


def test_manek_career_survives_as_eight_distinct_terms(seeded):
    rows = seeded.execute(
        "SELECT * FROM v_career WHERE canonical_name='Pabubha Virambha Manek'"
    ).fetchall()
    assert len(rows) == 8, "eight consecutive terms must be eight rows, not one edited row"
    assert [r["party"] for r in rows] == ["IND"] * 3 + ["INC"] + ["BJP"] * 4
    assert rows[-1]["end_date"] is None, "the sitting term is open-ended"
    assert [r["term_no"] for r in rows] == list(range(1, 9))


def test_gram_panchayats_are_not_villages(seeded):
    talukas = seeded.execute(
        "SELECT name, extra FROM geography WHERE level='TALUKA'"
    ).fetchall()
    counts = {r["name"]: json.loads(r["extra"]) for r in talukas}
    assert sum(c["gp_count_expected"] for c in counts.values()) == 239
    khambhaliya = counts["Khambhaliya"]
    assert khambhaliya["gp_count_expected"] != khambhaliya["village_count_expected"]


def test_village_count_conflict_is_recorded_not_resolved(seeded):
    extra = json.loads(seeded.execute(
        "SELECT extra FROM geography WHERE level='DISTRICT'"
    ).fetchone()["extra"])
    assert extra["villages_claimed"] == {"about_district": 249, "panchayat_list": 248}


def test_ac81_records_its_partial_bhanvad_coverage(seeded):
    row = seeded.execute(
        """SELECT cs.coverage, cs.excluded_names FROM constituency_segment cs
           JOIN constituency c ON c.id=cs.constituency_id
           JOIN geography g ON g.id=cs.geography_id
           WHERE c.number=81 AND g.name='Bhanvad'"""
    ).fetchone()
    assert row["coverage"] == "PART"
    assert len(json.loads(row["excluded_names"])) == 13


def test_local_body_elections_would_be_attributed_to_sec(seeded):
    """ECI covers LS/VS only. Local bodies are the State Election Commission."""
    assert all(r["authority"] == "ECI" for r in seeded.execute(
        "SELECT authority FROM election WHERE kind IN ('LS','VS')"))
    sec = seeded.execute("SELECT is_statutory FROM source WHERE slug='gujarat_sec'").fetchone()
    assert sec["is_statutory"] == 1


def test_disputed_elector_count_is_stored_as_a_range_with_review(seeded):
    facts = {r["predicate"]: r["value_num"] for r in seeded.execute(
        "SELECT predicate, value_num FROM v_current_fact WHERE predicate LIKE 'electors_%'")}
    assert facts == {"electors_low": 292843.0, "electors_high": 295284.0}
    assert seeded.execute(
        "SELECT count(*) c FROM review_queue WHERE reason LIKE '%electors%'"
    ).fetchone()["c"] == 1


def test_seed_is_idempotent(seeded):
    before = {t: seeded.execute(f"SELECT count(*) c FROM {t}").fetchone()["c"]
              for t in ("geography", "person", "position_holding", "election",
                        "candidature", "fact")}
    from polimarket.seed import dwarka
    with transaction(seeded):
        dwarka.load(seeded)
        dwarka.load_baseline(seeded)
    after = {t: seeded.execute(f"SELECT count(*) c FROM {t}").fetchone()["c"] for t in before}
    assert before == after
