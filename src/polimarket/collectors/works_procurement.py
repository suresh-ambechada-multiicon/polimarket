"""Bounded raw acquisition for district works and public procurement.

This module intentionally stops at raw, source-backed responses.  It does not
normalise works or tenders into facts, and it never visits worker/job-card,
beneficiary, bank, mobile-number, voter, login, or CAPTCHA-gated routes.

Public access is not an open licence.  MPLADS and GeM responses are retained
for internal evidence/research only under the source-register restrictions.
"""

from __future__ import annotations

import json
import math
import re
import sqlite3
import time
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

import httpx
from bs4 import BeautifulSoup

from polimarket.db import repo
from polimarket.fetch import Fetched, Fetcher


@dataclass(frozen=True, slots=True)
class AccessDecision:
    source_slug: str
    status: str
    collected_scope: str
    excluded_scope: str
    reason: str


# Machine-readable decisions keep a future "collect everything" run from
# silently crossing access, privacy, or licensing boundaries.
ACCESS_DECISIONS: tuple[AccessDecision, ...] = (
    AccessDecision(
        "mgnrega", "LIMITED",
        "district/block aggregate work and expenditure reports",
        "worker, job-card, muster-roll, beneficiary and individual-work detail",
        "individual-work pages can expose beneficiary-linked scheme identifiers",
    ),
    AccessDecision(
        "mplads", "COLLECT",
        "public Jamnagar constituency dashboard and work-level reports",
        "citizen mobile/OTP, reviews and authenticated eSAKSHI pages",
        "Devbhumi Dwarka is covered by Jamnagar PC; public reports need no login",
    ),
    AccessDecision(
        "gem", "COLLECT_INTERNAL_ONLY",
        "bounded public bid-search JSON for the district name",
        "login routes, seller/buyer records, contact data and bulk mirroring",
        "public endpoint is robots-compatible, but no open redistribution licence is recorded",
    ),
    AccessDecision(
        "cppp", "BLOCKED",
        "none",
        "district/location tender search",
        "the official location and advanced-search forms require CAPTCHA",
    ),
    AccessDecision(
        "nprocure", "BLOCKED",
        "none",
        "Gujarat tender search",
        "the official host currently fails TLS certificate validation; TLS bypass is forbidden",
    ),
)


MPLADS_BASE = "https://mplads.mospi.gov.in"
MPLADS_DASHBOARD = f"{MPLADS_BASE}/digigov/dashboard.html"
MPLADS_API = f"{MPLADS_BASE}/rest/PreLoginDashboardData"
MPLADS_STATE_ID = 27
MPLADS_CONSTITUENCY_ID = 120  # Jamnagar PC, which includes Devbhumi Dwarka.
MPLADS_HOUSE_ID = 2  # Lok Sabha
MPLADS_REPORTS = (
    "Works Recommended",
    "Works Sanctioned",
    "Works Completed",
    "Expenditure on Completed and On-going Works as on Date",
)

MGNREGA_BASE = "https://mnregaweb2.dord.gov.in/netnrega/"
MGNREGA_DISTRICT_CODE = "1132"
MGNREGA_DISTRICT = "DEVBHUMI DWARKA"
MGNREGA_LANDING = (
    f"{MGNREGA_BASE}Homedist.aspx?flag_debited=&is_statefund=&lflag=eng"
    f"&district_code={MGNREGA_DISTRICT_CODE}&district_name=DEVBHUMI%20DWARKA"
    "&state_name=GUJARAT&state_Code=11"
)
# Every entry is an aggregate page.  In particular, work_cat_detl.aspx and all
# job-card/muster/worker routes are absent even if linked from a report.
MGNREGA_AGGREGATE_REPORTS = (
    "citizen_html/physicalperftemp_n.aspx",
    "citizen_html/stworkreptemp_n.aspx",
    "citizen_html/wrkstatlink1.aspx",
    "takenup_compwrk.aspx",
    "citizen_html/funddisreport.aspx",
    "state_html/wrk_mat_analysistemp.aspx",
    "state_html/outlayvscomest.aspx",
)

