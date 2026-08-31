"""devbhumidwarka.nic.in collector.

Two pages carry structured data:
  /village-panchayats/  taluka -> GP count -> per-taluka GP list PDF
  /constituencies/      sitting MP and MLAs

The GP list PDFs have a real text layer in Latin script (`Sr.No Taluka GPName`),
so the 239 gram panchayats are obtainable here without waiting on LGD. LGD codes
still have to be backfilled later -- names alone are not a stable key.

The site was last updated Dec 2024; everything it yields is marked accordingly.
"""

from __future__ import annotations

import io
import re
import sqlite3
from difflib import SequenceMatcher
from pathlib import Path
from dataclasses import dataclass

from bs4 import BeautifulSoup
from pypdf import PdfReader

from polimarket.db import repo
from polimarket.fetch import Fetcher

SOURCE_SLUG = "district_site"
BASE = "https://devbhumidwarka.nic.in"

# The site's taluka labels are not the revenue names used in the spec.
# "Dwarka" taluka on the panchayat page is Okhamandal (39 GPs).
TALUKA_ALIASES: dict[str, str] = {
    "khambhalia": "Khambhaliya",
    "khambhaliya": "Khambhaliya",
    "bhanvad": "Bhanvad",
    "kalyanpur": "Kalyanpur",
    "dwarka": "Okhamandal",
    "okhamandal": "Okhamandal",
}

# Verified in spec §1; a parse that disagrees is a parse failure, not a finding.
EXPECTED_GP_COUNTS: dict[str, int] = {
    "Khambhaliya": 86, "Kalyanpur": 62, "Bhanvad": 52, "Okhamandal": 39,
}

GP_LINE = re.compile(r"^\s*(\d{1,4})\s+(\S+)\s+(.+?)\s*$")


def canonical_taluka(raw: str) -> str | None:
    return TALUKA_ALIASES.get(raw.strip().lower().replace(" ", ""))


@dataclass
class TalukaGPList:
    taluka: str
    declared_count: int
    pdf_url: str


def parse_panchayat_index(html: str) -> list[TalukaGPList]:
    """Read the taluka -> count -> PDF table off /village-panchayats/."""
    soup = BeautifulSoup(html, "lxml")
    out: list[TalukaGPList] = []

    for table in soup.find_all("table"):
        for row in table.find_all("tr"):
            cells = row.find_all(["td", "th"])
            link = row.find("a", href=True)
            if len(cells) < 2 or link is None:
                continue
            taluka = canonical_taluka(cells[0].get_text(strip=True))
            count = cells[1].get_text(strip=True)
            if taluka is None or not count.isdigit():
                continue
            href = link["href"]
            if ".pdf" not in href.lower():
                continue
            out.append(TalukaGPList(taluka, int(count), href))

    return out


def parse_gp_pdf(content: bytes, expected_taluka: str) -> tuple[list[str], list[str]]:
    """Extract GP names from one taluka PDF. Returns (names, anomalies)."""
    # A truncated or malformed download must not take the whole run down.
    try:
        reader = PdfReader(io.BytesIO(content))
        text = "\n".join((page.extract_text() or "") for page in reader.pages)
    except Exception as exc:
        return [], [f"unreadable PDF ({type(exc).__name__}: {exc})"]

    if not text.strip():
        return [], ["no text layer -- the PDF is scanned and needs OCR"]
    return parse_gp_lines(text, expected_taluka)


def parse_gp_lines(text: str, expected_taluka: str) -> tuple[list[str], list[str]]:
    """Parse `Sr.No Taluka GPName` rows. Kept separate from PDF extraction so
    the row rules are testable without synthesising a PDF."""
    names: list[str] = []
    anomalies: list[str] = []
    seen_serials: set[int] = set()

    for line in text.splitlines():
        line = line.strip()
        if not line or line.lower().startswith("sr.no"):
            continue
        match = GP_LINE.match(line)
        if not match:
            anomalies.append(f"unparsed line: {line[:60]!r}")
            continue

        serial, taluka_token, gp_name = match.groups()
        if canonical_taluka(taluka_token) != expected_taluka:
            anomalies.append(
                f"row {serial}: taluka {taluka_token!r} is not {expected_taluka}"
            )
            continue
        if int(serial) in seen_serials:
            anomalies.append(f"duplicate serial {serial}")
        seen_serials.add(int(serial))

        # Names arrive in mixed case in the source; store as published.
        names.append(" ".join(gp_name.split()))

    return names, anomalies


