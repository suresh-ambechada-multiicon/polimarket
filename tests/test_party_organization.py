from __future__ import annotations

import json

from polimarket.collectors import party_organization
from polimarket.db import repo, transaction
from polimarket.seed import dwarka
from polimarket.web import render


def _snapshot(conn, source: str, url: str, label: str) -> int:
    return repo.record_snapshot(
        conn,
        source_slug=source,
        url=url,
        content=f"fixture:{label}".encode(),
        http_status=200,
        media_type="text/html",
    )


def _evidence(conn) -> dict[str, int]:
    pages = {page.key: page for page in party_organization.PAGES}
    return {
        key: _snapshot(conn, pages[key].source_slug, pages[key].url, key)
        for key in (
            "appointment_2023",
            "reappointment_2025",
            "current_2026_aajkaal",
            "current_2026_sanj",
        )
    }


def test_wordpress_json_text_is_decoded_before_marker_checks():
    content = json.dumps(
        {"title": {"rendered": "દેવભૂમિ દ્વારકા"},
         "content": {"rendered": "<p>નવનિયુક્ત હોદ્દેદારો</p>"}},
        ensure_ascii=True,
    ).encode()
    assert "દેવભૂમિ દ્વારકા" in party_organization._page_text(content)
    assert "નવનિયુક્ત હોદ્દેદારો" in party_organization._page_text(content)


def test_mayur_gadhvi_loads_as_verified_current_party_officeholder(conn):
    with transaction(conn):
        dwarka.load(conn)
        snapshots = _evidence(conn)
        result = party_organization.load_mayur_gadhvi(conn, snapshots)

    person = conn.execute(
        "SELECT canonical_name,status FROM person WHERE id=?", (result["person_id"],)
    ).fetchone()
    assert tuple(person) == ("Mayurbhai Rambhai Gadhvi", "VERIFIED")

    holding = conn.execute(
        """SELECT title,level,body,party,start_date,status,last_checked_at,
                  last_verified_at,verification_count,freshness
           FROM v_current_officeholder WHERE holding_id=?""",
        (result["current_holding_id"],),
    ).fetchone()
    assert holding["title"] == "District President"
    assert holding["level"] == "PARTY_ORG"
    assert holding["party"] == "BJP"
    assert holding["start_date"] == "2025-03-06"
    assert holding["status"] == "VERIFIED"
    assert holding["last_checked_at"] == "2026-08-10"
    assert holding["last_verified_at"] is not None
    assert holding["verification_count"] == 1
    assert holding["freshness"] == "CURRENT"

    fact = conn.execute(
        """SELECT f.status,a.verification_count,a.accuracy_label
           FROM fact f JOIN v_fact_accuracy a ON a.fact_id=f.id
           WHERE f.subject_id=? AND f.predicate='current_party_role'""",
        (result["person_id"],),
    ).fetchone()
    assert fact["status"] == "VERIFIED"
    assert fact["verification_count"] == 1
    assert fact["accuracy_label"] == "VERIFIED_MULTI_SOURCE"


def test_mayur_gadhvi_loader_is_idempotent_and_links_official_member_reports(conn):
    with transaction(conn):
        dwarka.load(conn)
        snapshots = _evidence(conn)
        for index, url in enumerate(party_organization.DP_MEMBER_URLS):
            _snapshot(conn, "district_panchayat", url, f"district-report-{index}")
        first = party_organization.load_mayur_gadhvi(conn, snapshots)
        refreshed = dict(snapshots)
        refreshed["current_2026_sanj"] = _snapshot(
            conn,
            "sanj_samachar",
            next(p.url for p in party_organization.PAGES if p.key == "current_2026_sanj"),
            "same-article-with-dynamic-page-chrome",
        )
        second = party_organization.load_mayur_gadhvi(conn, refreshed)

    assert first["person_id"] == second["person_id"]
    assert conn.execute(
        "SELECT count(*) FROM person WHERE canonical_name='Mayurbhai Rambhai Gadhvi'"
    ).fetchone()[0] == 1
    assert conn.execute(
        "SELECT count(*) FROM holding_verification WHERE holding_id=?",
        (first["current_holding_id"],),
    ).fetchone()[0] == 1
    member = conn.execute(
        """SELECT ph.status,count(hv.id) checks
           FROM position_holding ph JOIN position p ON p.id=ph.position_id
           LEFT JOIN holding_verification hv ON hv.holding_id=ph.id
           WHERE ph.person_id=? AND p.body='Devbhumi Dwarka District Panchayat'
           GROUP BY ph.id""",
        (first["person_id"],),
    ).fetchone()
    assert member["status"] == "VERIFIED"
    assert member["checks"] == 1
    assert conn.execute(
        "SELECT method FROM holding_verification WHERE holding_id=(SELECT ph.id "
        "FROM position_holding ph JOIN position p ON p.id=ph.position_id "
        "WHERE ph.person_id=? AND p.body='Devbhumi Dwarka District Panchayat')",
        (first["person_id"],),
    ).fetchone()[0] == "SOURCE_REFETCH"


def test_restricted_party_evidence_is_not_in_publication_view(conn):
    with transaction(conn):
        dwarka.load(conn)
        result = party_organization.load_mayur_gadhvi(conn, _evidence(conn))

    assert conn.execute(
        "SELECT count(*) FROM v_publishable_officeholder WHERE holding_id=?",
        (result["current_holding_id"],),
    ).fetchone()[0] == 0


def test_political_structure_and_alias_search_surface_mayur(conn):
    with transaction(conn):
        dwarka.load(conn)
        result = party_organization.load_mayur_gadhvi(conn, _evidence(conn))
    db_path = conn.execute("PRAGMA database_list").fetchone()["file"]

    status, structure = render("/", {}, db_path)
    assert status == 200
    assert "Mayurbhai Rambhai Gadhvi" in structure
    assert "District President" in structure
    assert "Bharatiya Janata Party — Devbhumi Dwarka District" in structure
    assert "VERIFIED" in structure and "CURRENT" in structure
    assert "Independently verified</span>" in structure

    status, search = render("/people", {"q": ["Mayur Gadhvi"]}, db_path)
    assert status == 200
    assert f'/people/{result["person_id"]}' in search

    status, detail = render(f'/people/{result["person_id"]}', {}, db_path)
    assert status == 200
    assert "2025-03-06" in detail
    assert "current_party_role" not in detail  # labels are human-readable
    assert "Current Party Role" in detail
