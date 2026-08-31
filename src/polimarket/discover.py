"""Document discovery -- a bounded, robots-aware link harvester.

Purpose: find as many real documents as possible on the permitted hosts and
record where they are. Retrieval and extraction come later; a row in
`discovered_document` only claims "this exists and is reachable".

Why a crawler rather than more hand-written collectors: these portals publish
thousands of PDFs behind ad-hoc static pages with no index and no API. Every
document found by hand this session (the GP lists, the TPDP seat table, the 2026
officer directory, the SEC result PDFs) was two or three clicks from a homepage.
Sweeping systematically finds the rest.

Boundaries, all deliberate:
  * host allowlist -- never wanders off the permitted sites
  * per-host page budget -- a portal cannot consume the whole run
  * robots.txt honoured via the shared RobotsCache, including Crawl-delay
  * documents are RECORDED, not downloaded -- discovery stays cheap
  * hosts that robots-disallow (cdn.s3waas.gov.in) are skipped, not worked around
"""

from __future__ import annotations

import hashlib
import mimetypes
import re
import sqlite3
import time
from collections import deque
from dataclasses import dataclass, field
from urllib.parse import urldefrag, urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

from polimarket.config import settings
from polimarket.robots import RobotsCache

DOC_EXTENSIONS = {
    ".pdf": "pdf", ".xls": "xls", ".xlsx": "xls", ".csv": "csv",
    ".doc": "doc", ".docx": "doc", ".zip": "zip", ".rtf": "doc",
    ".ppt": "ppt", ".pptx": "ppt", ".txt": "txt", ".xml": "xml", ".json": "json",
}
PAGE_EXTENSIONS = {"", ".htm", ".html", ".aspx", ".php", ".do", ".jsp"}

# Anything naming the district, its talukas, or its towns is district-relevant.
DISTRICT_TERMS = re.compile(
    r"devbhumi|devbhoomi|dwarka|khambhal|bhanvad|bhanwad|kalyanpur|okha|"
    r"okhamandal|salaya|jamkhambhaliya|mithapur|bhatiya|jamnagar",
    re.IGNORECASE,
)
STATE_TERMS = re.compile(r"gujarat|guj\b", re.IGNORECASE)


@dataclass
class HostPlan:
    host: str
    seeds: tuple[str, ...]
    source_slug: str | None = None
    max_pages: int = 60
    max_depth: int = 2
    delay: float = 1.0
    # Some portals hang a whole site under one path; staying inside it keeps the
    # crawl on topic instead of wandering into unrelated departments.
    path_prefix: str | None = None


