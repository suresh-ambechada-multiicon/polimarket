"""MyNeta (ADR) collector -- Form 26 already extracted.

ADR parses every candidate affidavit into HTML tables. That removes the OCR and
free-text stages that drive §6's compound 0.60, so this is the highest-yield
source available for the ~90 people who carry ~90% of the queryable value.

Provenance discipline: MyNeta is ADR's compilation of ECI filings. The facts are
ECI's and uncopyrightable in India (EBC v. D.B. Modak), the arrangement is ADR's.
So candidature and affidavit rows are attributed to `myneta`, and where a figure
matters it should later be corroborated against the ECI affidavit PDF itself --
which is what makes this a genuine second source rather than a substitute.

URL shape (no JS, no CAPTCHA, robots allows all but *print=true):
    /{election_slug}/index.php?action=show_candidates&constituency_id=N
    /{election_slug}/candidate.php?candidate_id=N
"""

from __future__ import annotations

import re
import sqlite3
import time
from dataclasses import dataclass, field
from typing import Any

from bs4 import BeautifulSoup

from polimarket.db import repo
from polimarket.fetch import Fetcher
from polimarket.redaction import redact_record

SOURCE_SLUG = "myneta"
BASE = "https://www.myneta.info"

RELATIONS = ("self", "spouse", "huf", "dependent1", "dependent2", "dependent3")
RELATION_DB = {
    "self": "SELF", "spouse": "SPOUSE", "huf": "HUF",
    "dependent1": "DEP1", "dependent2": "DEP2", "dependent3": "DEP3",
}


@dataclass(frozen=True)
class ElectionRef:
    """One constituency in one election on MyNeta."""
    slug: str                 # 'Gujarat2022'
    kind: str                 # 'VS' | 'LS' | 'BYE_VS'
    year: int
    con_kind: str             # 'AC' | 'PC'
    con_number: int
    constituency_id: int
    authority: str = "ECI"
    note: str | None = None


# Verified live 20 Aug 2026 by matching constituency names on each election index.
DEVBHUMI_DWARKA: tuple[ElectionRef, ...] = (
    ElectionRef("Gujarat2022", "VS", 2022, "AC", 81, 451),
    ElectionRef("Gujarat2022", "VS", 2022, "AC", 82, 452),
    ElectionRef("Gujarat2017", "VS", 2017, "AC", 81, 98),
    ElectionRef("Gujarat2017", "VS", 2017, "AC", 82, 99),
    ElectionRef("Gujarat2012", "VS", 2012, "AC", 81, 81),
    ElectionRef("Gujarat2012", "VS", 2012, "AC", 82, 82),
    # Listed under the Gujarat2012 site; Bera's profile calls it "Gujarat Bye Election 2014".
    ElectionRef("Gujarat2012", "BYE_VS", 2014, "AC", 81, 11,
                note="Khambhalia bye-election 13-09-2014"),
    # Lok Sabha. Each MyNeta election site numbers constituencies independently,
    # so these ids were found by probing titles, not derived. Note the 2014 slug
    # is `ls2014` -- `LokSabha2014` returns HTTP 200 with a "Page Not Found" body,
    # so a status-code check alone will not catch a wrong slug.
    ElectionRef("LokSabha2024", "LS", 2024, "PC", 12, 123),
    ElectionRef("LokSabha2019", "LS", 2019, "PC", 12, 554),
    # ls2014 ids are not state-grouped (Kerala at 60, Jharkhand at 120,
    # Bihar at 180, UP at 240), so 277 was found by a bounded scan, not derived.
    ElectionRef("ls2014", "LS", 2014, "PC", 12, 277),
    # ls2009 also exists on MyNeta -- another election of history, id unknown.
)


# ----------------------------------------------------------------- value parsing

_MONEY = re.compile(r"Rs\s*([\d,]+)")


def parse_money(text: str | None) -> float | None:
    """'Rs 5,93,58,379 ~ 5 Crore+' -> 59358379.0

    Only the exact figure before the '~' is taken; the approximation after it is
    ADR's rounding for display and must never become the stored value.
    """
    if not text:
        return None
    cleaned = text.replace("\xa0", " ")
    match = _MONEY.search(cleaned)
    if not match:
        return None
    digits = match.group(1).replace(",", "")
    return float(digits) if digits else None


def parse_int(text: str | None) -> int | None:
    if not text:
        return None
    match = re.search(r"\d+", text.replace(",", ""))
    return int(match.group()) if match else None


def clean(text: str) -> str:
    return " ".join(text.replace("\xa0", " ").split())


# ------------------------------------------------------------------ list parsing

WINNER_SUFFIX = re.compile(r"\s*\bwinner\b\s*$", re.IGNORECASE)


