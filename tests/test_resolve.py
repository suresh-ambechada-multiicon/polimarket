"""Cross-election entity resolution."""

from __future__ import annotations

from polimarket.db import repo, transaction
from polimarket.resolve import find_candidates, resolve

OBSERVED = "2026-08-21"


def _person(conn, name, father=None):
    return repo.upsert_person(conn, canonical_name=name, father_or_husband_name=father,
                              source_slug="myneta")


def _assets(conn, person_id, points):
    for year, value in points.items():
        repo.add_fact(conn, subject_type="person", subject_id=person_id,
                      predicate=f"declared_total_assets_inr_at_{year}",
                      value_num=float(value), unit="INR", source_slug="myneta",
                      observed_at=OBSERVED)


def test_identical_asset_history_links_two_spellings(conn):
    with transaction(conn):
        a = _person(conn, "Madam Poonamben", "Permindarkumar")
        b = _person(conn, "Poonamben Hematbhai Maadam", "Shri Hematbhai Maadam")
        points = {2012: 159976924, 2014: 174372249, 2019: 427331034, 2024: 1477002341}
        _assets(conn, a, points)
        _assets(conn, b, points)

    cands = find_candidates(conn)
    assert len(cands) == 1
    assert cands[0].shared_points == 4
    # Form 26's field is "S/o|D/o|W/o", so father-vs-husband disagreement must
    # not veto a merge backed by four identical figures.
    assert cands[0].same_father is False
    assert cands[0].is_strong


def test_a_single_shared_figure_alone_is_not_enough(conn):
    """Relatives share inherited or jointly held property."""
    with transaction(conn):
        a = _person(conn, "Ramesh Patel")
        b = _person(conn, "Suresh Patel")
        _assets(conn, a, {2017: 5000000})
        _assets(conn, b, {2017: 5000000})

    cands = find_candidates(conn)
    assert len(cands) == 1
    assert cands[0].shared_points == 1
    assert not cands[0].is_strong, "one shared figure between different names must not auto-merge"


def test_one_figure_plus_matching_name_and_father_is_enough(conn):
    with transaction(conn):
        a = _person(conn, "Nangesh Karsan Jeshabhai", "Jeshbhai Nekabhai")
        b = _person(conn, "Nagash Karsan Jeshabhai", "Jeshbhai Nekabhai")
        _assets(conn, a, {2017: 526000})
        _assets(conn, b, {2017: 526000})

    cand = find_candidates(conn)[0]
    assert cand.shared_points == 1 and cand.same_father is True
    assert cand.is_strong


def test_a_shared_zero_proves_nothing(conn):
    with transaction(conn):
        a = _person(conn, "Candidate A")
        b = _person(conn, "Candidate B")
        _assets(conn, a, {2017: 0})
        _assets(conn, b, {2017: 0})
    assert find_candidates(conn) == []


def test_weak_pairs_are_queued_not_merged(conn):
    with transaction(conn):
        a = _person(conn, "Ramesh Patel")
        b = _person(conn, "Suresh Patel")
        _assets(conn, a, {2017: 5000000})
        _assets(conn, b, {2017: 5000000})

    with transaction(conn):
        stats = resolve(conn, apply=True)
    assert stats["merged"] == 0
    assert stats["queued_for_review"] == 1
    assert conn.execute("SELECT count(*) c FROM person WHERE status='MERGED'").fetchone()["c"] == 0
    queued = conn.execute("SELECT reason FROM review_queue WHERE state='OPEN'").fetchone()
    assert "possible same person" in queued["reason"]


def test_a_three_way_spelling_group_collapses_to_one(conn):
    with transaction(conn):
        ids = [_person(conn, n, "Jeshbhai Nekabhai") for n in
               ("Nangesh Karsan Jeshabhai", "Nagash Karshanbhai Jeshabhai",
                "Nagash Karashanbhai Jeshabhai")]
        for pid in ids:
            _assets(conn, pid, {2017: 526000, 2019: 1928903, 2022: 2452100})

    with transaction(conn):
        resolve(conn, apply=True)

    survivors = conn.execute(
        "SELECT id, canonical_name FROM person WHERE status!='MERGED'").fetchall()
    assert len(survivors) == 1, "three spellings must collapse to a single identity"
    # The most informative spelling wins, and every variant survives as an alias.
    aliases = {r["alias"] for r in conn.execute(
        "SELECT alias FROM person_alias WHERE person_id=?", (survivors[0]["id"],))}
    assert len(aliases) >= 3