# Hosts confirmed reachable and robots-permitted earlier in this project.
PLANS: tuple[HostPlan, ...] = (
    HostPlan("sec.gujarat.gov.in",
             ("https://sec.gujarat.gov.in/",
              "https://sec.gujarat.gov.in/election-results.htm",
              "https://sec.gujarat.gov.in/statistics.htm",
              "https://sec.gujarat.gov.in/imp-elected-mem-list.htm",
              "https://sec.gujarat.gov.in/district-panchayat-2015.htm",
              "https://sec.gujarat.gov.in/district-panchayat-2020.htm",
              "https://sec.gujarat.gov.in/taluka-panchayat-2015.htm",
              "https://sec.gujarat.gov.in/taluka-panchayat-2020.htm",
              "https://sec.gujarat.gov.in/nagarpalika-2015.htm",
              "https://sec.gujarat.gov.in/nagarpalika-2020.htm"),
             source_slug="gujarat_sec", max_pages=500, max_depth=3),
    HostPlan("devbhumidwarka.nic.in",
             ("https://devbhumidwarka.nic.in/",
              "https://devbhumidwarka.nic.in/document-category/",
              "https://devbhumidwarka.nic.in/village-panchayats/",
              "https://devbhumidwarka.nic.in/constituencies/"),
             source_slug="district_site", max_pages=250, max_depth=3),
    HostPlan("devbhumidwarkadp.gujarat.gov.in",
             ("https://devbhumidwarkadp.gujarat.gov.in/",
              "https://devbhumidwarkadp.gujarat.gov.in/en/Details-of-officers",
              "https://devbhumidwarkadp.gujarat.gov.in/en/various-committees"),
             source_slug="district_panchayat", max_pages=250, max_depth=3),
    HostPlan("panchayat.gujarat.gov.in",
             ("https://panchayat.gujarat.gov.in/",
              "https://panchayat.gujarat.gov.in/en/district-panchayat-taluka-panchayat-seats",
              "https://panchayat.gujarat.gov.in/devbhoomidwarka"),
             source_slug="gujarat_panchayat", max_pages=300, max_depth=3),
    HostPlan("ceo.gujarat.gov.in",
             ("https://ceo.gujarat.gov.in/",),
             source_slug="ceo_gujarat", max_pages=150, max_depth=3),
    HostPlan("gil.gujarat.gov.in",
             ("https://gil.gujarat.gov.in/GovernmentResolutions.aspx",),
             source_slug="gujarat_gr", max_pages=120, max_depth=2),
    HostPlan("cag.gov.in",
             ("https://cag.gov.in/", "https://cag.gov.in/ag1/gujarat/en",
              "https://cag.gov.in/ag2/gujarat/en"),
             source_slug="cag", max_pages=150, max_depth=3),
    # Added after robots checks: none of these serves a blanket Disallow.
    HostPlan("revenuedepartment.gujarat.gov.in",
             ("https://revenuedepartment.gujarat.gov.in/",),
             max_pages=150, max_depth=3),
    HostPlan("financedepartment.gujarat.gov.in",
             ("https://financedepartment.gujarat.gov.in/",),
             max_pages=150, max_depth=3),
    HostPlan("gujaratinformation.gujarat.gov.in",
             ("https://gujaratinformation.gujarat.gov.in/",),
             max_pages=120, max_depth=2),
    HostPlan("gujaratindia.gov.in",
             ("https://gujaratindia.gov.in/",),
             max_pages=120, max_depth=2),
    HostPlan("egramswaraj.gov.in",
             ("https://egramswaraj.gov.in/",),
             source_slug="egramswaraj", max_pages=100, max_depth=2),
    HostPlan("mplads.mospi.gov.in",
             ("https://mplads.mospi.gov.in/",),
             source_slug="mplads", max_pages=100, max_depth=2),
)


@dataclass
class CrawlStats:
    pages: int = 0
    documents: int = 0
    new_documents: int = 0
    errors: int = 0
    skipped_robots: int = 0
    notes: list[str] = field(default_factory=list)


def classify(url: str, link_text: str | None) -> str:
    blob = f"{url} {link_text or ''}"
    if DISTRICT_TERMS.search(blob):
        return "district"
    if STATE_TERMS.search(blob):
        return "state"
    return "unknown"


def media_hint(url: str) -> str | None:
    path = urlparse(url).path.lower()
    for ext, hint in DOC_EXTENSIONS.items():
        if path.endswith(ext):
            return hint
    return None


def _is_page(url: str) -> bool:
    path = urlparse(url).path.lower()
    ext = ""
    if "." in path.rsplit("/", 1)[-1]:
        ext = "." + path.rsplit(".", 1)[-1]
    return ext in PAGE_EXTENSIONS


