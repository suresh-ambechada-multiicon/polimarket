"""Gujarati roster PDFs -> position rows.

The district and taluka panchayats publish staff rosters as PDFs: Talati-cum-
Mantri lists (the village-level revenue officer, one per gram-panchayat sejo),
VCE (Village Computer Entrepreneur) lists, branch-wise officer lists, and
administrative officer lists. Several are real Unicode Gujarati and therefore
extractable; some are legacy-font or scanned and are not.

This loader is deliberately generic: it reads whatever has already been fetched
and classified `OK`, rather than hard-coding URLs, because `discovered_document`
is now the inventory of record.

Three things it is careful about:

* **Mobile numbers are stripped before the write.** Every one of these rosters
  carries them; §7 keeps them out of the database entirely.
* **Gujarati conjunct extraction is lossy.** "શ્રી" decodes as "ԃી" and letters
  mangle, so a row is stored as an opaque roster line at low confidence with a
  review flag -- not split into a clean name we cannot actually vouch for.
* **A roster is not an election result.** These are appointed officials, so
  positions are written with is_elected=False. They are NOT the ~2,500 elected
  members, and must never be presented as such.
"""

from __future__ import annotations

import io
import re
import sqlite3
from dataclasses import dataclass
from typing import Any

from pypdf import PdfReader

from polimarket.db import repo
from polimarket.redaction import redact_text

SOURCE_SLUG = "gujarat_panchayat"

# Roster documents, matched against discovered_document.url.
ROSTER_PATTERNS: tuple[tuple[str, str, str], ...] = (
    ("%Talati%", "Talati-cum-Mantri", "GRAM_PANCHAYAT"),
    ("%tcm%", "Talati-cum-Mantri", "GRAM_PANCHAYAT"),
    ("%VCE%", "Village Computer Entrepreneur", "GRAM_PANCHAYAT"),
    ("%branch-24%", "District Panchayat branch officer", "DISTRICT"),
    ("%branch24%", "District Panchayat branch officer", "DISTRICT"),
    ("%addministrative%officer%", "Taluka administrative officer", "TALUKA"),
    ("%Staff%", "Taluka panchayat staff", "TALUKA"),
    ("%vahivati-adhikari%", "District administrative officer", "DISTRICT"),
)

# "<serial> <text...>" with an optional trailing mobile that we discard.
ROW = re.compile(r"^\s*(\d{1,3})\s+(.+?)\s*$")
MOBILE = re.compile(r"\b[6-9]\d{9}\b")
MIN_GUJARATI = 30


@dataclass
class RosterRow:
    serial: int
    text: str
    had_contact: bool


def parse_roster(content: bytes) -> tuple[list[RosterRow], list[str]]:
    try:
        reader = PdfReader(io.BytesIO(content))
        text = "\n".join((page.extract_text() or "") for page in reader.pages)
    except Exception as exc:
        return [], [f"unreadable PDF ({type(exc).__name__}: {exc})"]

    if not text.strip():
        return [], ["no text layer -- scanned, needs OCR"]

    gujarati = sum(1 for ch in text if "઀" <= ch <= "૿")
    latin_words = re.findall(r"[A-Za-z]{3,}", text)
    if gujarati < MIN_GUJARATI and len(latin_words) < 5:
        return [], ["neither Unicode Gujarati nor readable Latin -- likely a legacy font"]

    rows: list[RosterRow] = []
    anomalies: list[str] = []
    seen_text: set[str] = set()

    for line in text.splitlines():
        line = " ".join(line.split())
        if not line:
            continue
        match = ROW.match(line)
        if not match:
            continue
        serial, body = match.groups()
        had_contact = bool(MOBILE.search(body))
        cleaned = redact_text(body)
        body_clean = cleaned.text.strip()
        if len(body_clean) < 3:
            continue
        # Branch rosters restart numbering per page/section, so two different
        # officers legitimately share a serial. Deduping on the serial alone
        # silently dropped real rows -- key on the row content instead.
        number = int(serial)
        key = body_clean.casefold()
        if key in seen_text:
            continue
        seen_text.add(key)
        rows.append(RosterRow(serial=number, text=body_clean, had_contact=had_contact))

    if not rows:
        anomalies.append("no numbered roster rows matched")
    return rows, anomalies


def load_all(conn: sqlite3.Connection) -> dict[str, Any]:
    """Load every fetched, readable roster document into position rows."""
    district = conn.execute(
        "SELECT id FROM geography WHERE level='DISTRICT' AND name='Devbhumi Dwarka'"
    ).fetchone()
    if district is None:
        raise RuntimeError("district row missing -- run init-db first")
    district_id = int(district["id"])

    stats: dict[str, Any] = {
        "documents": 0, "rows_loaded": 0, "contacts_stripped": 0,
        "skipped_documents": [], "anomalies": [],
    }

    for pattern, title, level in ROSTER_PATTERNS:
        docs = conn.execute(
            """SELECT id, url, snapshot_id FROM discovered_document
               WHERE url LIKE ? AND snapshot_id IS NOT NULL
                 AND extraction_status IN ('OK','PARTIAL')""",
            (pattern,),
        ).fetchall()

        for doc in docs:
            content = repo.snapshot_bytes(conn, int(doc["snapshot_id"]))
            rows, anomalies = parse_roster(content)
            if not rows:
                stats["skipped_documents"] = list(stats["skipped_documents"]) + [
                    {"url": doc["url"], "reason": anomalies[0] if anomalies else "no rows"}]
                continue

            stats["documents"] = int(stats["documents"]) + 1
            if anomalies:
                stats["anomalies"] = list(stats["anomalies"]) + [
                    f"{doc['url'].rsplit('/', 1)[-1]}: {a}" for a in anomalies[:3]]

            for row in rows:
                if row.had_contact:
                    stats["contacts_stripped"] = int(stats["contacts_stripped"]) + 1

                position_id = repo.upsert_position(
                    conn, title=f"{title}: {row.text[:100]}", level=level,
                    body="Devbhumi Dwarka District Panchayat",
                    geography_id=district_id, source_slug=SOURCE_SLUG,
                    seat_label=str(row.serial), is_elected=False,
                )
                repo.add_fact(
                    conn, subject_type="position", subject_id=position_id,
                    predicate="roster_entry",
                    value_text=row.text[:400], source_slug=SOURCE_SLUG,
                    snapshot_id=int(doc["snapshot_id"]),
                    observed_at="2026-01-01", confidence=0.5,
                    extraction_method="TEXT_LAYER",
                    queue_reason="Gujarati conjunct extraction is lossy -- split name from "
                                 "jurisdiction against the snapshot before publishing",
                    priority=4,
                )
                stats["rows_loaded"] = int(stats["rows_loaded"]) + 1

    if stats["contacts_stripped"]:
        repo.log_redaction(
            conn, hits={"PHONE": int(stats["contacts_stripped"])},
            table_name="position", field_name="title")
    return stats
