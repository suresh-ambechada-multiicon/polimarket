"""Catalogue sync and the snapshot=False discovery path."""

from __future__ import annotations

import json

from polimarket.collectors import ogd
from polimarket.db import transaction


class FakeFetcher:
    """Serves canned /lists pages so the sync logic is testable offline."""

    def __init__(self, pages):
        self.pages = pages
        self.calls = []

    def get(self, url, *, source_slug, params=None, snapshot=True, **kw):
        self.calls.append({"url": url, "offset": params["offset"], "snapshot": snapshot})
        index = params["offset"] // params["limit"]
        body = json.dumps(self.pages[index] if index < len(self.pages) else {"records": []})

        class Result:
            def text(self_inner, encoding="utf-8"):
                return body

        return Result()


def _page(total, records):
    return {"total": total, "records": records}


def _record(name, title, active="1"):
    return {"index_name": name, "title": title, "desc": f"{title} description",
            "active": active, "is_public": "1", "org": ["Ministry", "Dept"],
            "sector": ["Elections"], "source": "data.gov.in",
            "created": 1, "updated": 2, "field": [{"name": "state"}, {"name": "year"}]}


def test_sync_pages_until_total_and_indexes_for_search(conn):
    fetcher = FakeFetcher([
        _page(3, [_record("aaa", "Gujarat assembly election results"),
                  _record("bbb", "Village panchayat directory")]),
        _page(3, [_record("ccc", "Gujarat tender awards")]),
    ])
    with transaction(conn):
        stats = ogd.sync_catalogue(conn, fetcher, page_size=2)

    assert stats == {"pages": 2, "stored": 3, "skipped": 0,
                     "catalogue_total": 3, "offset": 3}
    assert [c["snapshot"] for c in fetcher.calls] == [False, False], \
        "catalogue index pages must not be blobbed"

    hits = ogd.search_catalogue(conn, "gujarat")
    assert {r["index_name"] for r in hits} == {"aaa", "ccc"}
    stored = json.loads(conn.execute(
        "SELECT raw FROM ogd_resource WHERE index_name='aaa'").fetchone()[0])
    assert stored["field"] == [{"name": "state"}, {"name": "year"}]


def test_inactive_resources_are_stored_and_filtered_at_query_time(conn):
    """Ingestion keeps everything; active/inactive is a query concern."""
    fetcher = FakeFetcher([_page(2, [_record("live", "Live dataset"),
                                     _record("dead", "Retired dataset", active="0")])])
    with transaction(conn):
        stats = ogd.sync_catalogue(conn, fetcher, page_size=2)
    assert stats["stored"] == 2
    active = [r["index_name"] for r in conn.execute(
        "SELECT index_name FROM v_ogd_resource WHERE active='1'")]
    assert active == ["live"]


def test_list_valued_fields_survive_verbatim(conn):
    """Live records type org/org_type/sector as either a string or a list.
    Storing raw JSON is what makes that a non-event."""
    awkward = {"index_name": "odd", "title": "Mixed types",
               "org": ["Ministry of X", "Dept of Y"], "org_type": ["Central"],
               "sector": "Elections", "active": "1",
               "field": [{"name": "state"}], "desc": "d"}
    with transaction(conn):
        ogd.sync_catalogue(conn, FakeFetcher([_page(1, [awkward])]), page_size=1)

    raw = json.loads(conn.execute(
        "SELECT raw FROM ogd_resource WHERE index_name='odd'").fetchone()[0])
    assert raw["org"] == ["Ministry of X", "Dept of Y"]
    assert raw["org_type"] == ["Central"]
    assert raw["sector"] == "Elections"

    view = conn.execute("SELECT * FROM v_ogd_resource WHERE index_name='odd'").fetchone()
    assert view["active"] == "1"
    assert json.loads(view["org_raw"]) == ["Ministry of X", "Dept of Y"]


def test_records_without_an_index_name_are_skipped_not_fatal(conn):
    with transaction(conn):
        stats = ogd.sync_catalogue(
            conn, FakeFetcher([_page(2, [{"title": "no id"}, _record("ok", "Fine")])]),
            page_size=2)
    assert stats["stored"] == 1 and stats["skipped"] == 1


def test_resync_updates_in_place(conn):
    with transaction(conn):
        ogd.sync_catalogue(conn, FakeFetcher([_page(1, [_record("aaa", "Old title")])]),
                           page_size=1)
    with transaction(conn):
        ogd.sync_catalogue(conn, FakeFetcher([_page(1, [_record("aaa", "New title")])]),
                           page_size=1)
    rows = conn.execute("SELECT title FROM ogd_resource").fetchall()
    assert [r["title"] for r in rows] == ["New title"]
    assert [r["index_name"] for r in ogd.search_catalogue(conn, "New")] == ["aaa"]
