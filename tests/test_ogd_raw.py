"""Bounded raw OGD discovery, snapshots, and resume behaviour."""

from __future__ import annotations

import json
from urllib.parse import urlencode

from polimarket.collectors import ogd_raw
from polimarket.db import repo, transaction
from polimarket.fetch import Fetched


def _resource(
    resource_id: str,
    title: str,
    *,
    active: object = "1",
    external_ws: object = 0,
    fields: list[dict[str, str]] | None = None,
) -> tuple[str, str, str, str]:
    raw = {
        "index_name": resource_id,
        "title": title,
        "desc": f"{title} description",
        "active": active,
        "external_ws": external_ws,
        "target_bucket": {"index": "test", "type": "test", "field": resource_id},
        "field": fields or [{"id": "value", "name": "Value"}],
    }
    return resource_id, title, raw["desc"], json.dumps(raw)


def _load_catalogue(conn, *rows):
    with transaction(conn):
        conn.executemany(
            "INSERT INTO ogd_resource(index_name,title,description,raw) VALUES (?,?,?,?)",
            rows,
        )
        conn.execute("INSERT INTO ogd_resource_fts(ogd_resource_fts) VALUES('rebuild')")


class SnapshotFetcher:
    def __init__(self, conn, records):
        self.conn = conn
        self.records = records
        self.calls = []

    def get(self, url, *, source_slug, params, **kwargs):
        self.calls.append({"url": url, "params": dict(params)})
        offset = int(params["offset"])
        limit = int(params["limit"])
        page = self.records[offset:offset + limit]
        content = json.dumps({"total": len(self.records), "records": page}).encode()
        full_url = f"{url}?{urlencode(params)}"
        snapshot_id = repo.record_snapshot(
            self.conn, source_slug=source_slug, url=full_url, content=content,
            http_status=200, media_type="application/json", request_params=params,
        )
        return Fetched(snapshot_id, content, 200, False, repo.redact_url(full_url))


def test_identifies_named_and_filterable_resources_but_skips_non_api(conn):
    _load_catalogue(
        conn,
        _resource("00000000-0000-4000-8000-000000000001",
                  "Devbhumi Dwarka health facilities"),
        _resource("00000000-0000-4000-8000-000000000002",
                  "All India district indicators", fields=[
                      {"id": "state_name", "name": "State"},
                      {"id": "district_name", "name": "District"},
                  ]),
        _resource("00000000-0000-4000-8000-000000000003",
                  "Devbhumi Dwarka retired", active="0"),
        _resource("00000000-0000-4000-8000-000000000004",
                  "Devbhumi Dwarka external service", external_ws="1"),
        _resource("not-an-api-id", "Devbhumi Dwarka download"),
    )

    plans = ogd_raw.identify_resources(conn, limit=10)
    assert [p.resource_id for p in plans] == [
        "00000000-0000-4000-8000-000000000001",
        "00000000-0000-4000-8000-000000000002",
    ]
    assert plans[0].filters == ({},)
    assert plans[1].filters[0] == {
        "district_name": "Devbhumi Dwarka", "state_name": "Gujarat"
    }
    assert len(plans[1].filters) == len(ogd_raw.DISTRICT_ALIASES)

    named = ogd_raw.identify_named_resources(conn, limit=10)
    assert [p.resource_id for p in named] == [
        "00000000-0000-4000-8000-000000000001",
    ]


def test_collection_honours_record_and_page_bounds_and_resumes(conn):
    _load_catalogue(conn, _resource(
        "00000000-0000-4000-8000-000000000001",
        "Devbhumi Dwarka raw observations",
    ))
    fetcher = SnapshotFetcher(conn, [{"n": n} for n in range(5)])

    first = ogd_raw.collect_raw(
        conn, fetcher, max_resources=1, max_records=3, page_size=2
    )
    assert first["records"] == 3
    assert first["pages"] == 2
    assert [c["params"]["limit"] for c in fetcher.calls] == [2, 1]
    assert first["next_cursor"].endswith(":0:3")

    second_fetcher = SnapshotFetcher(conn, [{"n": n} for n in range(5)])
    second = ogd_raw.collect_raw(
        conn, second_fetcher, max_resources=1, max_records=10, page_size=2,
        cursor=first["next_cursor"],
    )
    assert second_fetcher.calls[0]["params"]["offset"] == 3
    assert second["records"] == 2
    assert second["resources_completed"] == 1
    assert second["next_cursor"] is None


