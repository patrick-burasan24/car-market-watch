"""Leagă piesele: o rulare = toate căutările din config, pagină cu pagină.

Același `process_listings` e folosit și de rulările reale, și de generatorul
de date fictive, deci alertele simulate trec prin EXACT aceeași logică.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from urllib.parse import urlencode, urlparse, urlunparse, parse_qsl

from . import alerts as alert_rules
from . import storage
from .config import Config, SearchConfig
from .fetcher import BlockedError, DisallowedError, PoliteFetcher
from .parser import Listing, parse_listing_page

log = logging.getLogger(__name__)


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def page_url(base: str, page: int) -> str:
    """Pagina 1 = URL-ul de bază; restul primesc ?page=N (permis de robots.txt)."""
    if page == 1:
        return base
    parts = urlparse(base)
    query = dict(parse_qsl(parts.query))
    query["page"] = str(page)
    return urlunparse(parts._replace(query=urlencode(query)))


def process_listings(conn, cfg: Config, search: SearchConfig, listings: list[Listing],
                     run_id: int, observed_at: str, simulated: bool = False) -> int:
    """Evaluează alertele, apoi salvează observațiile. Întoarce nr. de alerte noi."""
    new_alerts = 0
    for listing in listings:
        # Ordinea contează: întâi comparăm cu trecutul (evaluate), apoi salvăm
        # anunțul (altfel „prețul anterior” ar fi chiar cel de acum), apoi alertele
        # (care au cheie străină spre listings, deci anunțul trebuie să existe).
        found = alert_rules.evaluate(conn, search, listing, run_id, cfg.alerts, simulated)
        storage.save_observation(conn, search.name, listing, run_id, observed_at, simulated)
        for a in found:
            if storage.save_alert(conn, listing_id=listing.id, run_id=run_id,
                                  created_at=observed_at, kind=a.kind, old_price=a.old_price,
                                  new_price=a.new_price, currency=listing.currency, pct=a.pct,
                                  message=a.message, simulated=simulated):
                new_alerts += 1
    return new_alerts


def run_once(conn, cfg: Config, fetcher: PoliteFetcher) -> tuple[str, int]:
    """O rulare reală. Întoarce (status, nr. alerte noi)."""
    started = utc_now()
    run_id = storage.start_run(conn, started)
    conn.commit()
    pages = seen = alerts_count = 0
    status, notes = "ok", []

    try:
        for search in cfg.searches:
            for page in range(1, search.max_pages + 1):
                url = page_url(search.url, page)
                try:
                    html = fetcher.get(url)
                except DisallowedError as exc:
                    notes.append(str(exc))
                    status = "partial"
                    break
                pages += 1
                listings = parse_listing_page(html)
                if not listings:
                    notes.append(f"0 anunțuri pe {url} (structura paginii s-a schimbat?)")
                    status = "partial"
                    break
                seen += len(listings)
                alerts_count += process_listings(conn, cfg, search, listings, run_id, started)
                conn.commit()  # salvăm după fiecare pagină: o eroare târzie nu pierde tot
                if len(listings) < 20:  # ultima pagină
                    break
    except BlockedError as exc:
        status = "blocked"
        notes.append(str(exc))
    except Exception as exc:  # noqa: BLE001 - vrem rularea marcată, nu un crash mut
        status = "error"
        notes.append(f"{type(exc).__name__}: {exc}")
        log.exception("Rulare eșuată")
    finally:
        storage.finish_run(conn, run_id, utc_now(), status, pages, seen,
                           " | ".join(notes)[:1000] or None)
        conn.commit()
    return status, alerts_count
