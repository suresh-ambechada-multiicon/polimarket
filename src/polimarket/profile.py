"""Person profile -- assemble scattered facts into something a human can read.

The database stores atomised, provenance-carrying facts, which is right for
correctness and useless for reading. `polimarket profile <name>` composes them
into a career and financial picture, and shows the accuracy label beside every
figure so nothing reads as more certain than it is.
"""

from __future__ import annotations

import sqlite3
from typing import Any


def find_person(conn: sqlite3.Connection, needle: str) -> tuple[int, str] | None:
    """Resolve a search string to one person.

    Ranked by DEPTH of record, not by name length. Ordering by the shortest
    matching name returned a gram-panchayat sarpanch for "Pabubha" ahead of the
    eight-term MLA -- with ~1,700 people now loaded, mostly single-line roster
    entries, the person with an actual electoral record is almost always the one
    being asked about.
    """
    row = conn.execute(
        """SELECT vp.canonical_id, vp.canonical_name,
                  (SELECT count(*) FROM candidature cd
                    JOIN v_person_canonical v2 ON v2.person_id = cd.person_id
                    WHERE v2.canonical_id = vp.canonical_id) AS contests,
                  (SELECT count(*) FROM affidavit a
                    JOIN v_person_canonical v3 ON v3.person_id = a.person_id
                    WHERE v3.canonical_id = vp.canonical_id) AS affidavits
           FROM v_person_canonical vp
           LEFT JOIN person_alias al ON al.person_id = vp.person_id
           WHERE vp.canonical_name LIKE ? OR al.alias LIKE ?
           GROUP BY vp.canonical_id
           ORDER BY contests DESC, affidavits DESC, length(vp.canonical_name)
           LIMIT 1""",
        (f"%{needle}%", f"%{needle}%")).fetchone()
    return (int(row["canonical_id"]), row["canonical_name"]) if row else None


def build(conn: sqlite3.Connection, person_id: int) -> dict[str, Any]:
    person = conn.execute("SELECT * FROM person WHERE id=?", (person_id,)).fetchone()
    ids = [int(r["person_id"]) for r in conn.execute(
        "SELECT person_id FROM v_person_canonical WHERE canonical_id=?", (person_id,))] or [person_id]
    marks = ",".join("?" * len(ids))

    aliases = [r["alias"] for r in conn.execute(
        f"SELECT DISTINCT alias FROM person_alias WHERE person_id IN ({marks})", ids)]

    # One row per (election, seat): a merged person otherwise repeats each
    # contest once per source identity.
    elections = conn.execute(
        f"""SELECT e.kind, e.year, con.kind ck, con.number, con.name cname,
                   pt.abbr party, max(cd.votes) votes, max(cd.result) result,
                   max(cd.margin) margin
            FROM candidature cd
            JOIN election e ON e.id = cd.election_id
            JOIN constituency con ON con.id = e.constituency_id
            LEFT JOIN party pt ON pt.id = cd.party_id
            WHERE cd.person_id IN ({marks})
            GROUP BY e.year, con.number
            ORDER BY e.year""", ids).fetchall()

    holdings = conn.execute(
        f"""SELECT DISTINCT pos.title, pos.body, pt.abbr party, ph.start_date, ph.end_date,
                   ph.term_no, ph.status
            FROM position_holding ph
            JOIN position pos ON pos.id = ph.position_id
            LEFT JOIN party pt ON pt.id = ph.party_id
            WHERE ph.person_id IN ({marks}) ORDER BY ph.start_date""", ids).fetchall()

    money = conn.execute(
        f"""SELECT DISTINCT predicate, value_num, accuracy_label, source_slug, status
            FROM v_fact_accuracy
            WHERE subject_type='person' AND subject_id IN ({marks}) AND is_current=1
              AND status != 'RETRACTED'
              AND (predicate LIKE 'declared_total_assets_inr_at_%'
                   OR predicate LIKE 'declared_total_liabilities_inr_at_%'
                   OR predicate LIKE 'declared_election_expenses_inr_at_%')
            ORDER BY predicate""", ids).fetchall()

    attrs = conn.execute(
        f"""SELECT DISTINCT predicate, value_text, value_num, accuracy_label
            FROM v_fact_accuracy
            WHERE subject_type='person' AND subject_id IN ({marks}) AND is_current=1
              AND status != 'RETRACTED'
              AND (predicate LIKE 'declared_education%' OR predicate LIKE 'declared_age%'
                   OR predicate LIKE 'declared_income_source%'
                   OR predicate LIKE 'declared_pending_cases%'
                   OR predicate LIKE 'local_body_role%')
            ORDER BY predicate""", ids).fetchall()

    cases = conn.execute(
        f"""SELECT e.year, dc.kind, dc.court, dc.case_no, dc.sections, dc.framed_on
            FROM declared_case dc
            JOIN affidavit a ON a.id = dc.affidavit_id
            JOIN election e ON e.id = a.election_id
            WHERE a.person_id IN ({marks}) ORDER BY e.year""", ids).fetchall()

    assets = conn.execute(
        f"""SELECT DISTINCT e.year, da.relation, da.mobility, da.category, da.value_inr
            FROM declared_asset da
            JOIN affidavit a ON a.id = da.affidavit_id
            JOIN election e ON e.id = a.election_id
            WHERE a.person_id IN ({marks}) AND da.value_inr IS NOT NULL
            ORDER BY e.year, da.value_inr DESC""", ids).fetchall()

    return {"person": person, "aliases": aliases, "elections": elections,
            "holdings": holdings, "money": money, "attrs": attrs,
            "cases": cases, "assets": assets, "identities": len(ids)}


