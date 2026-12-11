"""Fetcher-ul politicos: singurul loc din proiect care vorbește HTTP.

Aici stau regulile 2-6 din curs:
  2. citim robots.txt și refuzăm URL-urile interzise;
  3. ne identificăm în User-Agent;
  4. lăsăm ≥ 1 s între cereri și facem backoff la 429/503;
  5. cache în memorie: nu cerem aceeași pagină de două ori într-o rulare;
  6. NU ocolim protecțiile anti-bot. La 401/402/403 ne oprim, nu ne deghizăm.
"""

from __future__ import annotations

import logging
import random
import time
from urllib.parse import urlparse

import requests

from .robots import RobotsRules

log = logging.getLogger(__name__)

RETRYABLE = {429, 503}         # „revino mai târziu” -> reîncercăm cu backoff
STOP = {401, 402, 403}         # „nu” -> ne oprim politicos
MAX_BODY_BYTES = 8 * 1024 * 1024  # protecție: nu citim răspunsuri uriașe în RAM


class BlockedError(RuntimeError):
    """Site-ul ne-a refuzat (401/402/403). Rularea trebuie oprită."""


class DisallowedError(RuntimeError):
    """robots.txt interzice URL-ul cerut."""


class PoliteFetcher:
    def __init__(self, user_agent: str, min_delay: float = 2.0, jitter: float = 1.0,
                 max_retries: int = 3, session: requests.Session | None = None,
                 sleep=time.sleep, clock=time.monotonic):
        self.user_agent = user_agent
        self.min_delay = min_delay
        self.jitter = jitter
        self.max_retries = max_retries
        self.session = session or requests.Session()
        self.session.headers.update({
            "User-Agent": user_agent,
            "Accept": "text/html,application/xhtml+xml",
            "Accept-Language": "ro-RO,ro;q=0.9,en;q=0.5",
        })
        # sleep și clock sunt injectabile ca testele să nu aștepte de-adevăratelea.
        self._sleep = sleep
        self._clock = clock
        self._last_request_at: float | None = None
        self._robots: dict[str, RobotsRules] = {}
        self._cache: dict[str, str] = {}
        self.requests_made = 0

    # -- politețe ---------------------------------------------------------
    def _wait_turn(self) -> None:
        if self._last_request_at is not None:
            elapsed = self._clock() - self._last_request_at
            wait = self.min_delay + random.uniform(0, self.jitter) - elapsed
            if wait > 0:
                self._sleep(wait)
        self._last_request_at = self._clock()

    def _robots_for(self, url: str) -> RobotsRules:
        p = urlparse(url)
        origin = f"{p.scheme}://{p.netloc}"
        if origin not in self._robots:
            text = self._raw_get(origin + "/robots.txt", allow_404=True)
            self._robots[origin] = RobotsRules(text or "")
        return self._robots[origin]

    # -- HTTP -------------------------------------------------------------
    def _raw_get(self, url: str, allow_404: bool = False) -> str:
        for attempt in range(self.max_retries + 1):
            self._wait_turn()
            self.requests_made += 1
            # timeout=(conectare, citire): fără timeout, un server mut ne-ar
            # bloca job-ul din Actions până la limita lui de 6 ore.
            resp = self.session.get(url, timeout=(10, 30), stream=True)
            status = resp.status_code
            log.info("GET %s -> %s", url, status)

            if status in STOP:
                raise BlockedError(f"{status} pentru {url}: site-ul spune „nu”, ne oprim.")
            if status in RETRYABLE and attempt < self.max_retries:
                delay = _retry_after(resp.headers.get("Retry-After"), default=2 ** (attempt + 2))
                log.warning("%s: aștept %.0f s (încercarea %d)", status, delay, attempt + 1)
                resp.close()  # eliberăm conexiunea înainte de reîncercare
                self._sleep(delay)
                continue
            if status == 404 and allow_404:
                return ""
            resp.raise_for_status()

            body = resp.raw.read(MAX_BODY_BYTES + 1, decode_content=True)
            if len(body) > MAX_BODY_BYTES:
                raise RuntimeError(f"Răspuns prea mare de la {url}")
            return body.decode(resp.encoding or "utf-8", errors="replace")
        raise RuntimeError(f"Am epuizat reîncercările pentru {url}")

    def get(self, url: str) -> str:
        if url in self._cache:
            return self._cache[url]
        if not self._robots_for(url).can_fetch(self.user_agent, url):
            raise DisallowedError(f"robots.txt interzice {url}")
        html = self._raw_get(url)
        self._cache[url] = html
        return html


def _retry_after(value: str | None, default: float) -> float:
    """Header-ul Retry-After poate fi un număr de secunde. Îl plafonăm la 5 minute."""
    try:
        return min(300.0, max(1.0, float(value)))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return float(default)
