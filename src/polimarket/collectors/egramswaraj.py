"""eGramSwaraj elected-representative collector -- the local layer.

This closes the biggest gap in the project. Everything before this had ZERO
locally elected members; the spec expects ~2,500.

The route matters. `egramswaraj.gov.in/meri_panchayat/api/` is auth-gated (401)
and was wrongly taken as proof the whole site was closed. The legacy Struts
`.do` report endpoints are a completely separate, unauthenticated surface that
returns JSON:

    ElectedZpReport.do?stateId=24                 -> districts
    ElectedBpReport.do?stateId=24&code=<district> -> blocks/talukas
    gpProfileGpReport.do?stateId=24&code=<block>  -> gram panchayats + codes
    ElectedMemberRepresent.do?code=<gp>&stateCode=24&level=V -> member names

Honest limits, all encoded below:

* **This is NOT the April 2026 cohort.** The `year` parameter is inert -- the
  same figures come back for 2021-2022 and 2026-2027. It is a rolling "active"
  register, most likely the 2021 term. Facts are dated accordingly and the
  cohort is recorded as unknown rather than guessed.
* **Coverage is partial.** Roughly 80% of gram panchayats return members; the
  rest return an empty list. The per-GP counts endpoint is used as a coverage
  oracle so the gap is measured, not hidden.
* **The source mislabels ward members as "TALATI"** -- a talati-cum-mantri is a
  salaried clerk, not an elected post. A row with a ward name is treated as a
  ward member and the source's own label is preserved for audit.
* **Junk rows exist** ("aaaaaaaaaaaaa"). They are filtered and counted.
* **No party affiliation** is present at any level. Gram panchayat polls in
  Gujarat are formally non-party, so this is a property of the source, not a
  gap we can close here.
* Phone and email arrive already masked by the source, so nothing sensitive is
  stored -- but they are dropped rather than kept as masked strings.
"""

from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass, field
from typing import Any

from polimarket.db import repo
from polimarket.fetch import Fetcher

SOURCE_SLUG = "egramswaraj"
BASE = "https://egramswaraj.gov.in"
GUJARAT_STATE_ID = 24
DEVBHUMI_DWARKA_CODE = 274431

# The register is rolling and undated; treat it as the previous term.
OBSERVED_AT = "2026-08-21"
COHORT_NOTE = "rolling active register; year parameter is inert, cohort unverified"

# A name that is one character repeated, or almost, is placeholder junk.
JUNK = re.compile(r"^(.)\1{3,}$|^[a-z]{1,2}\1*$", re.IGNORECASE)


@dataclass
class Member:
    name: str
    designation: str
    ward: str | None
    gender: str | None

    @property
    def is_sarpanch(self) -> bool:
        return "SARPANCH" in self.designation.upper()

    @property
    def role(self) -> str:
        # A ward name means an elected ward member regardless of what the
        # source calls the designation.
        if self.is_sarpanch:
            return "Sarpanch"
        if self.ward:
            return "Gram Panchayat Member"
        return self.designation.title() or "Gram Panchayat Member"


@dataclass
class Stats:
    talukas: int = 0
    gram_panchayats: int = 0
    gps_with_members: int = 0
    gps_empty: int = 0
    members_loaded: int = 0
    sarpanches: int = 0
    junk_filtered: int = 0
    talati_relabelled: int = 0
    expected_members: int = 0
    notes: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        d = {k: v for k, v in self.__dict__.items()}
        if self.expected_members:
            d["coverage_pct"] = round(100 * self.members_loaded / self.expected_members, 1)
        return d


def _get_json(fetcher: Fetcher, path: str, params: dict[str, Any]) -> Any:
    """Fetch and parse. The endpoint signals rate limiting with an HTML body
    under a 500, so a non-JSON payload is treated as a retryable refusal."""
    result = fetcher.get(f"{BASE}/{path}", source_slug=SOURCE_SLUG, params=params,
                         snapshot=False)
    text = result.text().strip()
    if not text.startswith(("[", "{")):
        raise RuntimeError(f"{path}: expected JSON, got {text[:80]!r} "
                           "(eGramSwaraj rate-limits with an HTML body)")
    return json.loads(text)


def is_junk(name: str) -> bool:
    cleaned = name.strip()
    if len(cleaned) < 3:
        return True
    letters = re.sub(r"[^A-Za-z]", "", cleaned)
    # "aaaaaaaaaaaaa", "bbbbbbbbbb" -- a single repeated character.
    return bool(letters) and len(set(letters.lower())) == 1


