"""District officer directory -- the most recent real data available.

`panchayat.gujarat.gov.in/devbhoomidwarka/documents/vahivati-adhikari-2026.pdf`
is a 2026 list of the district's senior administrative officers. It is genuine
Unicode Gujarati (477 Gujarati codepoints on page 1), unlike the SEC's
local-body result PDFs which use a legacy non-Unicode font and cannot be read.

Two cautions shape this collector:

* **Every row carries a mobile number.** They are stripped before the database
  write, never after -- §7. Only name and designation are stored.
* **Conjunct rendering is lossy.** "શ્રી" comes out as "̒ી" and some letters
  mangle, so names arrive partially corrupted. That is an extraction-quality
  problem, not a source problem: rows land at low confidence and needs_review,
  and the name is kept exactly as extracted so a reviewer can compare it against
  the snapshot rather than trusting a cleaned-up guess.
"""

from __future__ import annotations

import io
import re
import sqlite3
from dataclasses import dataclass
from typing import Any

from pypdf import PdfReader

from polimarket.db import repo
from polimarket.fetch import Fetcher
from polimarket.redaction import redact_text

SOURCE_SLUG = "gujarat_panchayat"
OFFICERS_PDF = ("https://panchayat.gujarat.gov.in/devbhoomidwarka/documents/"
                "vahivati-adhikari-2026.pdf")

# "1 <name> <designation> 9978406492" -- serial, then text, then a 10-digit mobile.
ROW = re.compile(r"^\s*(\d{1,3})\s+(.*?)\s*(\d{10})\s*$")
MOBILE = re.compile(r"\b[6-9]\d{9}\b")


@dataclass
class OfficerRow:
    serial: int
    raw_text: str
    designation: str | None
    had_contact: bool


def parse_officers(content: bytes) -> tuple[list[OfficerRow], list[str]]:
    """Extract officer rows. Returns (rows, anomalies)."""
    try:
        reader = PdfReader(io.BytesIO(content))
        text = "\n".join((page.extract_text() or "") for page in reader.pages)
    except Exception as exc:
        return [], [f"unreadable PDF ({type(exc).__name__}: {exc})"]

    gujarati = sum(1 for ch in text if "઀" <= ch <= "૿")
    if gujarati < 50:
        return [], ["no Unicode Gujarati found -- likely a legacy-font PDF needing OCR"]

    rows: list[OfficerRow] = []
    anomalies: list[str] = []
    # Rows wrap across lines, so join a continuation onto the previous serial.
    buffer = ""
    for line in text.splitlines():
        line = " ".join(line.split())
        if not line:
            continue
        # Try the line on its own FIRST. Prepending the buffer unconditionally
        # let the page header ("˲મ અિધકાર̒ી હોȳૃો મોબાઈલ નંબર") swallow the
        # first rows, because the joined string no longer starts with a serial.
        match = ROW.match(line)
        candidate = line
        if not match and buffer:
            candidate = f"{buffer} {line}".strip()
            match = ROW.match(candidate)
        if match:
            serial, body, _mobile = match.groups()
            # The mobile never reaches the database.
            cleaned = redact_text(body)
            rows.append(OfficerRow(
                serial=int(serial), raw_text=cleaned.text.strip(),
                designation=cleaned.text.strip() or None,
                had_contact=True,
            ))
            buffer = ""
        elif re.match(r"^\s*\d{1,3}\s*$", candidate):
            buffer = candidate          # a bare serial; its row continues below
        else:
            buffer = candidate if len(candidate) < 300 else ""

    if not rows:
        anomalies.append("no officer rows matched the serial/name/mobile shape")
    return rows, anomalies


def collect(conn: sqlite3.Connection, fetcher: Fetcher) -> dict[str, Any]:
    page = fetcher.get(OFFICERS_PDF, source_slug=SOURCE_SLUG)
    rows, anomalies = parse_officers(page.content)

    district = conn.execute(
        "SELECT id FROM geography WHERE level='DISTRICT' AND name='Devbhumi Dwarka'"
    ).fetchone()
    if district is None:
        raise RuntimeError("district row missing -- run init-db first")
    district_id = int(district["id"])

    stats: dict[str, Any] = {
        "rows": len(rows), "loaded": 0, "contacts_stripped": 0, "anomalies": anomalies,
    }

    for row in rows:
        if not row.raw_text:
            continue
        if row.had_contact:
            stats["contacts_stripped"] = int(stats["contacts_stripped"]) + 1

        # Extraction mangles conjuncts, so this is a designation string that a
        # reviewer must split into name vs office. Store it whole, flagged.
        position_id = repo.upsert_position(
            conn, title=row.raw_text[:120], level="ADMIN",
            body="Devbhumi Dwarka District Panchayat", geography_id=district_id,
            source_slug=SOURCE_SLUG, is_elected=False,
        )
        repo.add_fact(
            conn, subject_type="position", subject_id=position_id,
            predicate="officer_directory_entry_2026",
            value_text=row.raw_text[:400], source_slug=SOURCE_SLUG,
            snapshot_id=page.snapshot_id, observed_at="2026-01-01",
            confidence=0.5,   # lossy Gujarati conjunct extraction
            extraction_method="TEXT_LAYER",
            queue_reason="Gujarati conjunct extraction is lossy -- split name from "
                         "designation against the snapshot before publishing",
            priority=3,
        )
        stats["loaded"] = int(stats["loaded"]) + 1

    repo.log_redaction(
        conn, hits={"PHONE": int(stats["contacts_stripped"])},
        snapshot_id=page.snapshot_id, table_name="position", field_name="title",
    ) if stats["contacts_stripped"] else None

    return stats
