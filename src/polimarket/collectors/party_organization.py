"""Curated district party-organization evidence and structured officeholders."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from polimarket.db import repo, transaction
from polimarket.fetch import Fetcher


@dataclass(frozen=True)
class EvidencePage:
    key: str
    source_slug: str
    url: str
    title: str
    observed_at: str
    markers: tuple[str, ...]
    extraction_status: str = "OK"


PAGES: tuple[EvidencePage, ...] = (
    EvidencePage(
        "bjp_directory", "bjp_gujarat", "https://bjpgujarat.org/district-president/",
        "BJP Gujarat district president and general secretary directory",
        "2026-08-21", ("District President",), "PARTIAL",
    ),
    EvidencePage(
        "bjp_team_2026", "bjp_gujarat",
        "https://bjpgujarat.org/wp-json/wp/v2/election_news/57929",
        "BJP Gujarat — Devbhumi Dwarka organization handover post",
        "2026-02-07", ("દેવભૂમિ દ્વારકા", "નવનિયુક્ત હોદ્દેદારો"), "PARTIAL",
    ),
    EvidencePage(
        "appointment_2023", "nobat",
        "https://www.nobat.com/news_detail.php?news_id=24352632313631313430",
        "Mayurbhai Rambhai Gadhvi appointed Devbhumi Dwarka BJP district president",
        "2023-02-14", ("મયુરભાઈ રામભાઈ ગઢવી", "જિલ્લા ભાજપના પ્રમુખ"),
    ),
    EvidencePage(
        "reappointment_2025", "nobat",
        "https://nobat.com/news5753-nd-6b386243323033353838.html",
        "Mayurbhai Gadhvi repeated as Devbhumi Dwarka BJP district president",
        "2025-03-07", ("મયુરભાઈ રામભાઈ ગઢવી", "રિપિટ"),
    ),
    EvidencePage(
        "current_2026_aajkaal", "aajkaal_daily",
        "https://www.aajkaaldaily.com/news/mahasangham-of-devotion-in-bhimrana",
        "Aajkaal names Mayurbhai Gadhvi as district BJP president",
        "2026-04-03", ("મયુરભાઈ ગઢવી", "જિલ્લા ભાજપ પ્રમુખ"),
    ),
    EvidencePage(
        "current_2026_sanj", "sanj_samachar",
        "https://sanjsamachar.net/news-detail/"
        "District-level-training-class-begins-at-Aradhana-Dham-in-Khambhaliya",
        "Sanj Samachar names Mayurbhai Gadhvi as Devbhumi Dwarka BJP district president",
        "2026-08-10", ("મયુરભાઈ ગઢવી", "દેવભૂમિ દ્વારકા જિલ્લા ભાજપ પ્રમુખ"),
    ),
)

DP_MEMBER_URLS = (
    "https://devbhumidwarkadp.gujarat.gov.in/devbhoomidwarka/documents/"
    "annual-book%202019-20.pdf",
    "https://devbhumidwarkadp.gujarat.gov.in/devbhoomidwarka/documents/"
    "Annual-Report-2020-21.pdf",
)


def _register_document(conn: sqlite3.Connection, page: EvidencePage) -> None:
    conn.execute(
        """INSERT INTO discovered_document
           (url,host,source_id,link_text,found_on,depth,media_hint,relevance)
           VALUES (?,?,?,?,?,0,'html','district')
           ON CONFLICT(url) DO UPDATE SET
             source_id=excluded.source_id, link_text=excluded.link_text,
             relevance='district'""",
        (page.url, urlsplit(page.url).netloc, repo.source_id(conn, page.source_slug),
         page.title, page.url),
    )


def _page_text(content: bytes) -> str:
    decoded = content.decode("utf-8", errors="replace")
    try:
        payload = json.loads(decoded)
    except json.JSONDecodeError:
        payload = decoded

    def strings(value: object):
        if isinstance(value, str):
            yield value
        elif isinstance(value, dict):
            for item in value.values():
                yield from strings(item)
        elif isinstance(value, list):
            for item in value:
                yield from strings(item)

    document = " ".join(strings(payload))
    return " ".join(BeautifulSoup(document, "html.parser").get_text(" ", strip=True).split())


def _snapshot_for_url(conn: sqlite3.Connection, url: str) -> int | None:
    row = conn.execute(
        "SELECT id FROM source_snapshot WHERE url=? ORDER BY fetched_at DESC,id DESC LIMIT 1",
        (url,),
    ).fetchone()
    return int(row["id"]) if row else None


def _verify_fact_once(
    conn: sqlite3.Connection,
    fact_id: int,
    *,
    source_slug: str,
    snapshot_id: int,
    verified_at: str,
) -> None:
    source_id = repo.source_id(conn, source_slug)
    exists = conn.execute(
        """SELECT 1 FROM verification WHERE fact_id=? AND outcome='CONFIRMED'
           AND corroborating_source_id=?""",
        (fact_id, source_id),
    ).fetchone()
    if not exists:
        repo.verify_fact(
            conn, fact_id=fact_id, outcome="CONFIRMED", method="SECOND_SOURCE",
            corroborating_source_slug=source_slug,
            corroborating_snapshot_id=snapshot_id,
            verified_by="party_organization.collector",
            notes=f"Independent current-role observation dated {verified_at}",
        )


def _verify_holding_once(
    conn: sqlite3.Connection,
    holding_id: int,
    *,
    source_slug: str,
    snapshot_id: int,
    observed_at: str,
    method: str = "SECOND_SOURCE",
) -> None:
    source_id = repo.source_id(conn, source_slug)
    exists = conn.execute(
        """SELECT 1 FROM holding_verification WHERE holding_id=? AND outcome='CONFIRMED'
           AND corroborating_source_id=?""",
        (holding_id, source_id),
    ).fetchone()
    if not exists:
        repo.verify_holding(
            conn, holding_id=holding_id, outcome="CONFIRMED", method=method,
            corroborating_source_slug=source_slug,
            corroborating_snapshot_id=snapshot_id,
            verified_by="party_organization.collector",
            notes=f"Evidence observed {observed_at}; confirms the same recorded role.",
        )


def load_mayur_gadhvi(
    conn: sqlite3.Connection,
    snapshots: dict[str, int],
) -> dict[str, int]:
    """Load one canonical identity, its sourced career, and its current role."""
    required = {"appointment_2023", "reappointment_2025",
                "current_2026_aajkaal", "current_2026_sanj"}
    missing = required - snapshots.keys()
    if missing:
        raise ValueError(f"missing required Mayur Gadhvi evidence: {sorted(missing)}")

    district = conn.execute(
        "SELECT id FROM geography WHERE level='DISTRICT' AND name='Devbhumi Dwarka'"
    ).fetchone()
    if not district:
        raise ValueError("Devbhumi Dwarka district geography is not loaded")

    person_id = repo.upsert_person(
        conn, canonical_name="Mayurbhai Rambhai Gadhvi", source_slug="nobat",
        father_or_husband_name="Rambhai Gadhvi", gender="M", status="VERIFIED",
    )
    for alias, script in (
        ("Mayur Gadhvi", "Latn"), ("Mayurbhai Gadhvi", "Latn"),
        ("મયુરભાઈ રામભાઈ ગઢવી", "Gujr"), ("મયુરભાઈ ગઢવી", "Gujr"),
    ):
        repo.add_alias(conn, person_id, alias, "nobat", script=script, kind="SHORT")

    party_id = repo.upsert_party(
        conn, "BJP", "Bharatiya Janata Party", "bjp_gujarat", "NATIONAL"
    )
    president = repo.upsert_position(
        conn, title="District President", level="PARTY_ORG",
        body="Bharatiya Janata Party — Devbhumi Dwarka District",
        geography_id=int(district["id"]), is_elected=False, source_slug="bjp_gujarat",
    )
    general_secretary = repo.upsert_position(
        conn, title="District General Secretary", level="PARTY_ORG",
        body="Bharatiya Janata Party — Devbhumi Dwarka District",
        geography_id=int(district["id"]), is_elected=False, source_slug="nobat",
    )

    repo.add_holding(
        conn, person_id=person_id, position_id=general_secretary, party_id=party_id,
        start_date="2020-12", end_date="2023-02", how_started="APPOINTED",
        how_ended="UNKNOWN", confidence=0.78, status="PROBABLE", source_slug="nobat",
        snapshot_id=snapshots["appointment_2023"], observed_at="2023-02-14",
        last_checked_at="2023-02-14",
    )
    repo.add_holding(
        conn, person_id=person_id, position_id=president, party_id=party_id,
        start_date="2023-02-14", end_date="2025-03-05", how_started="APPOINTED",
        how_ended="TERM_END", confidence=0.9, status="PROBABLE", source_slug="nobat",
        snapshot_id=snapshots["appointment_2023"], observed_at="2023-02-14",
        last_checked_at="2025-03-07",
    )
    current_holding = repo.add_holding(
        conn, person_id=person_id, position_id=president, party_id=party_id,
        start_date="2025-03-06", how_started="APPOINTED", confidence=0.96,
        status="PROBABLE", source_slug="nobat",
        snapshot_id=snapshots["reappointment_2025"], observed_at="2025-03-07",
        last_checked_at="2026-08-10",
    )
    _verify_holding_once(
        conn, current_holding, source_slug="sanj_samachar",
        snapshot_id=snapshots["current_2026_sanj"], observed_at="2026-08-10",
    )

    role_fact = repo.add_fact(
        conn, subject_type="person", subject_id=person_id, predicate="current_party_role",
        value_text="District President, Bharatiya Janata Party — Devbhumi Dwarka",
        source_slug="aajkaal_daily", snapshot_id=snapshots["current_2026_aajkaal"],
        observed_at="2026-04-03", valid_from="2025-03-06", confidence=0.94,
        status="PROBABLE", extraction_method="CURATED_HTML",
    )
    _verify_fact_once(
        conn, role_fact, source_slug="sanj_samachar",
        snapshot_id=snapshots["current_2026_sanj"], verified_at="2026-08-10",
    )
    repo.add_fact(
        conn, subject_type="person", subject_id=person_id,
        predicate="district_party_president_first_appointed_on",
        value_date="2023-02-14", source_slug="nobat",
        snapshot_id=snapshots["appointment_2023"], observed_at="2023-02-14",
        confidence=0.9, extraction_method="CURATED_HTML",
    )
    repo.add_fact(
        conn, subject_type="person", subject_id=person_id,
        predicate="district_party_president_current_term_started_on",
        value_date="2025-03-06", source_slug="nobat",
        snapshot_id=snapshots["reappointment_2025"], observed_at="2025-03-07",
        confidence=0.86, extraction_method="CURATED_INFERENCE",
        queue_reason="Date inferred from a 7 March report saying the event was yesterday",
        priority=3,
    )
    repo.add_fact(
        conn, subject_type="person", subject_id=person_id,
        predicate="reported_political_background",
        value_text=("Former Devbhumi Dwarka District Panchayat member; reported former "
                    "opposition leader for four years and ruling-party leader for two years; "
                    "district BJP general secretary from December 2020."),
        source_slug="nobat", snapshot_id=snapshots["appointment_2023"],
        observed_at="2023-02-14", confidence=0.76, extraction_method="CURATED_HTML",
        queue_reason="Corroborate reported prior leadership roles and exact tenure dates",
        priority=2,
    )

    dp_snapshots = [sid for url in DP_MEMBER_URLS if (sid := _snapshot_for_url(conn, url))]
    if dp_snapshots:
        member = repo.upsert_position(
            conn, title="Member", level="DISTRICT",
            body="Devbhumi Dwarka District Panchayat",
            geography_id=int(district["id"]), is_elected=True,
            source_slug="district_panchayat",
        )
        member_holding = repo.add_holding(
            conn, person_id=person_id, position_id=member, source_slug="district_panchayat",
            end_date="last documented FY2020-21", how_ended="UNKNOWN",
            confidence=0.96, status="PROBABLE",
            snapshot_id=dp_snapshots[-1], observed_at="2021-03-31",
            last_checked_at="2021-03-31",
        )
        if len(dp_snapshots) > 1:
            _verify_holding_once(
                conn, member_holding, source_slug="district_panchayat",
                snapshot_id=dp_snapshots[0], observed_at="2021-03-31",
                method="SOURCE_REFETCH",
            )

    return {
        "person_id": person_id,
        "current_holding_id": current_holding,
        "facts": conn.execute(
            """SELECT count(*) c FROM fact WHERE subject_type='person' AND subject_id=?
               AND is_current=1 AND status!='RETRACTED'""",
            (person_id,),
        ).fetchone()["c"],
        "holdings": conn.execute(
            "SELECT count(*) c FROM position_holding WHERE person_id=?", (person_id,)
        ).fetchone()["c"],
    }


def collect(conn: sqlite3.Connection, fetcher: Fetcher) -> dict[str, object]:
    snapshots: dict[str, int] = {}
    errors: list[dict[str, str]] = []
    fetched = cached = 0
    for page in PAGES:
        _register_document(conn, page)
        try:
            response = fetcher.get(page.url, source_slug=page.source_slug)
            text = _page_text(response.content)
            missing = [marker for marker in page.markers if marker not in text]
            if missing:
                raise ValueError(f"expected markers absent: {missing}")
            snapshots[page.key] = int(response.snapshot_id)
            fetched += int(not response.from_cache)
            cached += int(response.from_cache)
            conn.execute(
                """UPDATE discovered_document SET snapshot_id=?,byte_size=?,fetch_status='FETCHED',
                   fetch_error=NULL,extraction_status=? WHERE url=?""",
                (response.snapshot_id, len(response.content), page.extraction_status, page.url),
            )
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
            errors.append({"key": page.key, "error": error})
            conn.execute(
                "UPDATE discovered_document SET fetch_status='FAILED',fetch_error=? WHERE url=?",
                (error, page.url),
            )

    structured = None
    required = {"appointment_2023", "reappointment_2025",
                "current_2026_aajkaal", "current_2026_sanj"}
    if required <= snapshots.keys():
        with transaction(conn):
            structured = load_mayur_gadhvi(conn, snapshots)
    return {
        "pages": len(PAGES), "fetched": fetched, "cached": cached,
        "snapshots": snapshots, "structured": structured, "errors": errors,
    }


__all__ = ["PAGES", "collect", "load_mayur_gadhvi"]
