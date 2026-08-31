"""Devbhumi Dwarka baseline (spec §1, §2). Counts are research-verified.

Loading this gives the geography and constituency spine the collectors attach
to, plus one full career record to prove the versioning holds.
"""

from __future__ import annotations

import sqlite3

from polimarket.db import repo

DISTRICT_SOURCE = "district_site"

# Prant -> talukas (spec §1)
PRANTS: dict[str, tuple[str, ...]] = {
    "Khambhalia": ("Khambhaliya", "Bhanvad"),
    "Dwarka": ("Okhamandal", "Kalyanpur"),
}

# taluka -> (gram panchayats, villages). Villages '-' in the spec are unknown, not zero.
TALUKA_COUNTS: dict[str, tuple[int, int | None]] = {
    "Khambhaliya": (86, 93),
    "Kalyanpur": (62, None),
    "Bhanvad": (52, None),
    "Okhamandal": (39, None),
}

# All 6 confirmed. The sixth was §11's open item: LGD lists Raval as a
# Municipality (code 253143, PIN 361325 -- inside the district's PIN range),
# and Raval also appears in the Okhamandal village list and the district's
# Talati-cum-Mantri roster, so it is a real settlement that was upgraded.
# Bhatiya and Mithapur were the other candidates: both are villages here, but
# neither appears in LGD as an urban body.
NAGARPALIKAS: tuple[str, ...] = ("Dwarka", "Salaya", "Khambhaliya", "Bhanvad",
                                 "Okha", "Raval")

CONSTITUENCIES: tuple[dict[str, object], ...] = (
    {"kind": "PC", "number": 12, "name": "Jamnagar"},
    {"kind": "AC", "number": 81, "name": "Khambhaliya", "parent": 12},
    {"kind": "AC", "number": 82, "name": "Dwarka", "parent": 12},
)

# 81-Khambhaliya excludes these Bhanvad villages (spec §2)
AC81_BHANVAD_EXCLUSIONS: tuple[str, ...] = (
    "Manpar", "Jogra", "Chokhanda", "Bhangol", "Bhoria", "Kabarka", "Shedhakhai",
    "Bodki", "Fotdi", "Dharagar", "Krushnagadh", "Vanavad", "Katkola",
)

SEGMENTS: tuple[tuple[int, str, str], ...] = (
    (81, "Khambhaliya", "FULL"),
    (81, "Bhanvad", "PART"),
    (82, "Kalyanpur", "FULL"),
    (82, "Okhamandal", "FULL"),
)

PARTIES: tuple[tuple[str, str, str], ...] = (
    ("BJP", "Bharatiya Janata Party", "NATIONAL"),
    ("INC", "Indian National Congress", "NATIONAL"),
    ("AAP", "Aam Aadmi Party", "NATIONAL"),
    ("IND", "Independent", "INDEPENDENT"),
)

# Reference case: eight consecutive terms, three party affiliations (spec §2).
MANEK_CAREER: tuple[tuple[int, str], ...] = (
    (1990, "IND"), (1995, "IND"), (1998, "IND"), (2002, "INC"),
    (2007, "BJP"), (2012, "BJP"), (2017, "BJP"), (2022, "BJP"),
)