GEM_LANDING = "https://bidplus.gem.gov.in/all-bids"
GEM_DATA = "https://bidplus.gem.gov.in/all-bids-data"
GEM_SEARCH_TERMS = ("Devbhumi Dwarka",)
GEM_STATUSES = (
    "ongoing_bids",
    "tech_evaluated",
    "fin_evaluated",
    "bid_awarded",
)
_GEM_CSRF = re.compile(r"['\"]csrf_bd_gem_nk['\"]\s*:\s*['\"]([a-f0-9]{16,})['\"]")


def _financial_year(today: date | None = None) -> str:
    value = today or date.today()
    start = value.year if value.month >= 4 else value.year - 1
    return f"{start}-{start + 1}"


def _without_query_params(url: str, names: Collection[str]) -> str:
    blocked = {name.lower() for name in names}
    parts = urlsplit(url)
    query = [(key, value) for key, value in parse_qsl(parts.query, keep_blank_values=True)
             if key.lower() not in blocked]
    return urlunsplit((parts.scheme, parts.netloc, parts.path,
                       urlencode(query, doseq=True), parts.fragment))


def _safe_error(exc: Exception) -> str:
    message = f"{type(exc).__name__}: {exc}"
    return re.sub(r"(?i)(Digest=)[^&\s]+", r"\1<redacted>", message)


def _post_snapshot(
    conn: sqlite3.Connection,
    fetcher: Fetcher,
    url: str,
    *,
    source_slug: str,
    json_body: Mapping[str, Any] | None = None,
    form_body: Mapping[str, Any] | None = None,
    snapshot_params: Mapping[str, Any] | None = None,
    retries: int = 3,
) -> Fetched:
    """POST through the shared polite/session client, then snapshot raw bytes.

    ``snapshot_params`` must be a credential-free description of the request;
    CSRF values and cookies are deliberately never persisted.
    """
    if (json_body is None) == (form_body is None):
        raise ValueError("provide exactly one of json_body or form_body")
    if fetcher.obey_robots:
        fetcher.robots.check(url)

    response: httpx.Response | None = None
    last_error: Exception | None = None
    for attempt in range(retries):
        fetcher._throttle(url)
        try:
            response = fetcher._client.post(url, json=json_body, data=form_body)
        except httpx.HTTPError as exc:
            last_error = exc
            time.sleep(2 ** attempt)
            continue
        if response.status_code in (429, 502, 503, 504) and attempt < retries - 1:
            time.sleep(2 ** attempt * 5)
            continue
        if response.status_code != 200:
            raise httpx.HTTPStatusError(
                f"{response.status_code} for {url}",
                request=response.request,
                response=response,
            )
        break
    if response is None or response.status_code != 200:
        raise RuntimeError(f"giving up on {url} after {retries} attempts") from last_error

    before = fetcher._snapshot_count(source_slug)
    safe_url = repo.redact_url(str(response.url))
    snapshot_id = repo.record_snapshot(
        conn,
        source_slug=source_slug,
        url=safe_url,
        content=response.content,
        http_status=response.status_code,
        media_type=response.headers.get("content-type"),
        request_params={"method": "POST", **dict(snapshot_params or {})},
        ingest_run_id=fetcher.ingest_run_id,
        etag=response.headers.get("etag"),
        last_modified=response.headers.get("last-modified"),
    )
    return Fetched(
        snapshot_id=snapshot_id,
        content=response.content,
        status=response.status_code,
        from_cache=fetcher._snapshot_count(source_slug) == before,
        url=safe_url,
    )


def _json(result: Fetched) -> Any:
    return json.loads(result.content.decode("utf-8", errors="replace"))