@dataclass
class CandidateRow:
    name: str
    party: str
    candidate_id: int | None
    criminal_cases: int | None
    education: str | None
    age: int | None
    total_assets: float | None
    total_liabilities: float | None
    is_winner: bool = False
    raw: dict[str, str] = field(default_factory=dict)


def parse_candidate_list(html: str) -> list[CandidateRow]:
    """Read the constituency candidate table."""
    soup = BeautifulSoup(html, "lxml")
    out: list[CandidateRow] = []

    for table in soup.find_all("table"):
        rows = table.find_all("tr")
        if len(rows) < 2:
            continue
        header = [clean(c.get_text(" ")).lower() for c in rows[0].find_all(["th", "td"])]
        if not any("candidate" in h for h in header):
            continue

        index = {name: i for i, name in enumerate(header)}

        def col(cells: list[str], *names: str) -> str | None:
            for name in names:
                for key, i in index.items():
                    if name in key and i < len(cells):
                        return cells[i]
            return None

        for row in rows[1:]:
            cells_raw = row.find_all(["td", "th"])
            cells = [clean(c.get_text(" ")) for c in cells_raw]
            if len(cells) < 3:
                continue
            name = col(cells, "candidate")
            if not name or name.lower() in ("candidate", "total"):
                continue

            link = row.find("a", href=True)
            cid = None
            if link:
                match = re.search(r"candidate_id=(\d+)", link["href"])
                cid = int(match.group(1)) if match else None

            # The list page marks the winner by appending "Winner" to the name.
            # Left in place it corrupts the identity and throws away the result.
            is_winner = bool(WINNER_SUFFIX.search(name))
            name = WINNER_SUFFIX.sub("", name).strip()

            out.append(CandidateRow(
                name=name,
                party=col(cells, "party") or "",
                is_winner=is_winner,
                candidate_id=cid,
                criminal_cases=parse_int(col(cells, "criminal")),
                education=col(cells, "education"),
                age=parse_int(col(cells, "age")),
                total_assets=parse_money(col(cells, "total assets", "assets")),
                total_liabilities=parse_money(col(cells, "liabilit")),
                raw=dict(zip(header, cells)),
            ))
        if out:
            break

    return out


# ---------------------------------------------------------------- detail parsing

@dataclass
class CandidateDetail:
    name: str | None = None
    father_or_husband: str | None = None
    age: int | None = None
    self_profession: str | None = None
    spouse_profession: str | None = None
    enrolled_voter_in: str | None = None
    total_assets: float | None = None
    total_liabilities: float | None = None
    income: list[dict[str, Any]] = field(default_factory=list)
    assets: list[dict[str, Any]] = field(default_factory=list)
    liabilities: list[dict[str, Any]] = field(default_factory=list)
    past_elections: list[dict[str, Any]] = field(default_factory=list)
    totals: list[dict[str, Any]] = field(default_factory=list)
    professions: list[dict[str, str]] = field(default_factory=list)
    income_sources: list[dict[str, str]] = field(default_factory=list)
    govt_contracts: list[dict[str, Any]] = field(default_factory=list)
    cases: list[dict[str, Any]] = field(default_factory=list)
    summary_assets_inr: float | None = None
    summary_liabilities_inr: float | None = None
    anomalies: list[str] = field(default_factory=list)


_LABELS = {
    "s/o|d/o|w/o:": "father_or_husband",
    "age:": "age",
    "self profession:": "self_profession",
    "spouse profession:": "spouse_profession",
    "name enrolled as voter in:": "enrolled_voter_in",
}

NIL = {"nil", "none", "", "-", "0"}


def _header_row(rows: list[Any]) -> tuple[int, list[str]]:
    """Find the real header row.

    Asset/liability tables are preceded by a single-cell title row ("Other
    Elections"), so rows[0] is not reliably the header.
    """
    for i, row in enumerate(rows[:3]):
        cells = [clean(c.get_text(" ")).lower() for c in row.find_all(["th", "td"])]
        if len(cells) >= 2:
            return i, cells
    return 0, [clean(c.get_text(" ")).lower() for c in rows[0].find_all(["th", "td"])]