def test_merged_identity_still_resolves_its_facts(conn):
    with transaction(conn):
        a = _person(conn, "Madam Poonamben")
        b = _person(conn, "Poonamben Hematbhai Maadam")
        _assets(conn, a, {2012: 159976924, 2014: 174372249})
        _assets(conn, b, {2012: 159976924, 2014: 174372249})
    with transaction(conn):
        resolve(conn, apply=True)

    rows = conn.execute("""SELECT canonical_name, predicate, value_num FROM v_person_fact
                           WHERE predicate LIKE 'declared_total_assets%'
                           ORDER BY predicate""").fetchall()
    assert len(rows) == 2, "the two identities' duplicate facts must collapse on read"
    assert {r["canonical_name"] for r in rows} == {"Poonamben Hematbhai Maadam"}


def test_a_multi_hop_merge_chain_does_not_duplicate_facts(conn):
    """A->B->C: the recursive resolver emits every hop, so without filtering to
    the end of the chain each fact joins once per hop and the "deduped" views
    silently double."""
    with transaction(conn):
        a = _person(conn, "Madam Poonamben")
        b = _person(conn, "Poonamben Maadam")
        c = _person(conn, "Poonamben Hematbhai Maadam")
        for pid in (a, b, c):
            _assets(conn, pid, {2019: 427331034, 2024: 1477002341})

    with transaction(conn):
        resolve(conn, apply=True)

    survivors = conn.execute(
        "SELECT id FROM person WHERE status!='MERGED'").fetchall()
    assert len(survivors) == 1

    rows = conn.execute("""SELECT predicate, value_num, count(*) n FROM v_person_fact
                           GROUP BY predicate, value_num""").fetchall()
    assert all(r["n"] == 1 for r in rows), "merge-chain hops duplicated facts"
    assert len(rows) == 2

    # every hop must still resolve to the single survivor
    mapped = conn.execute("SELECT count(DISTINCT canonical_id) c FROM v_person_canonical").fetchone()
    assert mapped["c"] == 1


def test_same_election_duplicates_are_found_without_asset_history(conn):
    """An ECI-seeded identity carries no declared assets, so the fingerprint
    strategy cannot reach it -- co-occurrence in one election can."""
    from polimarket.resolve import find_same_election_duplicates

    with transaction(conn):
        con = conn.execute(
            """INSERT INTO constituency (kind, number, name, state, source_id)
               VALUES ('AC', 81, 'Khambhaliya', 'Gujarat',
                       (SELECT id FROM source WHERE slug='myneta'))""").lastrowid
        election = conn.execute(
            """INSERT INTO election (kind, year, constituency_id, authority, source_id)
               VALUES ('VS', 2022, ?, 'ECI', (SELECT id FROM source WHERE slug='myneta'))""",
            (con,)).lastrowid
        seeded = _person(conn, "Mulubhai Bera")
        scraped = _person(conn, "Ayar Mulubhai Hardasbhai Bera")
        other = _person(conn, "Isudan Gadhvi")
        for pid in (seeded, scraped, other):
            conn.execute("""INSERT INTO candidature (election_id, person_id, source_id)
                            VALUES (?,?,(SELECT id FROM source WHERE slug='myneta'))""",
                         (election, pid))

    pairs = find_same_election_duplicates(conn)
    names = {frozenset((p.left_name, p.right_name)) for p in pairs if p.is_strong}
    assert frozenset(("Mulubhai Bera", "Ayar Mulubhai Hardasbhai Bera")) in names
    # a genuinely different candidate in the same election must not be swept in
    assert not any("Isudan Gadhvi" in (p.left_name, p.right_name)
                   for p in pairs if p.is_strong)