def _mplads_rows(payload: Any) -> list[Mapping[str, Any]]:
    if not isinstance(payload, Mapping):
        return []
    rows: list[Mapping[str, Any]] = []
    for value in payload.values():
        if not isinstance(value, str):
            continue
        try:
            decoded = json.loads(value)
        except json.JSONDecodeError:
            continue
        if isinstance(decoded, list):
            rows.extend(row for row in decoded if isinstance(row, Mapping))
    return rows


def collect_mplads(
    conn: sqlite3.Connection,
    fetcher: Fetcher,
    *,
    max_reports: int = len(MPLADS_REPORTS),
    reports: Sequence[str] = MPLADS_REPORTS,
) -> dict[str, Any]:
    """Snapshot current Jamnagar-PC eSAKSHI aggregates and raw work records."""
    if not 0 <= max_reports <= len(reports):
        raise ValueError("max_reports is outside the available report range")
    unknown = set(reports) - set(MPLADS_REPORTS)
    if unknown:
        raise ValueError(f"unknown MPLADS reports: {sorted(unknown)}")

    dashboard = fetcher.get(MPLADS_DASHBOARD, source_slug="mplads")
    snapshots = [dashboard.snapshot_id]
    bytes_fetched = len(dashboard.content)

    national = _post_snapshot(
        conn, fetcher, f"{MPLADS_API}/getTilesData", source_slug="mplads",
        json_body={"uname": "0,0,0,2"},
        snapshot_params={"dataset": "national_tiles", "body": {"uname": "0,0,0,2"}},
    )
    snapshots.append(national.snapshot_id)
    bytes_fetched += len(national.content)
    national_json = _json(national)
    try:
        tenure_id = int(national_json["Current Tenure"][0]["ID"])
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise ValueError("MPLADS response has no current Lok Sabha tenure") from exc

    metadata_calls = (
        ("getConstituencyData", {"id": MPLADS_STATE_ID},
         {"dataset": "constituencies", "body": {"id": MPLADS_STATE_ID}}),
        ("getMpAndConstCombo",
         {"const_combo": f"{MPLADS_CONSTITUENCY_ID},{MPLADS_HOUSE_ID},{tenure_id}"},
         {"dataset": "members",
          "body": {"const_combo":
                   f"{MPLADS_CONSTITUENCY_ID},{MPLADS_HOUSE_ID},{tenure_id}"}}),
    )
    for endpoint, body, params in metadata_calls:
        result = _post_snapshot(
            conn, fetcher, f"{MPLADS_API}/{endpoint}", source_slug="mplads",
            json_body=body, snapshot_params=params,
        )
        snapshots.append(result.snapshot_id)
        bytes_fetched += len(result.content)

    combo = f"{MPLADS_STATE_ID},{MPLADS_CONSTITUENCY_ID},0,{MPLADS_HOUSE_ID},{tenure_id}"
    scoped = _post_snapshot(
        conn, fetcher, f"{MPLADS_API}/getTilesData", source_slug="mplads",
        json_body={"uname": combo},
        snapshot_params={"dataset": "constituency_tiles", "body": {"uname": combo}},
    )
    snapshots.append(scoped.snapshot_id)
    bytes_fetched += len(scoped.content)

    record_count = 0
    district_record_count = 0
    for key in tuple(reports)[:max_reports]:
        result = _post_snapshot(
            conn, fetcher, f"{MPLADS_API}/getTilesReportData", source_slug="mplads",
            json_body={"combo": combo, "key": key},
            snapshot_params={
                "dataset": "work_report", "body": {"combo": combo, "key": key},
            },
        )
        snapshots.append(result.snapshot_id)
        bytes_fetched += len(result.content)
        rows = _mplads_rows(_json(result))
        record_count += len(rows)
        district_record_count += sum(
            "DEVBHUMI DWARKA" in json.dumps(row, ensure_ascii=False).upper()
            for row in rows
        )

    return {
        "source": "mplads",
        "tenure_id": tenure_id,
        "constituency_id": MPLADS_CONSTITUENCY_ID,
        "reports": min(max_reports, len(reports)),
        "records": record_count,
        "district_named_records": district_record_count,
        "snapshots": [item for item in snapshots if item is not None],
        "bytes": bytes_fetched,
        "redistribution": "not_authorized",
    }