def crawl_host(
    conn: sqlite3.Connection, plan: HostPlan, *, robots: RobotsCache,
    client: httpx.Client, verbose: bool = False,
) -> CrawlStats:
    stats = CrawlStats()
    queue: deque[tuple[str, int]] = deque((seed, 0) for seed in plan.seeds)
    seen: set[str] = set()

    # Resume: pages already walked are not re-fetched.
    for row in conn.execute("SELECT url FROM crawl_page WHERE host=?", (plan.host,)):
        seen.add(row["url"])

    source_id = None
    if plan.source_slug:
        row = conn.execute("SELECT id FROM source WHERE slug=?", (plan.source_slug,)).fetchone()
        source_id = int(row["id"]) if row else None
        # A corrected host/source mapping must also repair queued documents.
        # Fetched rows are left untouched because their snapshot carries the
        # original source_id and must be migrated as one provenance unit.
        if source_id is not None:
            conn.execute(
                """UPDATE discovered_document SET source_id=?
                   WHERE host=? AND snapshot_id IS NULL AND source_id IS NOT ?""",
                (source_id, plan.host, source_id),
            )

    last_request = 0.0

    while queue and stats.pages < plan.max_pages:
        url, depth = queue.popleft()
        url, _ = urldefrag(url)
        if url in seen or depth > plan.max_depth:
            continue
        seen.add(url)

        if not robots.allowed(url):
            stats.skipped_robots += 1
            continue

        delay = max(plan.delay, robots.crawl_delay(url) or 0.0)
        gap = time.monotonic() - last_request
        if gap < delay:
            time.sleep(delay - gap)
        last_request = time.monotonic()

        try:
            response = client.get(url)
        except httpx.HTTPError as exc:
            stats.errors += 1
            conn.execute(
                """INSERT OR REPLACE INTO crawl_page (url, host, depth, error)
                   VALUES (?,?,?,?)""",
                (url, plan.host, depth, f"{type(exc).__name__}: {exc}"))
            continue

        stats.pages += 1
        if response.status_code != 200 or "html" not in response.headers.get("content-type", ""):
            conn.execute(
                """INSERT OR REPLACE INTO crawl_page
                   (url, host, depth, http_status, links_found, docs_found)
                   VALUES (?,?,?,?,0,0)""",
                (url, plan.host, depth, response.status_code))
            continue

        soup = BeautifulSoup(response.text, "lxml")
        links = 0
        docs = 0
        for anchor in soup.find_all("a", href=True):
            href = anchor["href"].strip()
            if not href or href.startswith(("mailto:", "tel:", "javascript:", "#")):
                continue
            absolute, _ = urldefrag(urljoin(str(response.url), href))
            parsed = urlparse(absolute)
            if parsed.scheme not in ("http", "https"):
                continue
            links += 1
            text = " ".join(anchor.get_text(" ").split())[:300] or None
            hint = media_hint(absolute)

            if hint:
                docs += 1
                stats.documents += 1
                cur = conn.execute(
                    """INSERT INTO discovered_document
                       (url, host, source_id, link_text, found_on, depth, media_hint, relevance)
                       VALUES (?,?,?,?,?,?,?,?)
                       ON CONFLICT(url) DO NOTHING""",
                    (absolute, parsed.netloc, source_id, text, url, depth, hint,
                     classify(absolute, text)))
                if cur.rowcount:
                    stats.new_documents += 1
                continue

            # Only follow HTML on the same host, and inside the path prefix if set.
            if parsed.netloc != plan.host or not _is_page(absolute):
                continue
            if plan.path_prefix and not parsed.path.startswith(plan.path_prefix):
                continue
            if absolute not in seen:
                queue.append((absolute, depth + 1))

        conn.execute(
            """INSERT OR REPLACE INTO crawl_page
               (url, host, depth, http_status, links_found, docs_found)
               VALUES (?,?,?,?,?,?)""",
            (url, plan.host, depth, response.status_code, links, docs))

        if verbose:
            print(f"    [{stats.pages:>3}/{plan.max_pages}] d{depth} docs={docs:<3} {url[:88]}")

    return stats


def run(conn: sqlite3.Connection, hosts: tuple[str, ...] | None = None,
        *, verbose: bool = True) -> dict[str, object]:
    robots = RobotsCache(settings.user_agent)
    out: dict[str, object] = {}
    with httpx.Client(headers={"User-Agent": settings.user_agent},
                      timeout=settings.request_timeout, follow_redirects=True) as client:
        for plan in PLANS:
            if hosts and plan.host not in hosts:
                continue
            if verbose:
                print(f"\n=== {plan.host}  (budget {plan.max_pages} pages, depth {plan.max_depth})")
            try:
                stats = crawl_host(conn, plan, robots=robots, client=client, verbose=verbose)
            except Exception as exc:
                out[plan.host] = {"error": f"{type(exc).__name__}: {exc}"}
                continue
            out[plan.host] = {
                "pages": stats.pages, "documents_seen": stats.documents,
                "new_documents": stats.new_documents, "errors": stats.errors,
                "skipped_robots": stats.skipped_robots,
            }
    return out


