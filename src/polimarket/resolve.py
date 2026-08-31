"""Entity resolution across elections.

MyNeta spells the same candidate differently on each election site -- "Madam
Poonamben" and "Poonamben Hematbhai Maadam", or three spellings of "Nangesh
Karsan Jeshabhai". Exact-name matching therefore fails precisely where the
product needs it most: linking a career across elections.

§6 puts entity resolution at 80-92% with "name variants, no unique ID" as the
loss driver. This module supplies the missing identifier.

The strongest available signal is the declared-asset history. ADR's profile
pages list a candidate's declared assets at every past election, so two person
rows that share several exact (year, rupee figure) pairs are the same human --
identical multi-lakh figures across multiple years do not coincide. Name
similarity and the father/husband name corroborate.

Nothing here merges on names alone. A wrong merge attributes one person's
assets and cases to another, which is the defamation exposure §8 ranks first,
so weak evidence produces a review item instead.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from dataclasses import dataclass

from polimarket.collectors.district import names_match
from polimarket.db import repo

# Two shared (year, value) pairs is the auto-merge bar. One pair can happen when
# relatives contest -- inherited or jointly held property produces equal figures.
STRONG_SHARED_POINTS = 2


@dataclass
class Candidate:
    left_id: int
    right_id: int
    left_name: str
    right_name: str
    shared_points: int
    name_similarity: float
    same_father: bool | None
    reason: str

    @property
    def is_strong(self) -> bool:
        if self.shared_points >= STRONG_SHARED_POINTS:
            return True
        # A single shared figure still merges when the names agree and the
        # father/husband name matches -- that is three independent signals.
        return bool(self.shared_points == 1 and self.same_father
                    and self.name_similarity >= 0.6)


def _asset_fingerprints(conn: sqlite3.Connection) -> dict[int, set[tuple[str, float]]]:
    """person_id -> {(year, declared asset value)}"""
    prints: dict[int, set[tuple[str, float]]] = {}
    for row in conn.execute("""
        SELECT subject_id, predicate, value_num FROM fact
        WHERE subject_type='person' AND is_current=1 AND status!='RETRACTED'
          AND predicate LIKE 'declared_total_assets_inr_at_%' AND value_num IS NOT NULL
    """):
        year = row["predicate"].rsplit("_", 1)[-1]
        prints.setdefault(int(row["subject_id"]), set()).add((year, float(row["value_num"])))
    return prints


def find_candidates(conn: sqlite3.Connection) -> list[Candidate]:
    """Propose merges. Read-only."""
    people = {
        int(r["id"]): r for r in conn.execute(
            "SELECT id, canonical_name, father_or_husband_name FROM person WHERE status!='MERGED'")
    }
    prints = _asset_fingerprints(conn)

    # Index by (year, value) so only people sharing a figure are ever compared.
    by_point: dict[tuple[str, float], list[int]] = {}
    for person_id, points in prints.items():
        for point in points:
            by_point.setdefault(point, []).append(person_id)

    pairs: dict[tuple[int, int], int] = {}
    for point, ids in by_point.items():
        if len(ids) < 2 or point[1] == 0:      # a shared zero proves nothing
            continue
        for i, left in enumerate(sorted(ids)):
            for right in sorted(ids)[i + 1:]:
                pairs[(left, right)] = pairs.get((left, right), 0) + 1

    out: list[Candidate] = []
    for (left, right), shared in sorted(pairs.items(), key=lambda kv: -kv[1]):
        if left not in people or right not in people:
            continue
        left_row, right_row = people[left], people[right]
        matched, ratio = names_match(left_row["canonical_name"], right_row["canonical_name"])
        # Form 26's field is "S/o | D/o | W/o", so for a married woman one
        # source may record her father and another her husband. A mismatch is
        # therefore NEUTRAL, never evidence against identity -- it only ever
        # corroborates. (Observed: the MP appears as w/o Permindarkumar on one
        # election site and d/o Hematbhai Maadam on another, with four identical
        # declared-asset figures.) Father names also arrive in spelling variants
        # ("Jeshbhai Nakabhai" / "Jesabhai Nakabhai Nagash"), so a False here
        # frequently just means the transliteration differs.
        fathers = (left_row["father_or_husband_name"], right_row["father_or_husband_name"])
        same_father = None
        if all(fathers):
            same_father = names_match(fathers[0], fathers[1])[0]

        out.append(Candidate(
            left_id=left, right_id=right,
            left_name=left_row["canonical_name"], right_name=right_row["canonical_name"],
            shared_points=shared, name_similarity=ratio, same_father=same_father,
            reason=(f"{shared} identical declared-asset year/value pair(s); "
                    f"name similarity {ratio:.2f}; "
                    f"father/husband {'matches' if same_father else 'differs or unknown'}"),
        ))
    return out


def find_same_election_duplicates(conn: sqlite3.Connection) -> list[Candidate]:
    """Two person rows contesting the SAME election with near-identical names.

    The asset fingerprint cannot reach identities that carry no declared-asset
    history -- an ECI-seeded person, or one created from the expenses page. But
    candidature is unique per (election, person), so two rows in one election
    are two distinct ids. Same election plus a matching name is then a strong
    duplicate signal, while genuinely different candidates in that election have
    dissimilar names and are unaffected.
    """
    rows = conn.execute("""
        SELECT c1.election_id, c1.person_id AS left_id, c2.person_id AS right_id,
               p1.canonical_name AS left_name, p2.canonical_name AS right_name,
               p1.father_or_husband_name AS left_father,
               p2.father_or_husband_name AS right_father
        FROM candidature c1
        JOIN candidature c2 ON c2.election_id = c1.election_id AND c2.person_id > c1.person_id
        JOIN person p1 ON p1.id = c1.person_id AND p1.status != 'MERGED'
        JOIN person p2 ON p2.id = c2.person_id AND p2.status != 'MERGED'
    """).fetchall()

    out: list[Candidate] = []
    for row in rows:
        matched, ratio = names_match(row["left_name"], row["right_name"])
        if not matched and ratio < 0.6:
            continue
        same_father = None
        if row["left_father"] and row["right_father"]:
            same_father = names_match(row["left_father"], row["right_father"])[0]
        out.append(Candidate(
            left_id=int(row["left_id"]), right_id=int(row["right_id"]),
            left_name=row["left_name"], right_name=row["right_name"],
            # Co-occurrence in one election is the evidence here, not shared figures.
            shared_points=STRONG_SHARED_POINTS if matched else 0,
            name_similarity=ratio, same_father=same_father,
            reason=(f"both contested election #{row['election_id']}; "
                    f"name similarity {ratio:.2f}"
                    f"{'; names match on token subset' if matched else ''}"),
        ))
    return out


def merge(conn: sqlite3.Connection, keep_id: int, drop_id: int, *, note: str) -> None:
    """Point drop_id at keep_id. Facts stay put and resolve through the views."""
    if keep_id == drop_id:
        return
    for table in ("candidature", "affidavit", "position_holding", "person_alias",
                  "declared_education", "declared_occupation"):
        conn.execute(f"UPDATE OR IGNORE {table} SET person_id=? WHERE person_id=?",
                     (keep_id, drop_id))
    dropped = conn.execute("SELECT canonical_name FROM person WHERE id=?", (drop_id,)).fetchone()
    if dropped:
        # Keep the spelling the source used -- it is how that source names them.
        repo.add_alias(conn, keep_id, dropped["canonical_name"], "myneta",
                       kind="TRANSLITERATION")
    conn.execute("""UPDATE person SET status='MERGED', merged_into_id=?,
                        updated_at=datetime('now') WHERE id=?""", (keep_id, drop_id))
    _promote_best_name(conn, keep_id)
    repo.queue_review(conn, reason=f"auto-merged person #{drop_id} into #{keep_id}: {note}",
                      subject_type="person", subject_id=keep_id, priority=2)


def _promote_best_name(conn: sqlite3.Connection, person_id: int) -> None:
    """Make the most informative spelling the canonical one.

    The surviving row is chosen by lowest id, which is stable but arbitrary --
    it can leave "Madam Poonamben" as canonical when "Poonamben Hematbhai
    Maadam" is also on file. More name tokens means more specific, so prefer
    that; every variant is kept as an alias regardless.
    """
    row = conn.execute("SELECT canonical_name FROM person WHERE id=?", (person_id,)).fetchone()
    if row is None:
        return
    variants = [row["canonical_name"]] + [
        r["alias"] for r in conn.execute(
            "SELECT alias FROM person_alias WHERE person_id=? AND script='Latn'", (person_id,))
    ]
    # Ignore artefacts like a trailing "Winner" that the source appended.
    variants = [v for v in variants if v and not v.lower().endswith("winner")]
    if not variants:
        return
    best = max(variants, key=lambda v: (len(v.split()), len(v)))
    if best != row["canonical_name"]:
        conn.execute("UPDATE person SET canonical_name=? WHERE id=?", (best, person_id))
        repo.add_alias(conn, person_id, row["canonical_name"], "myneta", kind="OTHER")


def resolve(conn: sqlite3.Connection, *, apply: bool = False) -> dict[str, object]:
    # Two independent strategies: shared declared-asset history, and
    # co-occurrence in one election with a matching name.
    candidates = find_candidates(conn)
    seen_pairs = {(c.left_id, c.right_id) for c in candidates}
    for extra in find_same_election_duplicates(conn):
        if (extra.left_id, extra.right_id) not in seen_pairs:
            candidates.append(extra)
            seen_pairs.add((extra.left_id, extra.right_id))
    strong = [c for c in candidates if c.is_strong]
    weak = [c for c in candidates if not c.is_strong]

    merged = 0
    if apply:
        # Union-find so a three-way spelling collapses to one survivor.
        parent: dict[int, int] = {}

        def root(x: int) -> int:
            while parent.get(x, x) != x:
                x = parent[x]
            return x

        for c in strong:
            a, b = root(c.left_id), root(c.right_id)
            if a == b:
                continue
            keep, drop = min(a, b), max(a, b)   # lowest id survives, stably
            merge(conn, keep, drop, note=c.reason)
            parent[drop] = keep
            merged += 1

    for c in weak:
        repo.queue_review(
            conn, reason=f"possible same person: {c.left_name!r} (#{c.left_id}) / "
                         f"{c.right_name!r} (#{c.right_id}) -- {c.reason}",
            subject_type="person", subject_id=c.left_id, priority=2)

    return {
        "pairs_considered": len(candidates),
        "strong": len(strong),
        "merged": merged,
        "queued_for_review": len(weak),
        "examples": [
            {"a": c.left_name, "b": c.right_name, "shared": c.shared_points,
             "similarity": round(c.name_similarity, 2), "strong": c.is_strong}
            for c in candidates[:10]
        ],
    }
