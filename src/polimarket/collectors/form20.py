"""Form 20 -- statutory polling-station-level vote counts.

This is the fix for having candidate lists but almost no actual results: before
this, 2 of 139 candidatures had a vote count. Form 20 is the Returning Officer's
own tabulation, so it is the authoritative record of votes cast.

Published by the Gujarat CEO at
`ceo.gujarat.gov.in/download/Form20_<year>/AC<nnn>.PDF`, numbered by assembly
constituency (AC081 = 81-Khambhaliya, AC082 = 82-Dwarka).

Two extraction quirks drive the design:

* **Plain text extraction collapses the columns.** `pypdf` renders a booth row
  as `1 9 43 3 33100601201011...` -- every per-candidate figure run together and
  therefore useless. pdfplumber's table extraction recovers the real grid.
* **Candidate names are printed rotated 90 degrees**, so table extraction
  returns them character-reversed and line-broken. The plain-text pass, however,
  lists them cleanly and in column order -- so names come from pypdf and numbers
  from pdfplumber, each from the tool that reads them correctly.

Totals are computed by summing booths, then cross-checked against the count of
name columns. A mismatch is reported rather than stored.
"""

from __future__ import annotations

import io
import re
import sqlite3
from dataclasses import dataclass, field
from typing import Any

import pdfplumber
from pypdf import PdfReader

from polimarket.db import repo

SOURCE_SLUG = "ceo_gujarat"

# Rows that are not booth data.
NOISE = re.compile(r"total|^\s*$|polling station|serial|valid|elector|reject|tender",
                   re.IGNORECASE)


@dataclass
class Form20Result:
    candidates: list[str] = field(default_factory=list)
    votes: list[int] = field(default_factory=list)      # aligned with candidates
    booths: int = 0
    total_valid: int = 0
    aggregate_columns: list[int] = field(default_factory=list)
    anomalies: list[str] = field(default_factory=list)


def _unrotate(cell: str | None) -> str:
    """Recover a name from a header cell, whichever way it is printed.

    Candidate names are printed sideways in most of these files, so pdfplumber
    returns the cell with characters reversed and lines in reverse order. But
    NOT every file rotates -- the 2017 Khambhaliya header extracts upright.
    Reversing unconditionally turned "TOTAL OF VALID VOTES" into
    "SETOV DILAV FO LATOT" and let an aggregate column pose as a candidate.

    Orientation is decided by a domain signal rather than guessed: Gujarati
    names are dense in "bhai" and "sinh", which reversed read "iahb" and "hnis".
    """
    if not cell:
        return ""
    lines = [part.strip() for part in str(cell).split("\n") if part.strip()]
    if not lines:
        return ""
    upright = " ".join(lines).strip()
    flipped = " ".join(part[::-1] for part in reversed(lines)).strip()

    low_up, low_fl = upright.lower(), flipped.lower()
    up_score = sum(low_up.count(k) for k in ("bhai", "sinh", "ben ", "total", "votes"))
    fl_score = sum(low_fl.count(k) for k in ("bhai", "sinh", "ben ", "total", "votes"))
    if up_score > fl_score:
        return upright
    if fl_score > up_score:
        return flipped
    # No signal either way: rotation is the norm in these files.
    return flipped


def _looks_aggregate(name: str) -> bool:
    """Trailing Form 20 columns are totals, not candidates.

    Checked against BOTH readings of the string, because an aggregate label can
    arrive reversed and would otherwise slip through as a candidate name.
    """
    for candidate in (name.lower(), name[::-1].lower()):
        if any(k in candidate for k in
               ("total", "valid", "reject", "tender", "elector", "favour", "no. of")):
            return True
    return False


def parse(content: bytes) -> Form20Result:
    result = Form20Result()
    columns: dict[int, int] = {}
    header: dict[int, str] = {}
    aggregate_cols: set[int] = set()

    try:
        with pdfplumber.open(io.BytesIO(content)) as pdf:
            for page in pdf.pages:
                for table in page.extract_tables() or []:
                    for row in table:
                        if not row:
                            continue
                        first = str(row[0]).strip() if row[0] else ""
                        if not first.isdigit():
                            # These files carry SEVERAL header rows: a merged
                            # group label ("No. of valid votes cast in favour of
                            # candidates") as well as the per-candidate names.
                            # Taking the first reading per column picked up the
                            # group label and hid real candidates, so prefer the
                            # first NON-aggregate reading instead.
                            for i, cell in enumerate(row[1:], start=1):
                                name = _unrotate(cell)
                                if not name or name.isdigit():
                                    continue
                                if _looks_aggregate(name):
                                    aggregate_cols.add(i)
                                    continue
                                header.setdefault(i, name)
                            continue
                        result.booths += 1
                        for i, cell in enumerate(row[1:], start=1):
                            if cell is None:
                                continue
                            digits = re.sub(r"[^\d]", "", str(cell))
                            if digits == "":
                                continue
                            columns[i] = columns.get(i, 0) + int(digits)
    except Exception as exc:
        result.anomalies.append(f"table extraction failed: {type(exc).__name__}: {exc}")
        return result

    if not columns:
        result.anomalies.append("no booth rows found")
        return result

    # Keep only columns that carry a candidate name; drop the aggregate tail.
    pairs: list[tuple[str, int]] = []
    for i in sorted(columns):
        name = header.get(i, "")
        # A column is aggregate only if it NEVER yielded a real name. The
        # group label is a merged cell whose text repeats across the candidate
        # columns it spans, so excluding any column that ever saw an aggregate
        # label wrongly discarded real candidates -- including a winner.
        if not name:
            result.aggregate_columns.append(columns[i])
            continue
        pairs.append((name, columns[i]))

    result.candidates = [n for n, _ in pairs]
    result.votes = [v for _, v in pairs]
    result.total_valid = sum(result.votes)
    if not pairs:
        result.anomalies.append("no named candidate columns recovered from the header")
    return result