def _mgnrega_report_links(content: bytes, financial_year: str) -> list[tuple[str, str]]:
    allowed = {path.lower(): path for path in MGNREGA_AGGREGATE_REPORTS}
    found: dict[str, str] = {}
    soup = BeautifulSoup(content, "lxml")
    for anchor in soup.find_all("a", href=True):
        absolute = urljoin(MGNREGA_BASE, str(anchor["href"]))
        parts = urlsplit(absolute)
        if parts.scheme != "https" or parts.hostname != "mnregaweb2.dord.gov.in":
            continue
        relative_path = parts.path.removeprefix("/netnrega/")
        expected = allowed.get(relative_path.lower())
        if expected is None:
            continue
        params = dict(parse_qsl(parts.query, keep_blank_values=True))
        year = params.get("fin_year") or params.get("finyear")
        if year != financial_year or params.get("district_code") != MGNREGA_DISTRICT_CODE:
            continue
        found.setdefault(expected, absolute)
    return [(path, found[path]) for path in MGNREGA_AGGREGATE_REPORTS if path in found]


def collect_mgnrega(
    conn: sqlite3.Connection,
    fetcher: Fetcher,
    *,
    financial_year: str | None = None,
    max_reports: int = 5,
) -> dict[str, Any]:
    """Snapshot district/block aggregate reports while excluding person-level routes."""
    if not 0 <= max_reports <= len(MGNREGA_AGGREGATE_REPORTS):
        raise ValueError("max_reports is outside the available report range")
    year = financial_year or _financial_year()
    if not re.fullmatch(r"20\d{2}-20\d{2}", year):
        raise ValueError("financial_year must use YYYY-YYYY")

    landing = fetcher.get(MGNREGA_LANDING, source_slug="mgnrega")
    links = _mgnrega_report_links(landing.content, year)
    snapshots = [landing.snapshot_id]
    bytes_fetched = len(landing.content)
    errors: list[dict[str, str]] = []

    for report_path, signed_url in links[:max_reports]:
        try:
            # The Digest is a short-lived public-link integrity token.  Use it
            # for this request, but store a stable credential-free provenance URL.
            result = fetcher.get(signed_url, source_slug="mgnrega", snapshot=False)
            text = result.content.decode("utf-8", errors="replace")
            if "URL Tampered" in text or len(result.content) < 500:
                raise ValueError("MGNREGA returned an invalid/expired report link")
            canonical_url = _without_query_params(result.url, {"Digest"})
            snapshot_id = repo.record_snapshot(
                conn,
                source_slug="mgnrega",
                url=canonical_url,
                content=result.content,
                http_status=result.status,
                media_type="text/html; charset=utf-8",
                request_params={
                    "report": report_path,
                    "financial_year": year,
                    "district_code": MGNREGA_DISTRICT_CODE,
                },
                ingest_run_id=fetcher.ingest_run_id,
            )
            snapshots.append(snapshot_id)
            bytes_fetched += len(result.content)
        except Exception as exc:
            errors.append({"report": report_path, "error": _safe_error(exc)})

    return {
        "source": "mgnrega",
        "financial_year": year,
        "discovered_reports": len(links),
        "reports": len(snapshots) - 1,
        "snapshots": [item for item in snapshots if item is not None],
        "bytes": bytes_fetched,
        "errors": errors,
        "excluded": "worker/job-card/muster/beneficiary/individual-work detail",
    }


