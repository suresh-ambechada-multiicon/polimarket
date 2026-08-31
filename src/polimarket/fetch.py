"""HTTP layer. Fetch, snapshot, then parse -- never parse an unsnapshotted byte.

Politeness is not optional here: these are government portals, several of them
single-server static HTML. Requests are serialised with a delay.
"""

from __future__ import annotations

import sqlite3
import time
from dataclasses import dataclass
from typing import Any

import httpx

from polimarket.config import settings
from polimarket.db import repo
from polimarket.robots import RobotsCache


@dataclass
class Fetched:
    snapshot_id: int | None
    content: bytes
    status: int
    from_cache: bool          # bytes identical to a snapshot we already had
    url: str

    def text(self, encoding: str = "utf-8") -> str:
        return self.content.decode(encoding, errors="replace")


class Fetcher:
    def __init__(self, conn: sqlite3.Connection, *, ingest_run_id: int | None = None,
                 delay: float | None = None, obey_robots: bool = True) -> None:
        self.conn = conn
        self.ingest_run_id = ingest_run_id
        self.delay = settings.request_delay if delay is None else delay
        self.obey_robots = obey_robots
        self.robots = RobotsCache(settings.user_agent)
        self._last_request = 0.0
        self._host_delays: dict[str, float] = {}
        self._client = httpx.Client(
            headers={"User-Agent": settings.user_agent},
            timeout=settings.request_timeout,
            follow_redirects=True,
        )

    def __enter__(self) -> Fetcher:
        return self

    def __exit__(self, *exc: object) -> None:
        self._client.close()

    def _throttle(self, url: str) -> None:
        """Our own delay, or the host's Crawl-delay, whichever is longer."""
        delay = self.delay
        if self.obey_robots:
            if url not in self._host_delays:
                declared = self.robots.crawl_delay(url)
                self._host_delays[url] = declared if declared is not None else 0.0
            delay = max(delay, self._host_delays[url])

        gap = time.monotonic() - self._last_request
        if gap < delay:
            time.sleep(delay - gap)
        self._last_request = time.monotonic()

    def get(
        self,
        url: str,
        *,
        source_slug: str,
        params: dict[str, Any] | None = None,
        expect_status: tuple[int, ...] = (200,),
        retries: int = 3,
        snapshot: bool = True,
    ) -> Fetched:
    # snapshot=False is for discovery traffic only -- catalogue index pages that
    # no fact is ever derived from. Anything that becomes a fact must be
    # snapshotted, or its provenance cannot be reproduced.
        if self.obey_robots:
            self.robots.check(url)

        last_error: Exception | None = None
        for attempt in range(retries):
            self._throttle(url)
            try:
                response = self._client.get(url, params=params)
            except httpx.HTTPError as exc:
                last_error = exc
                time.sleep(2 ** attempt)
                continue

            if response.status_code not in expect_status:
                if response.status_code in (429, 502, 503, 504) and attempt < retries - 1:
                    time.sleep(2 ** attempt * 5)
                    continue
                raise httpx.HTTPStatusError(
                    f"{response.status_code} for {url}", request=response.request,
                    response=response,
                )

            if not snapshot:
                safe_url = repo.redact_url(str(response.url))
                return Fetched(snapshot_id=None, content=response.content,
                               status=response.status_code, from_cache=False,
                               url=safe_url)

            before = self._snapshot_count(source_slug)
            safe_url = repo.redact_url(str(response.url))
            snapshot_id = repo.record_snapshot(
                self.conn,
                source_slug=source_slug,
                url=safe_url,
                content=response.content,
                http_status=response.status_code,
                media_type=response.headers.get("content-type"),
                request_params=params,
                ingest_run_id=self.ingest_run_id,
                etag=response.headers.get("etag"),
                last_modified=response.headers.get("last-modified"),
            )
            return Fetched(
                snapshot_id=snapshot_id,
                content=response.content,
                status=response.status_code,
                from_cache=self._snapshot_count(source_slug) == before,
                url=safe_url,
            )

        raise RuntimeError(f"giving up on {url} after {retries} attempts") from last_error

    def _snapshot_count(self, source_slug: str) -> int:
        return int(
            self.conn.execute(
                "SELECT count(*) c FROM source_snapshot WHERE source_id=?",
                (repo.source_id(self.conn, source_slug),),
            ).fetchone()["c"]
        )