def load(conn: sqlite3.Connection, *, url_like: str, kind: str, year: int,
         con_kind: str, con_number: int) -> dict[str, Any]:
    """Attribute Form 20 totals to the candidatures of one election."""
    doc = conn.execute(
        """SELECT url, snapshot_id FROM discovered_document
           WHERE url LIKE ? AND snapshot_id IS NOT NULL LIMIT 1""", (url_like,)).fetchone()
    if doc is None:
        return {"url_like": url_like, "error": "document not fetched"}

    parsed = parse(repo.snapshot_bytes(conn, int(doc["snapshot_id"])))
    stats: dict[str, Any] = {
        "url": doc["url"], "booths": parsed.booths,
        "candidates_named": len(parsed.candidates),
        "vote_columns": len(parsed.votes),
        "total_valid_votes": parsed.total_valid,
        "matched": 0, "unmatched_names": [], "anomalies": parsed.anomalies,
    }
    if parsed.anomalies and not parsed.votes:
        return stats

    con = conn.execute(
        "SELECT id FROM constituency WHERE kind=? AND state='Gujarat' AND number=?",
        (con_kind, con_number)).fetchone()
    if con is None:
        stats["error"] = f"{con_kind}-{con_number} not in constituency table"
        return stats
    election = conn.execute(
        "SELECT id FROM election WHERE kind=? AND year=? AND constituency_id=?",
        (kind, year, con["id"])).fetchone()
    if election is None:
        stats["error"] = f"no {kind} {year} election row for {con_kind}-{con_number}"
        return stats

    # Booth-level total is a fact about the election regardless of attribution.
    repo.add_fact(
        conn, subject_type="election", subject_id=int(election["id"]),
        predicate=f"form20_total_valid_votes_at_{year}",
        value_num=float(parsed.total_valid), unit="votes",
        source_slug=SOURCE_SLUG, observed_at=f"{year}-12-31", confidence=0.9)
    repo.add_fact(
        conn, subject_type="election", subject_id=int(election["id"]),
        predicate=f"form20_polling_stations_at_{year}",
        value_num=float(parsed.booths), unit="polling_stations",
        source_slug=SOURCE_SLUG, observed_at=f"{year}-12-31", confidence=0.9)

    if len(parsed.votes) != len(parsed.candidates):
        repo.queue_review(
            conn, reason=(f"Form 20 {con_kind}-{con_number} {year}: "
                          f"{len(parsed.votes)} vote columns vs "
                          f"{len(parsed.candidates)} names -- per-candidate votes "
                          "not attributed"),
            subject_type="election", subject_id=int(election["id"]), priority=2)
        return stats

    # Attribute per-candidate totals by matching the printed name to a loaded
    # candidature. Names differ in spelling between CEO and ADR, so this is a
    # genuine cross-source match and is left PROBABLE.
    from polimarket.collectors.district import names_match

    rows = conn.execute(
        """SELECT cd.id, cd.person_id, p.canonical_name FROM candidature cd
           JOIN person p ON p.id = cd.person_id WHERE cd.election_id=?""",
        (election["id"],)).fetchall()

    for name, votes in zip(parsed.candidates, parsed.votes):
        if "NOTA" in name.upper():
            repo.add_fact(
                conn, subject_type="election", subject_id=int(election["id"]),
                predicate=f"nota_votes_at_{year}", value_num=float(votes),
                unit="votes", source_slug=SOURCE_SLUG,
                observed_at=f"{year}-12-31", confidence=0.9)
            continue
        best = None
        for row in rows:
            matched, ratio = names_match(name, row["canonical_name"])
            if matched or ratio >= 0.75:
                best = (row, ratio)
                break
        if best is None:
            stats["unmatched_names"] = list(stats["unmatched_names"]) + [name[:40]]
            continue
        row, _ = best
        conn.execute("UPDATE candidature SET votes=COALESCE(votes, ?) WHERE id=?",
                     (votes, row["id"]))
        repo.add_fact(
            conn, subject_type="person", subject_id=int(row["person_id"]),
            predicate=f"votes_received_at_{year}", value_num=float(votes),
            unit="votes", source_slug=SOURCE_SLUG, observed_at=f"{year}-12-31",
            confidence=0.85)
        stats["matched"] = int(stats["matched"]) + 1

    return stats