# --------------------------------------------------------------- retrieval pass

def fetch_documents(
    conn: sqlite3.Connection,
    *,
    relevance: str | None = "district",
    limit: int = 50,
    delay: float = 2.0,
    max_bytes: int = 40 * 1024 * 1024,
    ingest_run_id: int | None = None,
) -> dict[str, object]:
    """Download discovered documents into the snapshot store.

    Robots-disallowed hosts are marked SKIPPED with the reason rather than
    fetched -- cdn.s3waas.gov.in serves a blanket `Disallow: /` and hosts the
    district's own PDFs, so those stay on the manual list. Recording the refusal
    keeps the decision auditable instead of it looking like a failure.
    """
    from polimarket.db import repo
    from polimarket.fetch import Fetcher

    robots = RobotsCache(settings.user_agent)
    sql = """SELECT id, url, host, source_id, link_text FROM discovered_document
             WHERE fetch_status='PENDING'"""
    params: list[object] = []
    if relevance:
        sql += " AND relevance=?"
        params.append(relevance)
    sql += " ORDER BY id LIMIT ?"
    params.append(limit)

    rows = conn.execute(sql, params).fetchall()
    stats: dict[str, object] = {
        "considered": len(rows), "fetched": 0, "skipped_robots": 0,
        "skipped_oversize": 0, "failed": 0, "bytes": 0,
        "stored_bytes": 0, "deduplicated": 0, "blocked_hosts": [],
    }
    if not rows:
        return stats

    with Fetcher(conn, ingest_run_id=ingest_run_id, delay=delay) as fetcher:
        for row in rows:
            if not robots.allowed(row["url"]):
                conn.execute(
                    """UPDATE discovered_document
                       SET fetch_status='SKIPPED',
                           fetch_error='robots.txt disallows this host'
                       WHERE id=?""", (row["id"],))
                stats["skipped_robots"] = int(stats["skipped_robots"]) + 1
                blocked = list(stats["blocked_hosts"])
                if row["host"] not in blocked:
                    stats["blocked_hosts"] = blocked + [row["host"]]
                continue

            slug = None
            if row["source_id"]:
                got = conn.execute("SELECT slug FROM source WHERE id=?",
                                   (row["source_id"],)).fetchone()
                slug = got["slug"] if got else None
            slug = slug or "manual"

            try:
                # Fetch without persistence so max_bytes is a real storage
                # budget. No content is parsed before an accepted response is
                # written to the content-addressed snapshot store below.
                result = fetcher.get(row["url"], source_slug=slug, snapshot=False)
                size = len(result.content)
                if size > max_bytes:
                    conn.execute(
                        """UPDATE discovered_document SET fetch_status='SKIPPED',
                               fetch_error=?, byte_size=? WHERE id=?""",
                        (f"exceeds max_bytes ({size})", size, row["id"]))
                    stats["skipped_oversize"] = int(stats["skipped_oversize"]) + 1
                    continue

                digest = hashlib.sha256(result.content).hexdigest()
                existed = conn.execute(
                    "SELECT 1 FROM source_snapshot WHERE content_sha256=?",
                    (digest,),
                ).fetchone() is not None
                snapshot_id = repo.record_snapshot(
                    conn, source_slug=slug, url=result.url, content=result.content,
                    http_status=result.status,
                    media_type=mimetypes.guess_type(result.url)[0],
                    ingest_run_id=fetcher.ingest_run_id,
                )
            except Exception as exc:
                conn.execute(
                    """UPDATE discovered_document SET fetch_status='FAILED', fetch_error=?
                       WHERE id=?""", (f"{type(exc).__name__}: {exc}", row["id"]))
                stats["failed"] = int(stats["failed"]) + 1
                continue

            conn.execute(
                """UPDATE discovered_document
                   SET fetch_status='FETCHED', snapshot_id=?, byte_size=?, fetch_error=NULL
                   WHERE id=?""",
                (snapshot_id, size, row["id"]))
            stats["fetched"] = int(stats["fetched"]) + 1
            stats["bytes"] = int(stats["bytes"]) + size
            if existed:
                stats["deduplicated"] = int(stats["deduplicated"]) + 1
            else:
                stats["stored_bytes"] = int(stats["stored_bytes"]) + size

    return stats