def collect_gram_panchayats(conn: sqlite3.Connection, fetcher: Fetcher) -> dict[str, object]:
    """Load the 239 gram panchayats as GRAM_PANCHAYAT geography rows."""
    index_page = fetcher.get(f"{BASE}/village-panchayats/", source_slug=SOURCE_SLUG)
    lists = parse_panchayat_index(index_page.text())
    if not lists:
        raise RuntimeError("no taluka/PDF rows found -- the page layout changed")

    taluka_ids = {
        row["name"]: row["id"]
        for row in conn.execute("SELECT id, name FROM geography WHERE level='TALUKA'")
    }

    stats: dict[str, object] = {"talukas": len(lists), "gps_loaded": 0, "anomalies": []}

    for entry in lists:
        parent_id = taluka_ids.get(entry.taluka)
        if parent_id is None:
            raise RuntimeError(f"taluka {entry.taluka} missing -- run init-db seed first")

        pdf = fetcher.get(entry.pdf_url, source_slug=SOURCE_SLUG)
        names, anomalies = parse_gp_pdf(pdf.content, entry.taluka)
        anomalies += _check_counts(conn, entry.taluka, len(names),
                                   entry.declared_count, int(parent_id))

        stats["gps_loaded"] = int(stats["gps_loaded"]) + _load_gp_names(
            conn, taluka=entry.taluka, parent_id=int(parent_id), names=names,
            pdf_url=entry.pdf_url, snapshot_id=pdf.snapshot_id,
        )
        stats["anomalies"] = list(stats["anomalies"]) + anomalies  # type: ignore[arg-type]

    return stats


def _load_gp_names(
    conn: sqlite3.Connection,
    *,
    taluka: str,
    parent_id: int,
    names: list[str],
    pdf_url: str,
    snapshot_id: int | None,
) -> int:
    """Insert GRAM_PANCHAYAT rows plus a provenance fact for each name."""
    loaded = 0
    for name in names:
        gp_id = repo.upsert_geography(
            conn, level="GRAM_PANCHAYAT", name=name, source_slug=SOURCE_SLUG,
            parent_id=parent_id,
            extra={"source_pdf": pdf_url, "site_taluka_label": taluka},
        )
        # Provenance for the name itself, so a later LGD rename supersedes
        # rather than silently overwrites.
        repo.add_fact(
            conn, subject_type="geography", subject_id=gp_id,
            predicate="name_as_published", value_text=name,
            source_slug=SOURCE_SLUG, snapshot_id=snapshot_id,
            observed_at="2024-12-01",  # the site's own last-updated date
            confidence=0.85,
        )
        loaded += 1
    return loaded


def _check_counts(
    conn: sqlite3.Connection, taluka: str, extracted: int, declared: int, parent_id: int
) -> list[str]:
    expected = EXPECTED_GP_COUNTS[taluka]
    if extracted == declared == expected:
        return []
    note = (f"{taluka}: extracted {extracted}, page declares {declared}, "
            f"spec says {expected}")
    repo.queue_review(conn, reason=note, subject_type="geography",
                      subject_id=parent_id, priority=2)
    return [note]


def collect_gram_panchayats_from_dir(
    conn: sqlite3.Connection, fetcher: Fetcher, directory: str | Path
) -> dict[str, object]:
    """Ingest manually downloaded GP PDFs.

    cdn.s3waas.gov.in serves these PDFs but its robots.txt is a blanket
    `Disallow: /`, so they are not fetched automatically. The index page is
    still read live (that host permits it) to recover each taluka's declared
    count and the canonical PDF URL, so provenance points at the real source
    rather than at a local path.

    Files are matched to talukas by name: GP-Khambhaliya.pdf, GP-Bhanvad.pdf,
    GP-Dwarka.pdf, GP-Kalyanpur.pdf.
    """
    directory = Path(directory)
    if not directory.is_dir():
        raise RuntimeError(f"{directory} is not a directory")

    index_page = fetcher.get(f"{BASE}/village-panchayats/", source_slug=SOURCE_SLUG)
    index = {entry.taluka: entry for entry in parse_panchayat_index(index_page.text())}

    taluka_ids = {
        row["name"]: row["id"]
        for row in conn.execute("SELECT id, name FROM geography WHERE level='TALUKA'")
    }

    files: dict[str, Path] = {}
    for path in sorted(directory.glob("*.pdf")):
        stem = path.stem
        label = stem.split("-", 1)[1] if "-" in stem else stem
        taluka = canonical_taluka(label)
        if taluka is None:
            continue
        files[taluka] = path

    stats: dict[str, object] = {
        "files_found": len(files), "gps_loaded": 0,
        "anomalies": [], "missing_files": [],
    }

    for taluka in EXPECTED_GP_COUNTS:
        path = files.get(taluka)
        if path is None:
            stats["missing_files"] = list(stats["missing_files"]) + [taluka]  # type: ignore[arg-type]
            continue

        parent_id = taluka_ids.get(taluka)
        if parent_id is None:
            raise RuntimeError(f"taluka {taluka} missing -- run init-db seed first")

        content = path.read_bytes()
        entry = index.get(taluka)
        snapshot_id = repo.record_snapshot(
            conn, source_slug=SOURCE_SLUG,
            url=entry.pdf_url if entry else f"{BASE}/village-panchayats/#{taluka}",
            content=content, media_type="application/pdf",
            request_params={"retrieval": "manual", "local_file": path.name,
                            "reason": "cdn.s3waas.gov.in robots.txt disallows all crawlers"},
            ingest_run_id=fetcher.ingest_run_id,
        )

        names, anomalies = parse_gp_pdf(content, taluka)
        declared = entry.declared_count if entry else EXPECTED_GP_COUNTS[taluka]
        anomalies += _check_counts(conn, taluka, len(names), declared, int(parent_id))

        stats["gps_loaded"] = int(stats["gps_loaded"]) + _load_gp_names(
            conn, taluka=taluka, parent_id=int(parent_id), names=names,
            pdf_url=entry.pdf_url if entry else str(path), snapshot_id=snapshot_id,
        )
        stats["anomalies"] = list(stats["anomalies"]) + anomalies  # type: ignore[arg-type]

    return stats


