"""Raw works/procurement collection without access-control or PII expansion."""

from __future__ import annotations

import json
from urllib.parse import parse_qs

import httpx

from polimarket.collectors import works_procurement as raw
from polimarket.fetch import Fetcher


def _fetcher(conn, handler):
    fetcher = Fetcher(conn, delay=0, obey_robots=False)
    fetcher._client.close()
    fetcher._client = httpx.Client(
        transport=httpx.MockTransport(handler), follow_redirects=True,
    )
    return fetcher


def _response(request, content, content_type="application/json"):
    if not isinstance(content, bytes):
        content = json.dumps(content).encode()
    return httpx.Response(
        200, request=request, content=content,
        headers={"content-type": content_type},
    )


def test_access_decisions_record_blocks_and_person_level_exclusions():
    decisions = {item.source_slug: item for item in raw.ACCESS_DECISIONS}
    assert decisions["cppp"].status == "BLOCKED"
    assert "CAPTCHA" in decisions["cppp"].reason
    assert decisions["nprocure"].status == "BLOCKED"
    assert "TLS" in decisions["nprocure"].reason
    assert decisions["gem"].status == "COLLECT_INTERNAL_ONLY"
    excluded = decisions["mgnrega"].excluded_scope.lower()
    assert {"worker", "job-card", "beneficiary", "individual-work"} <= {
        term for term in ("worker", "job-card", "beneficiary", "individual-work")
        if term in excluded
    }
    assert {item["source"] for item in raw.blocked_sources()} == {"cppp", "nprocure"}


def test_mplads_collects_current_jamnagar_work_reports(conn):
    calls = []

    def handler(request):
        calls.append((request.method, request.url.path))
        if request.method == "GET":
            return _response(request, b"<html>public dashboard</html>", "text/html")
        body = json.loads(request.content)
        endpoint = request.url.path.rsplit("/", 1)[-1]
        if endpoint == "getTilesData" and body["uname"] == "0,0,0,2":
            return _response(request, {"Current Tenure": [{"ID": 7}]})
        if endpoint == "getConstituencyData":
            return _response(request, [{"ID": 120, "CAPTION": "JAMNAGAR"}])
        if endpoint == "getMpAndConstCombo":
            return _response(request, [{"ID": 99, "CAPTION": "District MP"}])
        if endpoint == "getTilesData":
            return _response(request, {"Works Recommended": ["2", "Rs2"]})
        if endpoint == "getTilesReportData":
            rows = [
                {"WORK_RECOMMENDATION_DTL_ID": 1,
                 "IDA_NAME": "DEVBHUMI DWARKA(DISTRICT COLLECTOR)"},
                {"WORK_RECOMMENDATION_DTL_ID": 2,
                 "IDA_NAME": "JAMNAGAR(DISTRICT COLLECTOR)"},
            ]
            return _response(request, {"Total Works Recommended": json.dumps(rows)})
        raise AssertionError(request.url)

    with _fetcher(conn, handler) as fetcher:
        stats = raw.collect_mplads(conn, fetcher, max_reports=1)

    assert stats["tenure_id"] == 7
    assert stats["records"] == 2
    assert stats["district_named_records"] == 1
    assert stats["reports"] == 1
    assert len(stats["snapshots"]) == 6
    assert not any("CitizenWorkRcmd" in path for _, path in calls)
    params = [row[0] for row in conn.execute(
        "SELECT request_params FROM source_snapshot WHERE request_params IS NOT NULL"
    )]
    assert all("OTP" not in value and "mobile" not in value.lower() for value in params)


def test_mgnrega_follows_only_signed_aggregate_reports(conn):
    landing = """
      <a href='citizen_html/physicalperftemp_n.aspx?district_code=1132&amp;fin_year=2026-2027&amp;Digest=temporary-token'>physical</a>
      <a href='citizen_html/stworkreptemp_n.aspx?district_code=1132&amp;fin_year=2026-2027&amp;Digest=temporary-token-2'>categories</a>
      <a href='work_cat_detl.aspx?district_code=1132&amp;fin_year=2026-2027&amp;Digest=beneficiary-risk'>individual works</a>
      <a href='citizen_html/jobcard.aspx?district_code=1132'>workers</a>
      <a href='https://evil.example/report'>off host</a>
    """
    calls = []

    def handler(request):
        calls.append(str(request.url))
        if request.url.path.endswith("Homedist.aspx"):
            return _response(request, landing.encode(), "text/html")
        return _response(
            request,
            ("<html><h1>DEVBHUMI DWARKA aggregate report</h1>" + "x" * 600 + "</html>").encode(),
            "text/html",
        )

    with _fetcher(conn, handler) as fetcher:
        stats = raw.collect_mgnrega(
            conn, fetcher, financial_year="2026-2027", max_reports=7,
        )

    assert stats["discovered_reports"] == stats["reports"] == 2
    assert len(calls) == 3
    assert all("work_cat_detl" not in url and "jobcard" not in url for url in calls)
    rows = conn.execute(
        """SELECT s.url, s.request_params FROM source_snapshot s
           JOIN source src ON src.id=s.source_id WHERE src.slug='mgnrega'"""
    ).fetchall()
    # The snapshot store content-deduplicates identical mock report bodies.
    assert len(rows) == 2
    assert all("Digest=" not in row["url"] for row in rows)
    assert all(
        "temporary-token" not in (row["request_params"] or "")
        for row in rows
    )


def test_gem_collection_is_paginated_bounded_and_does_not_store_csrf(conn):
    csrf = "a" * 32
    posted_pages = []

    def handler(request):
        if request.method == "GET":
            html = f"<script>'csrf_bd_gem_nk': '{csrf}'</script>"
            return _response(request, html.encode(), "text/html")
        form = parse_qs(request.content.decode())
        assert form["csrf_bd_gem_nk"] == [csrf]
        payload = json.loads(form["payload"][0])
        page = payload.get("page", 1)
        posted_pages.append(page)
        docs = [{"b_bid_number": [f"GEM/TEST/{page}/{index}"]} for index in range(10)]
        return _response(request, {
            "code": 200,
            "response": {"response": {"numFound": 25, "start": (page - 1) * 10,
                                       "docs": docs}},
        })

    with _fetcher(conn, handler) as fetcher:
        stats = raw.collect_gem(
            conn, fetcher, search_terms=("Devbhumi Dwarka",),
            statuses=("ongoing_bids",), max_pages=2,
        )

    assert posted_pages == [1, 2]
    assert stats["pages"] == 2
    assert stats["records"] == 20
    assert stats["totals"]["Devbhumi Dwarka|ongoing_bids"] == 25
    rows = conn.execute(
        """SELECT request_params FROM source_snapshot s
           JOIN source src ON src.id=s.source_id WHERE src.slug='gem'"""
    ).fetchall()
    assert len(rows) == 2  # discovery landing page is intentionally not snapshotted
    assert all("csrf" not in row["request_params"].lower() for row in rows)
    assert all(csrf not in row["request_params"] for row in rows)


def test_bounds_fail_closed(conn):
    fetcher = _fetcher(conn, lambda request: _response(request, {}))
    try:
        for call in (
            lambda: raw.collect_mplads(conn, fetcher, max_reports=99),
            lambda: raw.collect_mgnrega(conn, fetcher, max_reports=99),
            lambda: raw.collect_gem(conn, fetcher, max_pages=0),
        ):
            try:
                call()
            except ValueError:
                pass
            else:
                raise AssertionError("invalid bound was accepted")
    finally:
        fetcher.__exit__()
