"""Local Government Directory, via its OGD mirror.

Scope warning learned the hard way: the LGD resources published on OGD cover
**urban** local bodies only. A Gujarat pull returns 232 rows -- municipalities,
municipal corporations and one notified area council -- and zero panchayat-type
rows. The 239 gram panchayats are not obtainable here; that needs the LGD site
itself or the district PDFs.

What this collector is good for: authoritative LGD codes for the nagarpalikas,
which is what turns a name into a joinable key.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from typing import Any

from polimarket.collectors import ogd
from polimarket.db import repo
from polimarket.fetch import Fetcher

SOURCE_SLUG = "lgd"

RESOURCES = {
    "local_bodies_pincode": "71818d1a-c114-46cb-aa9b-56ed70d4bc4a",
    "districts": "37231365-78ba-44d5-ac22-3deec40b9197",
    "states": "a71e60f0-a21d-43de-a6c5-fa5d21600cdb",
}

# LGD names drop the trailing 'ya' the district site uses.
NAGARPALIKA_ALIASES = {"Khambhalia": "Khambhaliya"}


def gujarat_local_bodies(fetcher: Fetcher) -> Iterator[dict[str, Any]]:
    yield from ogd.fetch_resource(
        fetcher, RESOURCES["local_bodies_pincode"],
        filters={"stateNameEnglish": "Gujarat"}, limit=1000,
    )


def backfill_nagarpalika_codes(conn: sqlite3.Connection, fetcher: Fetcher) -> dict[str, object]:
    """Attach LGD codes to the nagarpalika rows already in geography.

    Names are matched exactly after aliasing -- no fuzzy matching on a key.
    Unmatched nagarpalikas are queued, not guessed at.
    """
    by_name: dict[str, dict[str, Any]] = {}
    for record in gujarat_local_bodies(fetcher):
        name = (record.get("localBodyNameEnglish") or "").strip()
        canonical = NAGARPALIKA_ALIASES.get(name, name)
        # Jamnagar appears twice (one row per PIN); first row wins the code.
        by_name.setdefault(canonical.lower(), record)

    ours = conn.execute(
        "SELECT id, name, lgd_code FROM geography WHERE level='NAGARPALIKA'"
    ).fetchall()

    matched, unmatched = 0, []
    for row in ours:
        record = by_name.get(row["name"].lower())
        if record is None:
            unmatched.append(row["name"])
            repo.queue_review(
                conn, reason=f"nagarpalika {row['name']!r} has no LGD urban-body record",
                subject_type="geography", subject_id=int(row["id"]), priority=3,
            )
            continue

        conn.execute("UPDATE geography SET lgd_code=? WHERE id=?",
                     (str(record["localBodyCode"]), row["id"]))
        repo.add_fact(
            conn, subject_type="geography", subject_id=int(row["id"]),
            predicate="lgd_local_body_code", value_text=str(record["localBodyCode"]),
            source_slug=SOURCE_SLUG, observed_at="2026-08-20", confidence=0.95,
        )
        repo.add_fact(
            conn, subject_type="geography", subject_id=int(row["id"]),
            predicate="lgd_local_body_type", value_text=str(record["localBodyTypeName"]),
            source_slug=SOURCE_SLUG, observed_at="2026-08-20", confidence=0.95,
        )
        matched += 1

    return {
        "gujarat_urban_bodies": len(by_name),
        "matched": matched,
        "unmatched": unmatched,
        # Spec §11 expects six; five is what the source supports.
        "note": "LGD OGD resources hold no gram panchayats -- urban bodies only",
    }
