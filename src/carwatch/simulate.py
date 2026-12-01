"""Generator de istoric FICTIV (20 nov – 1 dec), pentru demo.

Ce face: simulează rulări la fiecare 6 ore, exact ca botul real, cu anunțuri
inventate care își schimbă prețul, apar sau dispar (sunt „vândute”).
Fiecare rulare simulată trece prin `pipeline.process_listings`, deci
alertele fictive sunt produse de ACEEAȘI logică ca cele reale.

Onestitate: toate rândurile au is_simulated = 1, id-urile încep cu „SIM”,
iar URL-urile duc spre o adresă inexistentă (pagina 404 a Autovit), nu spre
anunțuri reale. Raportul le marchează cu 🧪.

Determinism: `random.Random(seed)` produce mereu același istoric pentru
același seed, ca să poți reproduce exact datele.
"""

from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone

from . import storage
from .config import Config, SearchConfig
from .parser import Listing
from .pipeline import process_listings

CITIES = [("București", "București"), ("Cluj-Napoca", "Cluj"), ("Iași", "Iași"),
          ("Timișoara", "Timiș"), ("Brașov", "Brașov"), ("Constanța", "Constanța"),
          ("Craiova", "Dolj"), ("Ploiești", "Prahova"), ("Oradea", "Bihor"), ("Sibiu", "Sibiu")]

# (versiuni, an minim, an maxim, preț de bază la anul minim, + EUR pe an, combustibil)
MODELS = {
    "Dacia Logan": (["1.5 dCi Laureate", "1.0 SCe Access", "TCe 90 Comfort", "1.2 Ambiance",
                     "ECO-G 100 Expression"], 2012, 2024, 3600, 800, ["diesel", "petrol", "lpg"]),
    "VW Golf": (["1.6 TDI Comfortline", "1.4 TSI Highline", "2.0 TDI DSG", "1.0 TSI Life",
                 "1.5 eTSI Style"], 2011, 2023, 5600, 1300, ["diesel", "petrol"]),
    "Skoda Octavia": (["1.6 TDI Ambition", "2.0 TDI Style", "1.5 TSI Clever", "1.4 TSI Elegance",
                       "2.0 TDI DSG Combi"], 2011, 2023, 6000, 1350, ["diesel", "petrol"]),
}
DEFAULT_MODEL = (["Base"], 2012, 2023, 4000, 900, ["petrol"])


def _round50(x: float) -> int:
    return max(500, int(round(x / 50.0)) * 50)


class _Market:
    def __init__(self, search: SearchConfig, rng: random.Random, start_id: int):
        self.search = search
        self.rng = rng
        self.next_id = start_id
        self.active: dict[str, Listing] = {}

    def fair_price(self, year: int, km: int) -> float:
        _, y0, _, base, per_year, _ = MODELS.get(self.search.name, DEFAULT_MODEL)
        km_penalty = max(0.0, (km - (2026 - year) * 15000) / 1000.0) * 8  # 8 EUR / 1000 km peste medie
        return base + (year - y0) * per_year - km_penalty

    def new_listing(self, created_at: str, underpriced: bool = False) -> Listing:
        versions, y0, y1, *_rest, fuels = MODELS.get(self.search.name, DEFAULT_MODEL)
        year = self.rng.randint(y0, y1)
        km = max(5000, int(self.rng.gauss((2026 - year) * 15500, 25000)) // 1000 * 1000)
        price = self.fair_price(year, km) * self.rng.uniform(0.9, 1.12)
        if underpriced:
            price *= self.rng.uniform(0.72, 0.8)
        city, region = self.rng.choice(CITIES)
        lid = f"SIM{self.next_id:07d}"
        self.next_id += 1
        listing = Listing(
            id=lid, title=f"{self.search.name} {self.rng.choice(versions)}",
            url=f"https://www.autovit.ro/simulat/{lid}", price=_round50(price), currency="EUR",
            year=year, mileage_km=km, fuel=self.rng.choice(fuels), city=city, region=region,
            created_at=created_at,
        )
        self.active[lid] = listing
        return listing

    def tick(self, ts: str) -> None:
        """O „zi din viața pieței” între două rulări (6 ore)."""
        rng = self.rng
        for lid, l in list(self.active.items()):
            r = rng.random()
            if r < 0.015:
                del self.active[lid]                          # vândut
            elif r < 0.075:
                cut = rng.uniform(0.02, 0.09)                 # vânzătorul lasă din preț
                self.active[lid] = _replace_price(l, _round50(l.price * (1 - cut)))
            elif r < 0.085:
                self.active[lid] = _replace_price(l, _round50(l.price * rng.uniform(1.02, 1.04)))
        if rng.random() < 0.35:
            self.new_listing(ts, underpriced=rng.random() < 0.2)


def _replace_price(l: Listing, price: int) -> Listing:
    from dataclasses import replace
    return replace(l, price=price)


def seed_fake_history(conn, cfg: Config, start: datetime, end: datetime,
                      seed: int = 42, initial_per_search: int = 14) -> dict:
    if conn.execute("SELECT COUNT(*) FROM runs WHERE is_simulated=1").fetchone()[0]:
        raise RuntimeError("Există deja date simulate. Folosește --reset ca să le regenerezi.")

    rng = random.Random(seed)
    markets = [_Market(s, rng, start_id=1_000_000 * (i + 1)) for i, s in enumerate(cfg.searches)]
    ts = start.replace(minute=17, second=0, microsecond=0, tzinfo=timezone.utc)
    runs = alerts = 0
    first = True
    while ts <= end:
        iso = ts.isoformat()
        run_id = storage.start_run(conn, iso, simulated=True)
        seen = 0
        for m in markets:
            if first:
                for _ in range(initial_per_search):
                    m.new_listing(iso)
            else:
                m.tick(iso)
            listings = list(m.active.values())
            seen += len(listings)
            alerts += process_listings(conn, cfg, m.search, listings, run_id, iso, simulated=True)
        storage.finish_run(conn, run_id, (ts + timedelta(minutes=2)).isoformat(), "ok",
                           pages=sum(s.max_pages for s in cfg.searches), seen=seen,
                           note="date simulate")
        runs += 1
        first = False
        ts += timedelta(hours=6)
    conn.commit()
    return {"runs": runs, "alerts": alerts}


def reset_simulated(conn) -> None:
    """Șterge DOAR rândurile simulate; datele reale rămân neatinse."""
    conn.execute("DELETE FROM alerts WHERE is_simulated=1")
    conn.execute("DELETE FROM observations WHERE run_id IN (SELECT id FROM runs WHERE is_simulated=1)")
    conn.execute("DELETE FROM listings WHERE is_simulated=1")
    conn.execute("DELETE FROM runs WHERE is_simulated=1")
    conn.commit()