def classify_extraction(conn: sqlite3.Connection, limit: int = 200) -> dict[str, int]:
    """Record, per fetched PDF, whether its text is actually readable.

    This is the difference between "we have the document" and "we can use it".
    The SEC's local-body PDFs have a text layer that decodes to nothing usable
    because they use a legacy non-Unicode Gujarati font, so they are marked
    LEGACY_FONT rather than left looking extractable.
    """
    import io

    from pypdf import PdfReader

    from polimarket.db import repo

    counts: dict[str, int] = {}
    rows = conn.execute(
        """SELECT id, snapshot_id, media_hint FROM discovered_document
           WHERE fetch_status='FETCHED' AND extraction_status='NOT_ATTEMPTED'
             AND snapshot_id IS NOT NULL LIMIT ?""", (limit,)).fetchall()

    for row in rows:
        status = "UNREADABLE"
        if row["media_hint"] != "pdf":
            status = "NOT_ATTEMPTED"
        else:
            try:
                content = repo.snapshot_bytes(conn, int(row["snapshot_id"]))
                reader = PdfReader(io.BytesIO(content))
                text = "\n".join((p.extract_text() or "") for p in reader.pages)
                gujarati = sum(1 for ch in text if "઀" <= ch <= "૿")
                latin = sum(1 for ch in text if ch.isascii() and ch.isalpha())
                if not text.strip():
                    status = "NO_TEXT_LAYER"
                elif gujarati >= 50:
                    status = "OK"
                elif latin >= 200 and gujarati == 0:
                    # Plenty of characters but no Gujarati: either genuinely
                    # English, or a legacy font decoding to Latin noise.
                    words = re.findall(r"[A-Za-z]{3,}", text)
                    known = sum(1 for w in words if w.lower() in _COMMON_WORDS)
                    status = "OK" if known >= 3 else "LEGACY_FONT"
                else:
                    status = "PARTIAL"
            except Exception:
                status = "UNREADABLE"

        conn.execute("UPDATE discovered_document SET extraction_status=? WHERE id=?",
                     (status, row["id"]))
        counts[status] = counts.get(status, 0) + 1
    return counts


# Enough to tell real English from legacy-font noise.
_COMMON_WORDS = {
    "the", "and", "district", "panchayat", "taluka", "village", "election",
    "name", "list", "gujarat", "total", "number", "sr", "no", "ward", "member",
    "state", "commission", "government", "office", "officer", "seat", "date",
}


def reclassify_by_content(conn: sqlite3.Connection, limit: int = 300) -> dict[str, int]:
    """Upgrade relevance by reading the document, not just its URL.

    URL/link-text classification misses an entire category: state-level reports
    that discuss the district inside their body. CAG's Gujarat audit reports are
    the clearest case -- 1,226 CAG PDFs scored zero district-relevance on their
    titles alone, yet a state audit report on local bodies is precisely where
    findings about this district's panchayats would appear.
    """
    import io

    from pypdf import PdfReader

    from polimarket.db import repo

    counts: dict[str, int] = {"scanned": 0, "upgraded_to_district": 0, "unchanged": 0}
    rows = conn.execute(
        """SELECT id, snapshot_id, relevance FROM discovered_document
           WHERE fetch_status='FETCHED' AND extraction_status IN ('OK','PARTIAL')
             AND snapshot_id IS NOT NULL AND relevance != 'district'
           LIMIT ?""", (limit,)).fetchall()

    for row in rows:
        counts["scanned"] += 1
        try:
            content = repo.snapshot_bytes(conn, int(row["snapshot_id"]))
            text = "\n".join((p.extract_text() or "")
                             for p in PdfReader(io.BytesIO(content)).pages)
        except Exception:
            continue
        if DISTRICT_TERMS.search(text):
            conn.execute(
                "UPDATE discovered_document SET relevance='district' WHERE id=?",
                (row["id"],))
            counts["upgraded_to_district"] += 1
        else:
            counts["unchanged"] += 1
    return counts