def load(conn: sqlite3.Connection) -> dict[str, int]:
    """Idempotent. Returns a count summary."""
    src = DISTRICT_SOURCE

    state = repo.upsert_geography(conn, level="STATE", name="Gujarat", source_slug=src)
    district = repo.upsert_geography(
        conn, level="DISTRICT", name="Devbhumi Dwarka", source_slug=src, parent_id=state,
        extra={
            "established": "2013-08-15", "carved_from": "Jamnagar",
            "population_2011": 752484, "area_km2": 4051, "hq": "Jamkhambhaliya",
            # 249 (about-district) vs 248 (panchayat list). Open item: reconcile via LGD.
            "villages_claimed": {"about_district": 249, "panchayat_list": 248},
        },
    )

    taluka_ids: dict[str, int] = {}
    for prant, talukas in PRANTS.items():
        prant_id = repo.upsert_geography(
            conn, level="SUBDIVISION", name=prant, source_slug=src, parent_id=district
        )
        for taluka in talukas:
            gp_count, village_count = TALUKA_COUNTS[taluka]
            taluka_ids[taluka] = repo.upsert_geography(
                conn, level="TALUKA", name=taluka, source_slug=src, parent_id=prant_id,
                extra={"gp_count_expected": gp_count, "village_count_expected": village_count},
            )

    for name in NAGARPALIKAS:
        repo.upsert_geography(
            conn, level="NAGARPALIKA", name=name, source_slug=src, parent_id=district
        )

    con_ids: dict[int, int] = {}
    for spec in CONSTITUENCIES:
        parent = con_ids.get(spec.get("parent"))  # type: ignore[arg-type]
        row = conn.execute(
            "SELECT id FROM constituency WHERE kind=? AND state=? AND number=?",
            (spec["kind"], "Gujarat", spec["number"]),
        ).fetchone()
        if row:
            con_ids[spec["number"]] = int(row["id"])  # type: ignore[index]
            continue
        cur = conn.execute(
            """INSERT INTO constituency (kind, number, name, state, parent_pc_id, source_id)
               VALUES (?,?,?,?,?,?)""",
            (spec["kind"], spec["number"], spec["name"], "Gujarat", parent,
             repo.source_id(conn, src)),
        )
        con_ids[spec["number"]] = int(cur.lastrowid)  # type: ignore[index]

    for ac_no, taluka, coverage in SEGMENTS:
        excluded = list(AC81_BHANVAD_EXCLUSIONS) if coverage == "PART" else None
        conn.execute(
            """INSERT OR IGNORE INTO constituency_segment
               (constituency_id, geography_id, coverage, excluded_names, source_id)
               VALUES (?,?,?,?,?)""",
            (con_ids[ac_no], taluka_ids[taluka], coverage,
             None if excluded is None else repo._json(excluded), repo.source_id(conn, src)),
        )

    party_ids = {abbr: repo.upsert_party(conn, abbr, name, src, kind)
                 for abbr, name, kind in PARTIES}

    # --- sitting members (spec §2) -------------------------------------------
    mp_position = repo.upsert_position(
        conn, title="MP", level="UNION", body="Lok Sabha", source_slug=src,
        constituency_id=con_ids[12],
    )
    ac_positions = {
        no: repo.upsert_position(
            conn, title="MLA", level="STATE", body="Gujarat Legislative Assembly",
            source_slug=src, constituency_id=con_ids[no],
        )
        for no in (81, 82)
    }

    maadam = repo.upsert_person(conn, canonical_name="Poonamben Maadam",
                                source_slug=src, gender="F", status="VERIFIED")
    bera = repo.upsert_person(conn, canonical_name="Mulubhai Bera",
                              source_slug=src, gender="M", status="VERIFIED")
    manek = repo.upsert_person(conn, canonical_name="Pabubha Virambha Manek",
                               source_slug=src, gender="M", status="VERIFIED")
    repo.add_alias(conn, manek, "Pabubha Manek", src, kind="SHORT")

    repo.add_holding(conn, person_id=maadam, position_id=mp_position,
                     party_id=party_ids["BJP"], start_date="2024-06-04",
                     how_started="ELECTED", source_slug=src, confidence=0.99,
                     status="VERIFIED")
    repo.add_holding(conn, person_id=bera, position_id=ac_positions[81],
                     party_id=party_ids["BJP"], start_date="2022-12-08",
                     how_started="ELECTED", source_slug=src, confidence=0.99,
                     status="VERIFIED")

    # Eight rows, not one row edited eight times.
    for term, (year, party) in enumerate(MANEK_CAREER, start=1):
        end = None if year == 2022 else f"{MANEK_CAREER[term][0]}-12-01"
        repo.add_holding(
            conn, person_id=manek, position_id=ac_positions[82],
            party_id=party_ids[party], term_no=term, start_date=f"{year}-12-01",
            end_date=end, how_started="ELECTED",
            how_ended=None if end is None else "TERM_END",
            source_slug=src, confidence=0.95, status="VERIFIED",
        )

    return {
        "geography": conn.execute("SELECT count(*) c FROM geography").fetchone()["c"],
        "constituency": conn.execute("SELECT count(*) c FROM constituency").fetchone()["c"],
        "person": conn.execute("SELECT count(*) c FROM person").fetchone()["c"],
        "position_holding": conn.execute("SELECT count(*) c FROM position_holding").fetchone()["c"],
    }


# --------------------------------------------------------------- §2 baseline

# Ranges in the spec are ranges because sources disagree. Store low/high and
# queue the reconciliation rather than picking a number silently.
ELECTIONS: tuple[dict[str, object], ...] = (
    {"kind": "VS", "year": 2022, "ac": 81, "authority": "ECI",
     "electors": 302785, "polling_stations": 338,
     "notes": "polling station count is from 2019, not 2022"},
    {"kind": "VS", "year": 2022, "ac": 82, "authority": "ECI",
     "electors_range": (292843, 295284), "turnout_pct": 61.61},
    {"kind": "LS", "year": 2024, "pc": 12, "authority": "ECI",
     "turnout_pct": 53.36, "polling_stations": 307,
     "notes": "307 polling stations figure is for the 82-Dwarka segment"},
)