def parse_candidate_detail(html: str) -> CandidateDetail:
    soup = BeautifulSoup(html, "lxml")
    detail = CandidateDetail()

    heading = soup.find("h2")
    if heading:
        detail.name = clean(heading.get_text(" ")).replace("(Winner)", "").strip()

    for tag in soup.find_all(["b", "strong"]):
        label = clean(tag.get_text(" ")).lower()
        target = _LABELS.get(label)
        if not target:
            continue
        sibling = tag.next_sibling
        value = clean(sibling) if isinstance(sibling, str) else ""
        if not value and tag.parent:
            value = clean(tag.parent.get_text(" ").split(":", 1)[-1])
        if not value:
            continue
        if target == "age":
            detail.age = parse_int(value)
        else:
            setattr(detail, target, value)

    for table in soup.find_all("table"):
        rows = table.find_all("tr")
        if len(rows) < 2:
            continue
        head_i, header = _header_row(rows)
        joined = " | ".join(header)
        body = rows[head_i + 1:]

        # --- income: Relation Type | PAN Given | Financial Year | Total Income in ITR
        if "relation type" in joined:
            for row in body:
                cells = [clean(c.get_text(" ")) for c in row.find_all(["td", "th"])]
                if len(cells) < 4:
                    continue
                relation = RELATION_DB.get(cells[0].lower())
                if relation is None:
                    continue
                year = cells[2] if cells[2].lower() not in NIL else None
                detail.income.append({
                    "relation": relation,
                    # ADR shows PAN as a Y/N flag only -- the number is never published.
                    "pan_given": cells[1].strip().upper().startswith("Y"),
                    "assessment_year": year,
                    "total_income_inr": parse_money(cells[3]),
                })
            continue

        # --- past elections: Declaration in | Declared Assets | Declared Cases
        if "declaration in" in joined or "declared assets" in joined:
            for row in body:
                cells = [clean(c.get_text(" ")) for c in row.find_all(["td", "th"])]
                if len(cells) < 2 or not cells[0] or "click here" in cells[0].lower():
                    continue
                assets = parse_money(cells[1])
                if assets is None:
                    continue
                detail.past_elections.append({
                    "election": cells[0],
                    "assets_inr": assets,
                    "declared_cases": parse_int(cells[2]) if len(cells) > 2 else None,
                })
            continue

        # --- the "report a discrepancy" form. Never data: it carries Name,
        # Email and Phone No labels that would otherwise be read as fields.
        if "enter your discrepancy" in " ".join(
            clean(r.get_text(" ")).lower() for r in rows[:11]
        ):
            continue

        # --- summary block: Assets: / Liabilities:
        if header and header[0].startswith(("assets:", "liabilities:")):
            for row in rows:
                cells = [clean(c.get_text(" ")) for c in row.find_all(["td", "th"])]
                if len(cells) < 2:
                    continue
                value = parse_money(cells[1])
                if value is None:
                    continue
                if cells[0].lower().startswith("assets"):
                    detail.summary_assets_inr = value
                elif cells[0].lower().startswith("liabilit"):
                    detail.summary_liabilities_inr = value
            continue

        # --- professions and sources of income: two-column relation/value rows.
        # The first row repeats every pair concatenated, so only rows with
        # exactly two cells are read.
        flat = " ".join(header).lower()
        if flat.startswith(("self proprietor", "self business", "self ")) or (
            len(header) >= 2 and header[0] in ("self", "spouse", "dependent")
        ):
            bucket = (detail.income_sources
                      if "income" in flat or "business" in flat or "rent" in flat
                      else detail.professions)
            seen_rel = set()
            for row in rows:
                cells = [clean(c.get_text(" ")) for c in row.find_all(["td", "th"])]
                if len(cells) != 2:
                    continue
                relation = cells[0].strip().lower()
                if relation not in ("self", "spouse", "dependent") or relation in seen_rel:
                    continue
                seen_rel.add(relation)
                if cells[1] and cells[1].lower() not in NIL:
                    bucket.append({"relation": relation.upper(), "value": cells[1]})
            continue

        # --- contracts with government (Form 26). Six declarations: candidate,
        # spouse, dependent, HUF/trust, partnership firms, private companies.
        if "details of contracts" in flat:
            seen_kind = set()
            for row in rows:
                cells = [clean(c.get_text(" ")) for c in row.find_all(["td", "th"])]
                if len(cells) != 2:
                    continue
                kind, answer = cells[0], cells[1].strip()
                if not kind.lower().startswith("details of contracts") or kind in seen_kind:
                    continue
                seen_kind.add(kind)
                # Three states, not two. "NA" is the absence of a declaration
                # and must never be read as an affirmative one -- treating
                # anything-not-"no" as a Yes flagged 28 candidates as having
                # government contracts when every one of them had answered NA.
                # A false "declared a state contract" claim about a named person
                # is the §8 risk-#1 defamation exposure.
                low = answer.lower().strip().rstrip(".")
                if low in ("no", "nil", "none", ""):
                    state = "NO"
                elif low in ("na", "n/a", "not applicable", "-", "--"):
                    state = "NOT_STATED"
                else:
                    state = "YES"
                detail.govt_contracts.append({
                    "party": kind, "declared": answer, "state": state,
                    "has_contract": state == "YES",
                })
            continue

        # --- declared criminal cases. Two distinct layouts, and the column set
        # varies between them, so the mapping must come from the header rather
        # than fixed positions:
        #   pending     Serial | FIR No | Case No | Court | IPC Sections |
        #               Other Acts | Charges framed | Date framed | Appeal ...
        #   conviction  Serial | Case No | Court | IPC Sections | Other Acts |
        #               Punishment imposed | Date convicted | Appeal ...
        # Assuming the narrow 3-column shape read "FIR No" as the IPC sections.
        if "ipc sections" in flat:
            # A conviction table is identified by its own columns, never inferred.
            is_conviction = "punishment imposed" in flat or "date on which convicted" in flat
            col = {}
            for i, head in enumerate(header):
                for key, needle in (
                    ("serial", "serial no"), ("fir_no", "fir no"), ("case_no", "case no"),
                    ("court", "court"), ("sections", "ipc sections"),
                    ("other", "other details"), ("charges_framed", "charges framed"),
                    ("framed_on", "date on which charges"), ("sentence", "punishment imposed"),
                    ("convicted_on", "date on which convicted"),
                    ("appeal_filed", "appeal filed"), ("appeal_status", "present status of appeal"),
                ):
                    if needle in head and key not in col:
                        col[key] = i

            for row in body:
                cells = [clean(c.get_text(" ")) for c in row.find_all(["td", "th"])]
                if not cells:
                    continue
                joined_row = " ".join(cells).lower()
                # ADR prints an explicit "No Cases" placeholder row.
                if "no cases" in joined_row or not cells[0].strip().isdigit():
                    continue

                get = lambda key: (cells[col[key]].strip() or None) if key in col and col[key] < len(cells) else None
                detail.cases.append({
                    "kind": "CONVICTION" if is_conviction else "PENDING_CHARGES_FRAMED",
                    "serial": parse_int(cells[0]),
                    "fir_no": get("fir_no"),
                    "case_no": get("case_no"),
                    "court": get("court"),
                    "ipc_sections": get("sections"),
                    "other_details": get("other"),
                    "charges_framed": get("charges_framed"),
                    "framed_on": get("framed_on"),
                    "sentence": get("sentence"),
                    "convicted_on": get("convicted_on"),
                    "appeal_filed": get("appeal_filed"),
                    "appeal_status": get("appeal_status"),
                })
            continue

        # --- assets / liabilities, five-party layout
        #
        # Header is  Sr No | Description | self | spouse | huf | dependent1..3
        # but DATA rows carry one extra trailing cell holding the row total, so
        # column positions cannot be taken from the header length. Each relation
        # cell holds the asset's DESCRIPTION (or 'Nil'); the rupee figures live in
        # the trailing total and in the 'Total Current Market Value' row.
        if "description" in joined and "self" in joined:
            relation_cols = {i: RELATION_DB[h] for i, h in enumerate(header) if h in RELATION_DB}
            if not relation_cols:
                continue
            desc_col = next((i for i, h in enumerate(header) if "description" in h), 1)
            first_label = clean(body[0].get_text(" ")).lower() if body else ""
            is_liability = ("liabilit" in first_label or "loans" in first_label
                            or "dues to" in first_label)

            for row in body:
                cells = [clean(c.get_text(" ")) for c in row.find_all(["td", "th"])]
                if len(cells) <= desc_col:
                    continue
                # A totals row omits the Sr No cell, so its label is at index 0
                # and every relation column shifts left by one. Detect on cells[0]
                # BEFORE reading desc_col, or the shift silently turns the totals
                # row into fabricated asset entries.
                lead = cells[0].lower()
                if lead.startswith(("total", "grand total")):
                    for i, relation in relation_cols.items():
                        j = i - 1
                        if 0 <= j < len(cells):
                            value = parse_money(cells[j]) or parse_money(f"Rs {cells[j]}")
                            if value is not None:
                                # Several tables each emit a totals row, so the
                                # label is what distinguishes market value from
                                # liabilities.
                                detail.totals.append({
                                    "section": cells[0],
                                    "relation": relation,
                                    "value_inr": value,
                                })
                    continue

                label = cells[desc_col]
                low = label.lower()
                # Some liability tables also omit Sr No on continuation rows; a
                # label that parses as money means the row is misaligned.
                if low.startswith("total") or parse_money(label) is not None:
                    continue

                row_total = parse_money(cells[-1]) if cells else None
                for i, relation in relation_cols.items():
                    if i >= len(cells):
                        continue
                    described = cells[i]
                    if described.lower() in NIL:
                        continue
                    entry = {
                        "relation": relation,
                        "category": label,
                        "description": described,
                        "row_total_inr": row_total,
                    }
                    (detail.liabilities if is_liability else detail.assets).append(entry)
            continue

    # MyNeta nests these blocks (an outer table wrapping an inner one), so
    # find_all("table") visits each of them twice. Dedupe on the identifying
    # key rather than trying to detect nesting.
    detail.professions = _dedupe(detail.professions, "relation")
    detail.income_sources = _dedupe(detail.income_sources, "relation")
    detail.govt_contracts = _dedupe(detail.govt_contracts, "party")
    detail.cases = _dedupe_cases(detail.cases)
    return detail