def collect(conn: sqlite3.Connection, fetcher: Fetcher) -> dict[str, Any]:
    stats = Stats()

    district = conn.execute(
        "SELECT id FROM geography WHERE level='DISTRICT' AND name='Devbhumi Dwarka'"
    ).fetchone()
    if district is None:
        raise RuntimeError("district row missing -- run init-db first")

    taluka_ids = {
        row["name"].lower(): int(row["id"])
        for row in conn.execute("SELECT id, name FROM geography WHERE level='TALUKA'")
    }
    # eGramSwaraj spells two of them differently from the revenue names.
    aliases = {"khambhalia": "khambhaliya", "dwarka": "okhamandal"}

    blocks = _get_json(fetcher, "ElectedBpReport.do",
                       {"stateId": GUJARAT_STATE_ID, "code": DEVBHUMI_DWARKA_CODE,
                        "year": "2026-2027"})

    for block in blocks:
        block_name = str(block.get("name") or "").strip()
        block_code = block.get("code")
        if not block_code:
            continue
        stats.talukas += 1
        stats.expected_members += int(block.get("maleCount") or 0) + int(
            block.get("femaleCount") or 0)

        key = aliases.get(block_name.lower(), block_name.lower())
        parent_id = taluka_ids.get(key)
        if parent_id is None:
            stats.notes.append(f"taluka {block_name!r} not matched to a geography row")
            continue

        gps = _get_json(fetcher, "gpProfileGpReport.do",
                        {"stateId": GUJARAT_STATE_ID, "code": block_code,
                         "year": "2026-2027"})

        for gp in gps:
            gp_code, gp_name = gp.get("code"), str(gp.get("name") or "").strip()
            if not gp_code or not gp_name:
                continue
            stats.gram_panchayats += 1

            gp_id = repo.upsert_geography(
                conn, level="GRAM_PANCHAYAT", name=gp_name, source_slug=SOURCE_SLUG,
                parent_id=parent_id,
                extra={"egramswaraj_code": gp_code, "block_code": block_code},
            )
            repo.add_fact(
                conn, subject_type="geography", subject_id=gp_id,
                predicate="egramswaraj_gp_code", value_text=str(gp_code),
                source_slug=SOURCE_SLUG, observed_at=OBSERVED_AT, confidence=0.9,
            )

            members = _get_json(fetcher, "ElectedMemberRepresent.do",
                                {"code": gp_code, "stateCode": GUJARAT_STATE_ID,
                                 "level": "V"})
            if not members:
                stats.gps_empty += 1
                continue
            stats.gps_with_members += 1

            position = repo.upsert_position(
                conn, title="Gram Panchayat Sarpanch", level="GRAM_PANCHAYAT",
                body=f"{gp_name} Gram Panchayat", geography_id=gp_id,
                source_slug=SOURCE_SLUG, is_elected=True)
            member_position = repo.upsert_position(
                conn, title="Gram Panchayat Member", level="GRAM_PANCHAYAT",
                body=f"{gp_name} Gram Panchayat", geography_id=gp_id,
                source_slug=SOURCE_SLUG, is_elected=True)

            for raw in members:
                name = str(raw.get("electedname") or "").strip()
                if not name or is_junk(name):
                    stats.junk_filtered += 1
                    continue
                designation = str(raw.get("designationname") or "").strip()
                ward = raw.get("wardName")
                gender = {"Male": "M", "Female": "F"}.get(raw.get("gender") or "")

                member = Member(name=name, designation=designation,
                                ward=str(ward) if ward else None, gender=gender)
                if not member.is_sarpanch and designation.upper() == "TALATI":
                    stats.talati_relabelled += 1

                # Names arrive in inconsistent casing; store as published.
                person_id = repo.upsert_person(
                    conn, canonical_name=name.title(), source_slug=SOURCE_SLUG,
                    gender=gender)

                repo.add_holding(
                    conn, person_id=person_id,
                    position_id=position if member.is_sarpanch else member_position,
                    source_slug=SOURCE_SLUG, how_started="ELECTED",
                    # Undated rolling register, single source, junk present.
                    confidence=0.55, status="PROBABLE",
                )
                repo.add_fact(
                    conn, subject_type="person", subject_id=person_id,
                    predicate="local_body_role",
                    value_text=f"{member.role} | {gp_name} | ward={member.ward or '-'} "
                               f"| source_designation={designation}",
                    source_slug=SOURCE_SLUG, observed_at=OBSERVED_AT,
                    confidence=0.55,
                    queue_reason=COHORT_NOTE, priority=4,
                )
                stats.members_loaded += 1
                if member.is_sarpanch:
                    stats.sarpanches += 1

    stats.notes.append(COHORT_NOTE)
    stats.notes.append("no party affiliation available -- GP polls in Gujarat are "
                       "formally non-party")
    return stats.as_dict()