def parse_constituencies(html: str) -> list[dict[str, str]]:
    """Sitting MP and MLAs. Contact columns are deliberately not extracted --
    §7 keeps phone and email out of the database."""
    soup = BeautifulSoup(html, "lxml")
    people: list[dict[str, str]] = []

    for table in soup.find_all("table"):
        header = [c.get_text(strip=True).lower() for c in table.find_all("tr")[0].find_all(["th", "td"])]
        if not any("name" in h for h in header):
            continue
        role = "MP" if any("mp" in h for h in header) else "MLA"
        name_col = next(i for i, h in enumerate(header) if "name" in h)

        for row in table.find_all("tr")[1:]:
            cells = [c.get_text(" ", strip=True) for c in row.find_all(["td", "th"])]
            if len(cells) <= name_col:
                continue
            constituency = cells[0]
            number = re.match(r"\s*(\d+)", constituency)
            people.append({
                "role": role,
                "constituency_raw": constituency,
                "constituency_number": number.group(1) if number else "",
                "name_raw": cells[name_col],
            })

    return people


def names_match(a: str, b: str) -> tuple[bool, float]:
    """Compare two transliterations of the same Indian name.

    Two distinct failure modes to absorb: vowel-length variation
    ("Punamben Madam" / "Poonamben Maadam") and a dropped patronymic
    ("Pabubha Manek" / "Pabubha Virambha Manek"). A subset of tokens is
    treated as a match; otherwise fall back to a similarity ratio.
    """
    norm = lambda s: re.sub(r"[^a-z ]", "", s.lower()).split()
    ta, tb = set(norm(a)), set(norm(b))
    if ta and tb and (ta <= tb or tb <= ta):
        return True, 1.0

    flat = lambda s: re.sub(r"[^a-z]", "", s.lower())
    ratio = SequenceMatcher(None, flat(a), flat(b)).ratio()
    return ratio >= 0.85, ratio


def strip_honorific(name: str) -> str:
    return re.sub(r"^\s*(shri|smt|dr|kum|mr|mrs|ms)\.?\s+", "", name, flags=re.IGNORECASE).strip()


def collect_constituencies(conn: sqlite3.Connection, fetcher: Fetcher) -> dict[str, object]:
    """Cross-check the site's sitting members against what is already loaded.

    This is a verification pass, not an import: the seed already holds these
    three from ECI. Agreement promotes the holding; disagreement queues review
    rather than overwriting.
    """
    page = fetcher.get(f"{BASE}/constituencies/", source_slug=SOURCE_SLUG)
    rows = parse_constituencies(page.text())
    stats: dict[str, object] = {"rows": len(rows), "agreed": 0, "disagreed": 0, "notes": []}

    for row in rows:
        if not row["constituency_number"]:
            continue
        kind = "PC" if row["role"] == "MP" else "AC"
        found = conn.execute(
            """SELECT p.id, p.canonical_name FROM position_holding ph
               JOIN person p ON p.id = ph.person_id
               JOIN position pos ON pos.id = ph.position_id
               JOIN constituency c ON c.id = pos.constituency_id
               WHERE c.kind=? AND c.number=? AND ph.end_date IS NULL""",
            (kind, int(row["constituency_number"])),
        ).fetchone()

        site_name = strip_honorific(row["name_raw"])
        if found is None:
            stats["notes"] = list(stats["notes"]) + [
                f"{kind}-{row['constituency_number']}: site lists {site_name}, nothing loaded"
            ]
            continue

        # Name forms differ across sources ("Punamben Madam" vs "Poonamben
        # Maadam"), so record the site's spelling as an alias and compare loosely.
        repo.add_alias(conn, int(found["id"]), site_name, SOURCE_SLUG,
                       kind="TRANSLITERATION")
        matched, ratio = names_match(site_name, found["canonical_name"])
        if matched:
            stats["agreed"] = int(stats["agreed"]) + 1
        else:
            stats["disagreed"] = int(stats["disagreed"]) + 1
            note = (f"{kind}-{row['constituency_number']}: site says {site_name!r}, "
                    f"loaded {found['canonical_name']!r} (similarity {ratio:.2f})")
            stats["notes"] = list(stats["notes"]) + [note]
            repo.queue_review(conn, reason=note, subject_type="person",
                              subject_id=int(found["id"]), priority=1)

    return stats
