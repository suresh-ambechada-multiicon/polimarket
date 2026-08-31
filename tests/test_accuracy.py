"""Accuracy labelling. §10: never assert a percentage without a source."""

from __future__ import annotations

from polimarket import accuracy
from polimarket.db import repo, transaction

OBSERVED = "2026-08-21"


def _fact(conn, source_slug, predicate="declared_total_assets_inr_at_2022", **kw):
    with transaction(conn):
        return repo.add_fact(conn, subject_type="person", subject_id=1,
                             predicate=predicate, source_slug=source_slug,
                             observed_at=OBSERVED, value_num=1000.0, **kw)


def test_no_source_claims_a_measured_accuracy_it_cannot_cite(conn):
    """Every assessment must state a basis; a bare number is not allowed."""
    with transaction(conn):
        accuracy.load(conn)
    rows = conn.execute("""SELECT s.slug, a.measured_accuracy, a.accuracy_basis,
                                  a.accuracy_evidence
                           FROM source_accuracy a JOIN source s ON s.id=a.source_id""").fetchall()
    assert rows
    for row in rows:
        assert row["accuracy_basis"], f"{row['slug']} has no accuracy basis"
        if row["measured_accuracy"] is not None:
            assert row["accuracy_evidence"], (
                f"{row['slug']} asserts {row['measured_accuracy']} with no evidence")


def test_every_registered_source_is_assessed(conn):
    with transaction(conn):
        accuracy.load(conn)
    missing = [r["slug"] for r in conn.execute(
        """SELECT s.slug FROM source s LEFT JOIN source_accuracy a ON a.source_id=s.id
           WHERE a.source_id IS NULL""")]
    assert missing == [], f"unassessed sources: {missing}"


def test_an_affidavit_figure_is_labelled_declared_not_verified(conn):
    """ECI publishes affidavits faithfully; it does not verify their contents."""
    with transaction(conn):
        accuracy.load(conn)
    fact_id = _fact(conn, "eci_affidavit")
    row = conn.execute("SELECT accuracy_label, self_attested FROM v_fact_accuracy WHERE fact_id=?",
                       (fact_id,)).fetchone()
    assert row["self_attested"] == 1
    assert row["accuracy_label"] == "DECLARED_UNVERIFIED"


def test_myneta_carries_transcription_risk_on_top_of_self_attestation(conn):
    with transaction(conn):
        accuracy.load(conn)
    fact_id = _fact(conn, "myneta")
    row = conn.execute("""SELECT source_tier, transcription_risk, accuracy_label, caveat
                          FROM v_fact_accuracy WHERE fact_id=?""", (fact_id,)).fetchone()
    assert row["source_tier"] == "STATUTORY_MIRROR"
    assert row["transcription_risk"] == "MEDIUM"
    assert row["accuracy_label"] == "DECLARED_UNVERIFIED"
    assert "Corroborate" in row["caveat"]


def test_an_official_non_attested_source_is_not_marked_declared(conn):
    with transaction(conn):
        accuracy.load(conn)
    fact_id = _fact(conn, "eci_results", predicate="votes_polled_at_2022")
    row = conn.execute("SELECT accuracy_label FROM v_fact_accuracy WHERE fact_id=?",
                       (fact_id,)).fetchone()
    assert row["accuracy_label"] == "OFFICIAL_SINGLE_SOURCE"


def test_nothing_reads_as_verified_without_a_recorded_verification(conn):
    with transaction(conn):
        accuracy.load(conn)
    fact_id = _fact(conn, "myneta")
    assert conn.execute("SELECT accuracy_label FROM v_fact_accuracy WHERE fact_id=?",
                        (fact_id,)).fetchone()["accuracy_label"] != "VERIFIED_MULTI_SOURCE"

    with transaction(conn):
        repo.verify_fact(conn, fact_id=fact_id, outcome="CONFIRMED",
                         method="SECOND_SOURCE", corroborating_source_slug="eci_affidavit")
    row = conn.execute("""SELECT accuracy_label, verification_count
                          FROM v_fact_accuracy WHERE fact_id=?""", (fact_id,)).fetchone()
    assert row["accuracy_label"] == "VERIFIED_MULTI_SOURCE"
    assert row["verification_count"] == 1


def test_an_unassessed_source_is_labelled_as_such_not_assumed_good(conn):
    fact_id = _fact(conn, "myneta")   # accuracy.load deliberately NOT called
    row = conn.execute("SELECT accuracy_label FROM v_fact_accuracy WHERE fact_id=?",
                       (fact_id,)).fetchone()
    assert row["accuracy_label"] == "UNASSESSED_SOURCE"


def test_the_excluded_electoral_roll_records_why_accuracy_is_moot(conn):
    with transaction(conn):
        accuracy.load(conn)
    row = conn.execute("""SELECT a.caveat FROM source_accuracy a JOIN source s ON s.id=a.source_id
                          WHERE s.slug='electoral_rolls_gujarat'""").fetchone()
    assert "must not be ingested" in row["caveat"]