def test_snapshot_metadata_never_contains_api_key(conn):
    _load_catalogue(conn, _resource(
        "00000000-0000-4000-8000-000000000001",
        "Devbhumi Dwarka secret-safe data",
    ))
    fetcher = SnapshotFetcher(conn, [{"value": 1}])
    ogd_raw.collect_raw(conn, fetcher, max_resources=1, max_records=1, page_size=1)

    row = conn.execute(
        "SELECT url, request_params FROM source_snapshot ORDER BY id DESC LIMIT 1"
    ).fetchone()
    stored = f"{row['url']} {row['request_params']}"
    assert "test-key" not in stored
    assert "%3Credacted%3E" in row["url"]
    assert json.loads(row["request_params"])["api-key"] == "<redacted>"


def test_cursor_validation_and_zero_bounds_do_not_fetch(conn):
    _load_catalogue(conn, _resource(
        "00000000-0000-4000-8000-000000000001", "Devbhumi Dwarka data"
    ))
    fetcher = SnapshotFetcher(conn, [{"value": 1}])
    stats = ogd_raw.collect_raw(conn, fetcher, max_resources=0, max_records=10)
    assert not fetcher.calls
    assert stats["next_cursor"] == "after:0"


def test_curated_manifest_has_exact_resources_and_filters():
    plans = ogd_raw.CURATED_RESOURCES
    assert [p.resource_id for p in plans] == [
        "37231365-78ba-44d5-ac22-3deec40b9197",
        "6be51a29-876a-403a-a6da-42fde795e751",
        "c967fe8f-69c4-42df-8afc-8a2c98057437",
        "1a6c26ed-d67c-40ea-aa20-d38d35f341a5",
        "005e68a0-9354-423f-82f9-ae900bfdd52d",
        "a4308330-6b4d-4e61-b108-46b1f47146e0",
    ]
    assert plans[0].filters == ({
        "state_name_english": "Gujarat",
        "district_name_english": "Devbhumi Dwarka",
    },)
    assert plans[2].filters == ({
        "stateNameEnglish": "Gujarat",
        "districtNameEnglish": "Devbhumi Dwarka",
    },)
    assert tuple(q["localBodyCode"] for q in plans[3].filters) == ogd_raw.ULB_CODES
    assert all(q["stateNameEnglish"] == "Gujarat" for q in plans[3].filters)
    assert plans[4].filters == plans[5].filters == ({},)


def test_curated_collection_is_bounded_resumable_and_needs_no_catalogue(conn):
    fetcher = SnapshotFetcher(conn, [{"n": n} for n in range(5)])
    first = ogd_raw.collect_curated_raw(
        conn, fetcher, max_resources=1, max_records=3, page_size=2,
    )
    assert first["resources"] == 1
    assert first["records"] == 3
    assert [call["params"]["limit"] for call in fetcher.calls] == [2, 1]
    assert fetcher.calls[0]["params"]["filters[state_name_english]"] == "Gujarat"
    assert fetcher.calls[0]["params"]["filters[district_name_english]"] == \
        "Devbhumi Dwarka"
    assert first["next_cursor"] == "resource:1:0:3"

    resumed = SnapshotFetcher(conn, [{"n": n} for n in range(5)])
    second = ogd_raw.collect_curated_raw(
        conn, resumed, max_resources=1, max_records=10, page_size=2,
        cursor=first["next_cursor"],
    )
    assert resumed.calls[0]["params"]["offset"] == 3
    assert second["records"] == 2
    assert second["resources_completed"] == 1
    assert second["next_cursor"] == "after:1"