def _gem_payload(term: str, status: str, page: int) -> dict[str, Any]:
    if status == "ongoing_bids":
        bid_status_type = "ongoing_bids"
        by_status = ""
        sort = "Bid-End-Date-Oldest"
    else:
        bid_status_type = "bidrastatus"
        by_status = status
        sort = "Bid-End-Date-Latest"
    payload: dict[str, Any] = {
        "param": {"searchBid": term, "searchType": "fullText"},
        "filter": {
            "bidStatusType": bid_status_type,
            "byStatus": by_status,
            "byType": "all",
            "highBidValue": "",
            "byEndDate": {"from": "", "to": ""},
            "sort": sort,
        },
    }
    if page > 1:
        payload["page"] = page
    return payload


def _gem_response(payload: Any) -> tuple[int, int]:
    if not isinstance(payload, Mapping) or payload.get("code") == 404:
        return 0, 0
    try:
        response = payload["response"]["response"]
        total = int(response["numFound"])
        docs = response.get("docs") or []
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("unexpected GeM bid-search response") from exc
    if not isinstance(docs, list):
        raise ValueError("unexpected GeM docs payload")
    return total, len(docs)


def collect_gem(
    conn: sqlite3.Connection,
    fetcher: Fetcher,
    *,
    search_terms: Sequence[str] = GEM_SEARCH_TERMS,
    statuses: Sequence[str] = GEM_STATUSES,
    max_pages: int = 3,
) -> dict[str, Any]:
    """Snapshot bounded public GeM bid-search result pages for the district."""
    if not 1 <= max_pages <= 20:
        raise ValueError("max_pages must be between 1 and 20")
    if not search_terms or any(len(term.strip()) < 3 for term in search_terms):
        raise ValueError("search terms must contain at least three characters")
    unknown = set(statuses) - set(GEM_STATUSES)
    if unknown:
        raise ValueError(f"unknown GeM statuses: {sorted(unknown)}")

    # Discovery traffic only: the page provides an ephemeral CSRF value and
    # session cookie.  Neither is evidence and neither is snapshotted.
    landing = fetcher.get(GEM_LANDING, source_slug="gem", snapshot=False)
    match = _GEM_CSRF.search(landing.content.decode("utf-8", errors="replace"))
    if match is None:
        raise ValueError("GeM landing page did not expose its public search token")
    csrf = match.group(1)

    snapshots: list[int] = []
    bytes_fetched = 0
    records = 0
    queries = 0
    totals: dict[str, int] = {}
    for term in search_terms:
        for status in statuses:
            pages = 1
            total = 0
            page = 1
            while page <= min(pages, max_pages):
                payload = _gem_payload(term, status, page)
                result = _post_snapshot(
                    conn,
                    fetcher,
                    GEM_DATA,
                    source_slug="gem",
                    form_body={
                        "payload": json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
                        "csrf_bd_gem_nk": csrf,
                    },
                    # Deliberately excludes csrf_bd_gem_nk.
                    snapshot_params={
                        "dataset": "district_bid_search",
                        "payload": payload,
                    },
                )
                if result.snapshot_id is not None:
                    snapshots.append(result.snapshot_id)
                bytes_fetched += len(result.content)
                total, count = _gem_response(_json(result))
                records += count
                pages = max(1, math.ceil(total / 10))
                page += 1
            totals[f"{term}|{status}"] = total
            queries += 1

    return {
        "source": "gem",
        "queries": queries,
        "pages": len(snapshots),
        "records": records,
        "totals": totals,
        "snapshots": snapshots,
        "bytes": bytes_fetched,
        "redistribution": "not_authorized",
    }


def blocked_sources() -> list[dict[str, str]]:
    """Return explicit non-collection decisions for orchestration/run stats."""
    return [
        {
            "source": decision.source_slug,
            "status": decision.status,
            "excluded_scope": decision.excluded_scope,
            "reason": decision.reason,
        }
        for decision in ACCESS_DECISIONS
        if decision.status == "BLOCKED"
    ]
