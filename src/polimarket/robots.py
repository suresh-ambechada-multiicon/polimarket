"""robots.txt compliance.

The collection spec is explicit: never bypass access controls. This module is
the gate -- Fetcher refuses a disallowed path rather than fetching it, and
honours any Crawl-delay the host declares (PRS, for one, asks for 10 seconds).
"""

from __future__ import annotations

import urllib.robotparser
from dataclasses import dataclass, field
from urllib.parse import urlparse

import httpx


class RobotsDisallowed(RuntimeError):
    """Raised instead of fetching a path robots.txt forbids."""


@dataclass
class RobotsCache:
    user_agent: str
    timeout: float = 15.0
    # A host that fails to serve robots.txt is treated as permissive, which is
    # the RFC behaviour -- but a 200 that is not robots.txt (some portals serve
    # their homepage) parses to no rules, which is the same thing.
    _parsers: dict[str, urllib.robotparser.RobotFileParser | None] = field(default_factory=dict)

    def _parser(self, url: str) -> urllib.robotparser.RobotFileParser | None:
        parts = urlparse(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        if origin in self._parsers:
            return self._parsers[origin]

        parser: urllib.robotparser.RobotFileParser | None = None
        try:
            response = httpx.get(
                f"{origin}/robots.txt",
                headers={"User-Agent": self.user_agent},
                timeout=self.timeout,
                follow_redirects=True,
            )
            if response.status_code == 200 and "text/html" not in response.headers.get(
                "content-type", ""
            ):
                parser = urllib.robotparser.RobotFileParser()
                parser.parse(response.text.splitlines())
        except httpx.HTTPError:
            parser = None

        self._parsers[origin] = parser
        return parser

    def allowed(self, url: str) -> bool:
        parser = self._parser(url)
        return True if parser is None else parser.can_fetch(self.user_agent, url)

    def crawl_delay(self, url: str) -> float | None:
        parser = self._parser(url)
        if parser is None:
            return None
        try:
            delay = parser.crawl_delay(self.user_agent)
        except Exception:
            return None
        return float(delay) if delay is not None else None

    def check(self, url: str) -> None:
        if not self.allowed(url):
            raise RobotsDisallowed(f"robots.txt disallows {url}")
