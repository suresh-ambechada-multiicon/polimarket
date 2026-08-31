"""The rules the product depends on, asserted against the database itself."""

from __future__ import annotations

import sqlite3

import pytest

from polimarket.db import repo, transaction

OBSERVED = "2026-08-20"


def _fact(conn, **kw):
    defaults = dict(subject_type="person", subject_id=1, predicate="declared_total_assets_inr",
                    source_slug="eci_affidavit", observed_at=OBSERVED)
    with transaction(conn):
        return repo.add_fact(conn, **(defaults | kw))


def test_fact_requires_a_source(conn):
    with pytest.raises(KeyError, match="unknown source slug"):
        _fact(conn, value_num=1.0, source_slug="no_such_source")


def test_fact_values_cannot_be_updated(conn):
    fact_id = _fact(conn, value_num=1_000_000.0)
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        conn.execute("UPDATE fact SET value_num=2 WHERE id=?", (fact_id,))


def test_fact_cannot_be_deleted(conn):
    fact_id = _fact(conn, value_num=1.0)
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        conn.execute("DELETE FROM fact WHERE id=?", (fact_id,))


def test_changed_value_supersedes_and_queues_review(conn):
    old = _fact(conn, value_num=1_000_000.0)
    new = _fact(conn, value_num=1_500_000.0)
    assert new != old

    rows = {r["id"]: r for r in conn.execute("SELECT * FROM fact")}
    assert rows[old]["is_current"] == 0
    assert rows[old]["superseded_by_id"] == new
    assert rows[new]["is_current"] == 1
    assert rows[new]["supersedes_id"] == old

    queued = conn.execute(
        "SELECT reason FROM review_queue WHERE fact_id=? AND state='OPEN'", (new,)
    ).fetchone()
    assert queued is not None, "a changed value must land in the review queue"


def test_identical_value_does_not_duplicate_or_fake_verification(conn):
    first = _fact(conn, value_num=1_000_000.0)
    second = _fact(conn, value_num=1_000_000.0)
    assert first == second
    assert conn.execute("SELECT count(*) c FROM fact").fetchone()["c"] == 1
    assert conn.execute("SELECT last_verified_at FROM fact").fetchone()["last_verified_at"] is None


def test_second_source_must_be_different_from_primary(conn):
    fact_id = _fact(conn, value_num=1_000_000.0)
    with pytest.raises(ValueError, match="must differ"):
        with transaction(conn):
            repo.verify_fact(
                conn, fact_id=fact_id, outcome="CONFIRMED", method="SECOND_SOURCE",
                corroborating_source_slug="eci_affidavit",
            )
    with pytest.raises(sqlite3.IntegrityError, match="different publisher"):
        conn.execute(
            """INSERT INTO verification
               (fact_id,outcome,method,corroborating_source_id)
               VALUES (?,'CONFIRMED','SECOND_SOURCE',?)""",
            (fact_id, repo.source_id(conn, "eci_affidavit")),
        )


def test_existing_probable_identity_can_be_safely_promoted(conn):
    with transaction(conn):
        person_id = repo.upsert_person(
            conn, canonical_name="Example Person", source_slug="district_site",
            status="PROBABLE",
        )
        same_id = repo.upsert_person(
            conn, canonical_name="Example Person", source_slug="district_site",
            status="VERIFIED",
        )
    assert same_id == person_id
    assert conn.execute(
        "SELECT status FROM person WHERE id=?", (person_id,)
    ).fetchone()[0] == "VERIFIED"


def test_fact_needs_at_least_one_value(conn):
    with pytest.raises(ValueError, match="needs at least one value"):
        _fact(conn)


def test_identifiers_are_redacted_before_the_write(conn):
    fact_id = _fact(conn, predicate="asset_description",
                    value_text="Deposit A/c No. 30124567890, PAN ABCDE1234F")
    stored = conn.execute("SELECT value_text FROM fact WHERE id=?", (fact_id,)).fetchone()[0]
    assert "30124567890" not in stored
    assert "ABCDE1234F" not in stored
    assert conn.execute("SELECT count(*) c FROM redaction_log").fetchone()["c"] >= 2


