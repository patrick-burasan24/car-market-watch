"""Încarcă și validează config.toml.

De ce validăm? Un URL greșit sau un prag negativ ar produce alerte
absurde abia după câteva zile. Mai bine crăpăm imediat, cu un mesaj clar.
"""

from __future__ import annotations

import tomllib  # în biblioteca standard din Python 3.11
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

ALLOWED_HOSTS = {"www.autovit.ro", "autovit.ro"}


@dataclass(frozen=True)
class SearchConfig:
    name: str
    url: str
    max_pages: int = 1
    max_price: int | None = None


@dataclass(frozen=True)
class BotConfig:
    user_agent: str
    min_delay_seconds: float
    jitter_seconds: float
    max_retries: int
    run_until: date


@dataclass(frozen=True)
class AlertConfig:
    min_drop_pct: float
    min_drop_abs: int
    deal_pct: float
    deal_min_samples: int


@dataclass(frozen=True)
class Config:
    bot: BotConfig
    alerts: AlertConfig
    searches: tuple[SearchConfig, ...]


def load_config(path: str | Path) -> Config:
    with open(path, "rb") as f:  # tomllib cere fișierul deschis binar
        raw = tomllib.load(f)

    b = raw["bot"]
    bot = BotConfig(
        user_agent=str(b["user_agent"]),
        # Nu lăsăm pe nimeni să coboare sub 1 s, nici din greșeală (regula 4).
        min_delay_seconds=max(1.0, float(b.get("min_delay_seconds", 2.0))),
        jitter_seconds=max(0.0, float(b.get("jitter_seconds", 1.0))),
        max_retries=min(5, max(0, int(b.get("max_retries", 3)))),
        run_until=date.fromisoformat(b["run_until"]),
    )

    a = raw["alerts"]
    alerts = AlertConfig(
        min_drop_pct=float(a["min_drop_pct"]),
        min_drop_abs=int(a["min_drop_abs"]),
        deal_pct=float(a["deal_pct"]),
        deal_min_samples=int(a["deal_min_samples"]),
    )
    if alerts.min_drop_pct <= 0 or alerts.min_drop_abs <= 0 or not 0 < alerts.deal_pct < 100:
        raise ValueError("Pragurile de alertă trebuie să fie pozitive (și deal_pct < 100).")

    searches = []
    names = set()
    for s in raw.get("search", []):
        url = str(s["url"])
        parsed = urlparse(url)
        # Securitate: botul nu are voie să fie îndreptat spre alt domeniu
        # printr-o modificare de config (ar putea deveni unealtă de spam).
        if parsed.scheme != "https" or parsed.hostname not in ALLOWED_HOSTS:
            raise ValueError(f"URL nepermis în config: {url}")
        if "_price" in url or "[order]" in url:
            raise ValueError(f"URL interzis de robots.txt (filtru preț/sortare): {url}")
        name = str(s["name"])
        if name in names:
            raise ValueError(f"Nume de căutare duplicat: {name}")
        names.add(name)
        searches.append(
            SearchConfig(
                name=name,
                url=url,
                max_pages=min(5, max(1, int(s.get("max_pages", 1)))),
                max_price=int(s["max_price"]) if "max_price" in s else None,
            )
        )
    if not searches:
        raise ValueError("Config-ul nu are nicio secțiune [[search]].")
    return Config(bot=bot, alerts=alerts, searches=tuple(searches))