RESULTS: tuple[dict[str, object], ...] = (
    {"kind": "VS", "year": 2022, "ac": 81, "name": "Mulubhai Bera", "party": "BJP",
     "votes": 77834, "vote_share": 41.0, "rank": 1, "result": "WON", "margin": 18745},
    {"kind": "VS", "year": 2022, "ac": 81, "name": "Isudan Gadhvi", "party": "AAP",
     "votes": 59089, "rank": 2, "result": "LOST"},
    {"kind": "VS", "year": 2022, "ac": 82, "name": "Pabubha Virambha Manek",
     "party": "BJP", "rank": 1, "result": "WON", "margin": 5327},
    {"kind": "VS", "year": 2022, "ac": 82, "name": "Mulubhai Kandoriya", "party": "INC",
     "rank": 2, "result": "LOST"},
    {"kind": "LS", "year": 2024, "pc": 12, "name": "Poonamben Maadam", "party": "BJP",
     "rank": 1, "result": "WON", "margin": 238008},
    {"kind": "LS", "year": 2024, "pc": 12, "name": "Jp Maraviya", "party": "INC",
     "rank": 2, "result": "LOST"},
)


def load_baseline(conn: sqlite3.Connection) -> dict[str, int]:
    """Elections, results and the electoral metrics from spec §2."""
    src = "eci_results"
    observed = "2026-08-20"  # date the spec verified these against ECI

    def constituency_pk(kind: str, number: int) -> int:
        return int(conn.execute(
            "SELECT id FROM constituency WHERE kind=? AND state='Gujarat' AND number=?",
            (kind, number),
        ).fetchone()["id"])

    election_ids: dict[tuple[str, int, int], int] = {}
    for spec in ELECTIONS:
        number = spec.get("ac") or spec["pc"]
        kind_key = "AC" if "ac" in spec else "PC"
        con_pk = constituency_pk(kind_key, int(number))  # type: ignore[arg-type]
        key = (str(spec["kind"]), int(spec["year"]), con_pk)

        low, high = None, None
        if "electors_range" in spec:
            low, high = spec["electors_range"]  # type: ignore[misc]

        row = conn.execute(
            "SELECT id FROM election WHERE kind=? AND year=? AND constituency_id=?", key
        ).fetchone()
        if row:
            election_ids[key] = int(row["id"])
        else:
            cur = conn.execute(
                """INSERT INTO election (kind, year, constituency_id, authority, electors,
                                         turnout_pct, polling_stations, source_id)
                   VALUES (?,?,?,?,?,?,?,?)""",
                (spec["kind"], spec["year"], con_pk, spec["authority"],
                 spec.get("electors") or low, spec.get("turnout_pct"),
                 spec.get("polling_stations"), repo.source_id(conn, src)),
            )
            election_ids[key] = int(cur.lastrowid)

        eid = election_ids[key]
        if low is not None:
            repo.add_fact(
                conn, subject_type="election", subject_id=eid, predicate="electors_low",
                value_num=float(low), unit="electors", source_slug=src, observed_at=observed,
                confidence=0.7,
                queue_reason=f"sources disagree on electors: {low} vs {high}", priority=2,
            )
            repo.add_fact(
                conn, subject_type="election", subject_id=eid, predicate="electors_high",
                value_num=float(high), unit="electors", source_slug=src,  # type: ignore[arg-type]
                observed_at=observed, confidence=0.7,
            )
        if spec.get("notes"):
            repo.add_fact(
                conn, subject_type="election", subject_id=eid, predicate="caveat",
                value_text=str(spec["notes"]), source_slug="manual", observed_at=observed,
                confidence=0.9,
            )

    for res in RESULTS:
        number = res.get("ac") or res["pc"]
        kind_key = "AC" if "ac" in res else "PC"
        key = (str(res["kind"]), int(res["year"]), constituency_pk(kind_key, int(number)))  # type: ignore[arg-type]
        person_pk = repo.upsert_person(conn, canonical_name=str(res["name"]), source_slug=src)
        party_pk = int(conn.execute(
            "SELECT id FROM party WHERE abbr=?", (res["party"],)
        ).fetchone()["id"])
        conn.execute(
            """INSERT OR IGNORE INTO candidature
               (election_id, person_id, party_id, votes, vote_share, rank, result, margin, source_id)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (election_ids[key], person_pk, party_pk, res.get("votes"), res.get("vote_share"),
             res.get("rank"), res.get("result"), res.get("margin"), repo.source_id(conn, src)),
        )

    return {
        "election": conn.execute("SELECT count(*) c FROM election").fetchone()["c"],
        "candidature": conn.execute("SELECT count(*) c FROM candidature").fetchone()["c"],
        "fact": conn.execute("SELECT count(*) c FROM fact").fetchone()["c"],
    }