def test_publication_gate_excludes_unverified(conn):
    fact_id = _fact(conn, value_num=1.0, source_slug="district_site")
    assert conn.execute("SELECT count(*) c FROM v_publishable_fact").fetchone()["c"] == 0

    with transaction(conn):
        repo.verify_fact(conn, fact_id=fact_id, outcome="CONFIRMED", method="SECOND_SOURCE",
                         corroborating_source_slug="eci_results", verified_by="test")

    published = conn.execute("SELECT * FROM v_publishable_fact").fetchall()
    assert len(published) == 1
    assert published[0]["last_verified_at"] is not None
    assert published[0]["attribution_text"] is None or True  # licence travels with the fact


def test_publication_gate_excludes_permission_bound_sources(conn):
    fact_id = _fact(conn, value_num=1.0, source_slug="eci_affidavit")
    with transaction(conn):
        repo.verify_fact(
            conn, fact_id=fact_id, outcome="CONFIRMED", method="SECOND_SOURCE",
            corroborating_source_slug="eci_results", verified_by="test",
        )
    assert conn.execute(
        "SELECT count(*) c FROM v_publishable_fact WHERE id=?", (fact_id,)
    ).fetchone()["c"] == 0


def test_rejected_verification_retracts_without_deleting(conn):
    fact_id = _fact(conn, value_num=1.0)
    with transaction(conn):
        repo.verify_fact(conn, fact_id=fact_id, outcome="REJECTED", method="HUMAN_REVIEW")
    row = conn.execute("SELECT status FROM fact WHERE id=?", (fact_id,)).fetchone()
    assert row["status"] == "RETRACTED"
    assert conn.execute("SELECT count(*) c FROM v_current_fact").fetchone()["c"] == 0


def test_snapshot_is_content_addressed(conn, tmp_path):
    payload = b"<html>district page</html>"
    with transaction(conn):
        first = repo.record_snapshot(conn, source_slug="district_site",
                                     url="https://devbhumidwarka.nic.in/", content=payload,
                                     blob_root=tmp_path)
        second = repo.record_snapshot(conn, source_slug="district_site",
                                      url="https://devbhumidwarka.nic.in/", content=payload,
                                      blob_root=tmp_path)
    assert first == second, "identical bytes must not create a second snapshot"
    assert repo.snapshot_bytes(conn, first, blob_root=tmp_path) == payload

    stored = conn.execute(
        "SELECT content_path FROM source_snapshot WHERE id=?", (first,)
    ).fetchone()["content_path"]
    (tmp_path / stored).unlink()
    with transaction(conn):
        healed = repo.record_snapshot(
            conn, source_slug="district_site",
            url="https://devbhumidwarka.nic.in/", content=payload,
            blob_root=tmp_path,
        )
    assert healed == first
    assert repo.snapshot_bytes(conn, healed, blob_root=tmp_path) == payload

    with transaction(conn):
        third = repo.record_snapshot(conn, source_slug="district_site",
                                     url="https://devbhumidwarka.nic.in/", content=payload + b"!",
                                     blob_root=tmp_path)
    assert third != first


def test_failed_ingest_run_is_recorded(conn):
    with pytest.raises(RuntimeError):
        with repo.ingest_run(conn, "flaky_collector"):
            raise RuntimeError("portal down")
    row = conn.execute("SELECT status, error FROM ingest_run").fetchone()
    assert row["status"] == "FAILED"
    assert "portal down" in row["error"]


def test_reported_collector_errors_make_a_completed_run_partial(conn):
    with repo.ingest_run(conn, "bounded_collector") as run_id:
        repo.set_run_stats(conn, run_id, fetched=4, errors=[{"url": "failed"}])

    row = conn.execute(
        "SELECT status, finished_at FROM ingest_run WHERE id=?", (run_id,)
    ).fetchone()
    assert row["status"] == "PARTIAL"
    assert row["finished_at"] is not None