def _dedupe_cases(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """A pending row and a conviction row can share a serial number."""
    seen: set[tuple[Any, ...]] = set()
    out: list[dict[str, Any]] = []
    for item in items:
        key = (item.get("kind"), item.get("serial"), item.get("case_no"), item.get("fir_no"))
        if key in seen:
            continue
        seen.add(key)
        out.append(item)
    return out


def _dedupe(items: list[dict[str, Any]], key: str) -> list[dict[str, Any]]:
    seen: set[Any] = set()
    out: list[dict[str, Any]] = []
    for item in items:
        value = item.get(key)
        if value in seen:
            continue
        seen.add(value)
        out.append(item)
    return out


# ------------------------------------------------------------------- persistence

def _redact(text: str | None) -> tuple[str | None, Any]:
    """§7 filter for a free-text affidavit line.

    Asset descriptions carry khata and survey numbers, plot numbers and bank
    account numbers. ADR already masks account digits; the ADDRESS rule strips
    the parcel identifiers, which is what "store constituency/village only"
    means in practice.
    """
    if text is None:
        return None, {}
    cleaned, hits = redact_record({"description": text})
    return cleaned.get("description"), hits


def load_constituency(
    conn: sqlite3.Connection,
    fetcher: Fetcher,
    ref: ElectionRef,
    *,
    with_detail: bool = True,
) -> dict[str, Any]:
    """Load one constituency-election: candidates, then each affidavit."""
    con_row = conn.execute(
        "SELECT id FROM constituency WHERE kind=? AND state='Gujarat' AND number=?",
        (ref.con_kind, ref.con_number),
    ).fetchone()
    if con_row is None:
        raise RuntimeError(f"{ref.con_kind}-{ref.con_number} not in constituency table")
    con_id = int(con_row["id"])

    list_url = f"{BASE}/{ref.slug}/index.php?action=show_candidates&constituency_id={ref.constituency_id}"

    # MyNeta degrades under sustained load: it will return 200 with a nearly
    # empty candidate table. Silently accepting that writes a constituency with
    # one candidate and no error, which is worse than failing. Cross-check the
    # parsed row count against the distinct candidate links in the same HTML,
    # and retry on a shortfall.
    rows: list[CandidateRow] = []
    page = None
    for attempt in range(3):
        page = fetcher.get(list_url, source_slug=SOURCE_SLUG)
        html = page.text()
        rows = parse_candidate_list(html)
        linked = len(set(re.findall(r"candidate_id=(\d+)", html)))
        if rows and len(rows) >= max(2, linked // 2):
            break
        if attempt < 2:
            # The throttle is transient but outlasts a few seconds; short
            # backoffs just burn the retries. Observed recovery is on the order
            # of tens of seconds.
            time.sleep(30 * (attempt + 1))
        rows = rows if len(rows) >= max(2, linked // 2) else []

    if not rows or page is None:
        return {"constituency": f"{ref.con_kind}-{ref.con_number}", "year": ref.year,
                "candidates": 0,
                "error": "candidate table incomplete after 3 attempts -- "
                         "source likely throttling; re-run with a longer --delay"}

    election_row = conn.execute(
        "SELECT id FROM election WHERE kind=? AND year=? AND constituency_id=?",
        (ref.kind, ref.year, con_id),
    ).fetchone()
    if election_row:
        election_id = int(election_row["id"])
    else:
        cur = conn.execute(
            """INSERT INTO election (kind, year, constituency_id, authority, source_id)
               VALUES (?,?,?,?,?)""",
            (ref.kind, ref.year, con_id, ref.authority, repo.source_id(conn, SOURCE_SLUG)),
        )
        election_id = int(cur.lastrowid)

    stats: dict[str, Any] = {
        "constituency": f"{ref.con_kind}-{ref.con_number}", "year": ref.year,
        "candidates": 0, "affidavits": 0, "assets": 0, "liabilities": 0,
        "income_rows": 0, "past_elections": 0, "redactions": 0, "anomalies": [],
    }

    for row in rows:
        party_abbr = (row.party or "IND").strip()[:60] or "IND"
        party_id = repo.upsert_party(conn, party_abbr, row.party or "Independent", SOURCE_SLUG)
        person_id = repo.upsert_person(conn, canonical_name=row.name, source_slug=SOURCE_SLUG)

        conn.execute(
            """INSERT OR IGNORE INTO candidature
               (election_id, person_id, party_id, result, source_id, snapshot_id)
               VALUES (?,?,?,?,?,?)""",
            (election_id, person_id, party_id,
             "WON" if row.is_winner else "LOST",
             repo.source_id(conn, SOURCE_SLUG), page.snapshot_id),
        )
        cand_row = conn.execute(
            "SELECT id FROM candidature WHERE election_id=? AND person_id=?",
            (election_id, person_id),
        ).fetchone()
        candidature_id = int(cand_row["id"]) if cand_row else None
        stats["candidates"] += 1

        observed = f"{ref.year}-12-01"
        # Every one of these is declared IN A SPECIFIC ELECTION. An unqualified
        # predicate makes the 2017 filing supersede the 2012 one and the 2022
        # filing supersede that, destroying exactly the trajectory this project
        # exists to show. The election year is part of the predicate identity.
        suffix = f"_at_{ref.year}"
        for predicate, value in (
            (f"declared_total_assets_inr{suffix}", row.total_assets),
            (f"declared_total_liabilities_inr{suffix}", row.total_liabilities),
            (f"declared_pending_cases_count{suffix}", row.criminal_cases),
            (f"declared_age{suffix}", row.age),
        ):
            if value is None:
                continue
            repo.add_fact(
                conn, subject_type="person", subject_id=person_id,
                predicate=predicate, value_num=float(value),
                unit="INR" if "inr" in predicate else None,
                source_slug=SOURCE_SLUG, snapshot_id=page.snapshot_id,
                observed_at=observed, valid_from=observed, confidence=0.9,
                extraction_method="TEXT_LAYER",
            )
        if row.education:
            repo.add_fact(
                conn, subject_type="person", subject_id=person_id,
                predicate=f"declared_education{suffix}", value_text=row.education,
                source_slug=SOURCE_SLUG, snapshot_id=page.snapshot_id,
                observed_at=observed, confidence=0.9,
            )

        if not with_detail or row.candidate_id is None:
            continue

        detail_url = f"{BASE}/{ref.slug}/candidate.php?candidate_id={row.candidate_id}"
        detail_page = fetcher.get(detail_url, source_slug=SOURCE_SLUG)
        detail = parse_candidate_detail(detail_page.text())

        if detail.father_or_husband:
            conn.execute(
                "UPDATE person SET father_or_husband_name=COALESCE(father_or_husband_name,?) WHERE id=?",
                (detail.father_or_husband, person_id),
            )

        cur = conn.execute(
            """INSERT OR IGNORE INTO affidavit
               (person_id, election_id, candidature_id, form_type, snapshot_id,
                pdf_sha256, extraction_method, extraction_ok, redaction_applied,
                total_pending_cases, source_id)
               VALUES (?,?,?,'FORM_26_VIA_ADR',?,?,'TEXT_LAYER',1,1,?,?)""",
            (person_id, election_id, candidature_id, detail_page.snapshot_id,
             f"adr:{ref.slug}:{row.candidate_id}", row.criminal_cases,
             repo.source_id(conn, SOURCE_SLUG)),
        )
        aff = conn.execute(
            "SELECT id FROM affidavit WHERE person_id=? AND election_id=? AND form_type='FORM_26_VIA_ADR'",
            (person_id, election_id),
        ).fetchone()
        if aff is None:
            continue
        affidavit_id = int(aff["id"])
        stats["affidavits"] += 1

        for item in detail.income:
            conn.execute(
                """INSERT OR IGNORE INTO declared_income
                   (affidavit_id, relation, assessment_year, total_income_inr, itr_filed)
                   VALUES (?,?,?,?,?)""",
                (affidavit_id, item["relation"], item["assessment_year"],
                 item["total_income_inr"], int(bool(item["pan_given"]))),
            )
            stats["income_rows"] += 1

        for item in detail.assets:
            description, hits = _redact(item["description"])
            if hits:
                repo.log_redaction(conn, hits=hits, snapshot_id=detail_page.snapshot_id,
                                   table_name="declared_asset", field_name="description")
                stats["redactions"] += sum(hits.values())
            immovable = any(k in item["category"].lower()
                            for k in ("land", "building", "apartment", "house"))
            conn.execute(
                """INSERT INTO declared_asset
                   (affidavit_id, relation, mobility, category, description,
                    value_inr, raw_line, needs_review)
                   VALUES (?,?,?,?,?,?,?,1)""",
                (affidavit_id, item["relation"],
                 "IMMOVABLE" if immovable else "MOVABLE",
                 item["category"], description, item["row_total_inr"], description),
            )
            stats["assets"] += 1

        for item in detail.liabilities:
            description, hits = _redact(item["description"])
            if hits:
                repo.log_redaction(conn, hits=hits, snapshot_id=detail_page.snapshot_id,
                                   table_name="declared_liability", field_name="raw_line")
                stats["redactions"] += sum(hits.values())
            conn.execute(
                """INSERT INTO declared_liability
                   (affidavit_id, relation, creditor, kind, amount_inr, raw_line, needs_review)
                   VALUES (?,?,?,?,?,?,1)""",
                (affidavit_id, item["relation"], description, item["category"],
                 item["row_total_inr"], description),
            )
            stats["liabilities"] += 1

        # The declared-asset time series across past elections.
        for item in detail.past_elections:
            year = parse_int(item["election"])
            if year is None:
                continue
            repo.add_fact(
                conn, subject_type="person", subject_id=person_id,
                predicate=f"declared_total_assets_inr_at_{year}",
                value_num=item["assets_inr"], unit="INR",
                source_slug=SOURCE_SLUG, snapshot_id=detail_page.snapshot_id,
                observed_at=observed, valid_from=f"{year}-01-01", confidence=0.85,
                queue_reason="declared-asset time series point from ADR profile",
                priority=3,
            )
            stats["past_elections"] += 1

        # Professions and sources of income, per relation.
        for item in detail.professions:
            conn.execute(
                """INSERT INTO declared_occupation
                   (person_id, affidavit_id, raw_text, normalised, source_id)
                   VALUES (?,?,?,?,?)""",
                (person_id, affidavit_id, item["value"],
                 f"{item['relation']}: {item['value']}"[:200],
                 repo.source_id(conn, SOURCE_SLUG)),
            )
            stats["professions"] = stats.get("professions", 0) + 1

        for item in detail.income_sources:
            repo.add_fact(
                conn, subject_type="person", subject_id=person_id,
                predicate=f"declared_income_source_{item['relation'].lower()}{suffix}",
                value_text=item["value"], source_slug=SOURCE_SLUG,
                snapshot_id=detail_page.snapshot_id, observed_at=observed,
                confidence=0.85,
            )
            stats["income_sources"] = stats.get("income_sources", 0) + 1

        # Form 26's contracts-with-government disclosure. A 'Yes' on any of the
        # six is a direct state-business link and belongs at the top of the
        # review queue; a 'No' is still worth storing as the declared answer.
        for item in detail.govt_contracts:
            repo.add_fact(
                conn, subject_type="person", subject_id=person_id,
                predicate=f"declared_govt_contract{suffix}",
                value_text=f"{item['party']}: {item['declared']} [{item['state']}]",
                value_num={"YES": 1.0, "NO": 0.0, "NOT_STATED": -1.0}[item["state"]],
                source_slug=SOURCE_SLUG, snapshot_id=detail_page.snapshot_id,
                observed_at=observed, confidence=0.85,
                # Never assert a contract from a scrape alone -- verify against
                # the affidavit before this becomes publishable.
                queue_reason=("declared a contract with government -- verify "
                              "against the affidavit PDF before publishing"
                              if item["has_contract"] else None),
                priority=1 if item["has_contract"] else 5,
            )
            stats["govt_contracts"] = stats.get("govt_contracts", 0) + 1

        # Declared cases. These are the candidate's own disclosure -- an
        # ALLEGATION or a framed charge, never a conviction. FIR numbers are
        # part of the statutory disclosure and are not on the §7 redaction list.
        for item in detail.cases:
            description, hits = _redact(item["other_details"])
            if hits:
                repo.log_redaction(conn, hits=hits, snapshot_id=detail_page.snapshot_id,
                                   table_name="declared_case", field_name="raw_line")
            conn.execute(
                """INSERT INTO declared_case
                   (affidavit_id, kind, court, case_no, fir_no, sections, statute,
                    framed_on, convicted_on, sentence, appeal_filed, appeal_status,
                    raw_line, needs_review)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,1)""",
                (affidavit_id, item["kind"], item.get("court"), item.get("case_no"),
                 item.get("fir_no"), item.get("ipc_sections"),
                 "IPC" if item.get("ipc_sections") else None,
                 item.get("framed_on"), item.get("convicted_on"), item.get("sentence"),
                 1 if (item.get("appeal_filed") or "").lower().startswith("y")
                   else (0 if item.get("appeal_filed") else None),
                 item.get("appeal_status"), description),
            )
            stats["cases"] = stats.get("cases", 0) + 1

        for predicate, value in (
            (f"declared_summary_assets_inr{suffix}", detail.summary_assets_inr),
            (f"declared_summary_liabilities_inr{suffix}", detail.summary_liabilities_inr),
        ):
            if value is None:
                continue
            repo.add_fact(
                conn, subject_type="person", subject_id=person_id,
                predicate=predicate, value_num=value, unit="INR",
                source_slug=SOURCE_SLUG, snapshot_id=detail_page.snapshot_id,
                observed_at=observed, confidence=0.9,
            )

        for item in detail.totals:
            repo.add_fact(
                conn, subject_type="person", subject_id=person_id,
                predicate=f"declared_total_{item['relation'].lower()}_inr{suffix}",
                value_num=item["value_inr"], unit="INR",
                value_text=None, source_slug=SOURCE_SLUG,
                snapshot_id=detail_page.snapshot_id, observed_at=observed,
                confidence=0.85,
            )

    return stats


def load_all(
    conn: sqlite3.Connection, fetcher: Fetcher,
    refs: tuple[ElectionRef, ...] = DEVBHUMI_DWARKA,
    *, with_detail: bool = True,
) -> list[dict[str, Any]]:
    out = []
    for ref in refs:
        out.append(load_constituency(conn, fetcher, ref, with_detail=with_detail))
    return out


# ------------------------------------------------- election expenses (ADR)

# Candidates file an expenditure statement with the ECI after the poll. It is
# not in open data -- §9 of the research notes had it as unavailable -- but ADR
# publishes the winners' totals per election.
EXPENSE_ACTION = "index.php?action=showWinnersExpense&sort=default"


def parse_winner_expenses(html: str) -> list[dict[str, Any]]:
    """Sno | Candidate | Constituency | Party | Total Expenses | Full Details"""
    soup = BeautifulSoup(html, "lxml")
    out: list[dict[str, Any]] = []

    for table in soup.find_all("table"):
        rows = table.find_all("tr")
        if len(rows) < 3:
            continue
        header = [clean(c.get_text(" ")).lower() for c in rows[0].find_all(["th", "td"])]
        if not ("candidate" in " ".join(header) and "expens" in " ".join(header)):
            continue
        idx = {name: i for i, name in enumerate(header)}

        def col(cells: list[str], *needles: str) -> str | None:
            for needle in needles:
                for head, i in idx.items():
                    if needle in head and i < len(cells):
                        return cells[i]
            return None

        for row in rows[1:]:
            cells = [clean(c.get_text(" ")) for c in row.find_all(["td", "th"])]
            if len(cells) < 4:
                continue
            name = col(cells, "candidate")
            if not name or name.lower() == "candidate":
                continue
            out.append({
                "name": name,
                "constituency": col(cells, "constituency"),
                "party": col(cells, "party"),
                "total_expenses_inr": parse_money(col(cells, "expens")),
            })
        if out:
            break
    return out


def load_winner_expenses(
    conn: sqlite3.Connection, fetcher: Fetcher, ref: ElectionRef,
    constituency_names: tuple[str, ...],
) -> dict[str, Any]:
    """Load expense totals for our constituencies in one election.

    The page is state-wide, so it is fetched once and filtered locally rather
    than requested per constituency.
    """
    con_row = conn.execute(
        "SELECT id FROM constituency WHERE kind=? AND state='Gujarat' AND number=?",
        (ref.con_kind, ref.con_number),
    ).fetchone()
    election_row = conn.execute(
        "SELECT id FROM election WHERE kind=? AND year=? AND constituency_id=?",
        (ref.kind, ref.year, con_row["id"] if con_row else None),
    ).fetchone()
    election_id = int(election_row["id"]) if election_row else None

    page = fetcher.get(f"{BASE}/{ref.slug}/{EXPENSE_ACTION}", source_slug=SOURCE_SLUG)
    rows = parse_winner_expenses(page.text())
    wanted = {n.upper() for n in constituency_names}

    stats: dict[str, Any] = {"slug": ref.slug, "rows_on_page": len(rows), "loaded": 0}
    if not rows:
        stats["error"] = "no expense rows parsed"
        return stats

    observed = f"{ref.year}-12-31"
    for row in rows:
        if (row["constituency"] or "").upper() not in wanted:
            continue
        if row["total_expenses_inr"] is None:
            continue
        # This page lists WINNERS, and the winner of each constituency-election
        # is already loaded from the candidate list. Resolving by election is
        # exact; resolving by name would mint yet another spelling variant --
        # ADR spells the MP three different ways across these pages.
        winner = conn.execute(
            """SELECT cd.person_id FROM candidature cd
               JOIN election e ON e.id = cd.election_id
               WHERE e.id = ? AND cd.result = 'WON' LIMIT 1""",
            (election_id,),
        ).fetchone()
        if winner is not None:
            person_id = int(winner["person_id"])
            # Keep the spelling this page used, as an alias.
            repo.add_alias(conn, person_id, row["name"].title(), SOURCE_SLUG,
                           kind="TRANSLITERATION")
        else:
            person_id = repo.upsert_person(conn, canonical_name=row["name"].title(),
                                           source_slug=SOURCE_SLUG)
            stats["unmatched_winner"] = int(stats.get("unmatched_winner", 0)) + 1
        repo.add_fact(
            conn, subject_type="person", subject_id=person_id,
            predicate=f"declared_election_expenses_inr_at_{ref.year}",
            value_num=row["total_expenses_inr"], unit="INR",
            source_slug=SOURCE_SLUG, snapshot_id=page.snapshot_id,
            observed_at=observed, valid_from=observed, confidence=0.85,
        )
        stats["loaded"] += 1
    return stats
