"""A polite HTTP client: one User-Agent, timeouts, ~1 request/second per host, robots.txt respected."""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from urllib import robotparser
from urllib.parse import urlsplit

import requests

from . import config

log = logging.getLogger(__name__)

MAX_GAP_SECONDS = 10.0
CHUNK = 65536


def _read_capped(r) -> str:
    """Body up to MAX_BYTES, giving up after TOTAL_SECONDS even if the server keeps trickling."""
    deadline = time.monotonic() + config.TOTAL_SECONDS
    chunks, size = [], 0
    for chunk in r.iter_content(CHUNK):
        chunks.append(chunk)
        size += len(chunk)
        if size >= config.MAX_BYTES or time.monotonic() > deadline:
            break
    return b"".join(chunks).decode(r.encoding or "utf-8", errors="replace")


@dataclass(frozen=True)
class Response:
    url: str
    status: int  # 0 = network error, -1 = disallowed by robots.txt
    text: str

    @property
    def ok(self) -> bool:
        return 200 <= self.status < 300


class PoliteFetcher:
    def __init__(self, user_agent: str = config.USER_AGENT, gap: float = config.HOST_GAP_SECONDS):
        self._ua = user_agent
        self._gap = gap
        self._session = requests.Session()
        self._session.headers.update({"User-Agent": user_agent, "Accept-Language": "en"})
        self._lock = threading.Lock()
        self._host_locks: dict[str, threading.Lock] = {}
        self._last: dict[str, float] = {}
        self._gaps: dict[str, float] = {}
        self._robots: dict[str, robotparser.RobotFileParser | None] = {}

    def _host_lock(self, host: str) -> threading.Lock:
        with self._lock:
            return self._host_locks.setdefault(host, threading.Lock())

    def _raw_get(self, url: str) -> Response:
        """GET with the per-host gap; no robots check (used for robots.txt itself)."""
        host = urlsplit(url).netloc.lower()
        with self._host_lock(host):
            wait = self._last.get(host, 0) + self._gaps.get(host, self._gap) - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            try:
                with self._session.get(url, timeout=(config.CONNECT_TIMEOUT, config.READ_TIMEOUT),
                                       stream=True, allow_redirects=True) as r:
                    text = _read_capped(r)
                    if r.status_code == 429:  # asked to slow down: double this host's gap (up to a cap)
                        self._gaps[host] = min(self._gaps.get(host, self._gap) * 2, MAX_GAP_SECONDS)
                    return Response(r.url, r.status_code, text)
            except (requests.RequestException, OSError, ValueError) as exc:
                log.debug("GET %s failed: %s", url, exc)
                return Response(url, 0, "")
            finally:
                self._last[host] = time.monotonic()

    def _robots_for(self, scheme: str, host: str) -> robotparser.RobotFileParser | None:
        key = f"{scheme}://{host}"
        with self._lock:
            if key in self._robots:
                return self._robots[key]
        resp = self._raw_get(f"{key}/robots.txt")
        # RFC 9309: a 4xx robots.txt means "no rules" (allowed); a 5xx or network error means "assume
        # everything is disallowed" until it can be read.
        parser = None
        if resp.ok and resp.text:
            parser = robotparser.RobotFileParser()
            parser.parse(resp.text.splitlines())
        elif resp.status == 0 or resp.status >= 500:
            parser = robotparser.RobotFileParser()
            parser.parse(["User-agent: *", "Disallow: /"])
        with self._lock:
            self._robots[key] = parser
        return parser

    def allowed(self, url: str) -> bool:
        parts = urlsplit(url)
        parser = self._robots_for(parts.scheme or "https", parts.netloc.lower())
        return parser is None or parser.can_fetch(self._ua, url)

    def get(self, url: str) -> Response:
        if not self.allowed(url):
            return Response(url, -1, "")
        return self._raw_get(url)