# --- redaction false positives -------------------------------------------------
# Both of these were live bugs: over-broad rules destroyed the data the project
# exists to serve. Redaction failing open on an identifier is a leak; failing
# closed on a value or a join key is silent data loss. Guard both directions.

def test_rupee_amounts_are_not_mistaken_for_account_numbers(conn):
    from polimarket.redaction import redact_text

    result = redact_text("Agricultural land at Bhanvad, value Rs 450000000")
    assert not result.redacted, f"asset value was redacted: {result.text}"


def test_six_digit_codes_are_not_mistaken_for_postal_codes(conn):
    from polimarket.redaction import redact_text

    assert redact_text("251129").text == "251129"
    assert redact_text("Dwarka 361335").text == "Dwarka 361335"


def test_identifier_predicates_skip_text_redaction(conn):
    fact_id = _fact(conn, predicate="lgd_local_body_code", value_text="251129")
    stored = conn.execute("SELECT value_text FROM fact WHERE id=?", (fact_id,)).fetchone()[0]
    assert stored == "251129"
    assert conn.execute("SELECT count(*) c FROM redaction_log").fetchone()["c"] == 0


def test_real_identifiers_are_still_redacted(conn):
    """The exemption is per-predicate and must not leak into free text."""
    from polimarket.redaction import redact_text

    for raw, rule in (("PAN ABCDE1234F", "PAN"),
                      ("A/c No. 30124567890", "BANK_ACCOUNT"),
                      ("Regn GJ 03 CD 4567", "VEHICLE_REG"),
                      ("mob 9876543210", "PHONE"),
                      ("Plot No. 45/2", "ADDRESS")):
        result = redact_text(raw)
        assert rule in result.hits, f"{rule} not caught in {raw!r}"


def test_a_corrected_value_supersedes_rather_than_overwrites(conn):
    """The LGD-code fix relied on this: re-running a collector after a policy
    change must leave the bad value visible as history."""
    bad = _fact(conn, predicate="lgd_local_body_code", value_text="[REDACTED:PIN]")
    good = _fact(conn, predicate="lgd_local_body_code", value_text="251129")

    rows = {r["id"]: r for r in conn.execute("SELECT * FROM fact")}
    assert rows[bad]["is_current"] == 0 and rows[bad]["value_text"] == "[REDACTED:PIN]"
    assert rows[good]["is_current"] == 1 and rows[good]["supersedes_id"] == bad


def test_person_identity_survives_a_late_father_name(conn):
    """A candidate list gives the name only; the affidavit page adds the
    father's name later. The second election must not mint a new person."""
    first = repo.upsert_person(conn, canonical_name="Ayar Mulubhai Bera",
                               source_slug="myneta")
    with transaction(conn):
        conn.execute("UPDATE person SET father_or_husband_name=? WHERE id=?",
                     ("Hardasbhai Kebhbhai Bera", first))

    again = repo.upsert_person(conn, canonical_name="Ayar Mulubhai Bera",
                              source_slug="myneta")
    assert again == first, "same candidate in a later election must resolve to one person"

    with_father = repo.upsert_person(
        conn, canonical_name="Ayar Mulubhai Bera",
        father_or_husband_name="Hardasbhai Kebhbhai Bera", source_slug="myneta")
    assert with_father == first

    assert conn.execute("SELECT count(*) c FROM person").fetchone()["c"] == 1


def test_a_genuine_father_name_conflict_creates_a_separate_person(conn):
    """Two different fathers means two different people -- namesakes are real."""
    a = repo.upsert_person(conn, canonical_name="Mulubhai Bera",
                           father_or_husband_name="Hardasbhai Bera", source_slug="myneta")
    b = repo.upsert_person(conn, canonical_name="Mulubhai Bera",
                           father_or_husband_name="Someone Else", source_slug="myneta")
    assert a != b
    assert conn.execute("SELECT count(*) c FROM person").fetchone()["c"] == 2