def render(data: dict[str, Any]) -> str:
    p = data["person"]
    out: list[str] = []
    add = out.append

    add("=" * 78)
    add(f"  {p['canonical_name']}")
    bits = []
    if p["father_or_husband_name"]:
        bits.append(f"s/o|w/o {p['father_or_husband_name']}")
    if p["gender"]:
        bits.append({"M": "male", "F": "female"}.get(p["gender"], p["gender"]))
    if bits:
        add(f"  {' · '.join(bits)}")
    if data["aliases"]:
        add(f"  also recorded as: {', '.join(sorted(set(data['aliases']))[:6])}")
    if data["identities"] > 1:
        add(f"  ({data['identities']} source identities merged)")
    add("=" * 78)

    if data["holdings"]:
        add("\nOFFICE HELD")
        for h in data["holdings"]:
            span = f"{(h['start_date'] or '?')[:4]}-{(h['end_date'] or 'present')[:4]}"
            term = f" term {h['term_no']}" if h["term_no"] else ""
            add(f"  {span:14} {h['title']:<26} {h['party'] or '-':5}{term}  [{h['status']}]")

    if data["elections"]:
        add("\nELECTIONS CONTESTED")
        add(f"  {'year':6} {'seat':22} {'party':6} {'votes':>9}  result")
        for e in data["elections"]:
            seat = f"{e['ck']}-{e['number']} {e['cname']}"[:22]
            votes = f"{e['votes']:,}" if e["votes"] is not None else "-"
            add(f"  {e['year']:<6} {seat:22} {e['party'] or '-':6} {votes:>9}  {e['result'] or '-'}")

    if data["money"]:
        add("\nDECLARED FINANCES  (self-attested in the affidavit; not verified wealth)")
        by_year: dict[str, dict[str, Any]] = {}
        for m in data["money"]:
            year = m["predicate"].rsplit("_", 1)[-1]
            slot = by_year.setdefault(year, {})
            if "assets" in m["predicate"]:
                slot["assets"] = m
            elif "liabilities" in m["predicate"]:
                slot["liab"] = m
            else:
                slot["spend"] = m
        add(f"  {'year':6} {'assets':>17} {'liabilities':>15} {'poll spend':>13}   label")
        for year in sorted(by_year):
            s = by_year[year]
            fmt = lambda k: f"{s[k]['value_num']:,.0f}" if k in s else "-"
            label = (s.get("assets") or s.get("liab") or s.get("spend"))["accuracy_label"]
            add(f"  {year:<6} {fmt('assets'):>17} {fmt('liab'):>15} {fmt('spend'):>13}   {label}")

    if data["assets"]:
        add("\nLARGEST DECLARED ASSETS")
        for a in data["assets"][:6]:
            add(f"  {a['year']}  {a['relation']:7} {a['mobility']:10} "
                f"{(a['category'] or '')[:26]:28} {a['value_inr']:>14,.0f}")

    if data["cases"]:
        add("\nDECLARED CRIMINAL CASES  (candidate's own disclosure)")
        for cs in data["cases"]:
            kind = "CONVICTION" if cs["kind"] == "CONVICTION" else "pending/charged"
            add(f"  {cs['year']}  {kind:15} {(cs['case_no'] or '-'):16} "
                f"sections={(cs['sections'] or '-')[:20]:22} {(cs['court'] or '')[:26]}")

    if data["attrs"]:
        add("\nOTHER DECLARED ATTRIBUTES")
        for a in data["attrs"]:
            val = a["value_text"] if a["value_text"] is not None else f"{a['value_num']:,.0f}"
            add(f"  {a['predicate'][:40]:42} {str(val)[:34]}")

    if not (data["holdings"] or data["elections"] or data["money"]):
        add("\n  (no substantive record -- this person exists only as a name in a roster)")
    return "\n".join(out)
