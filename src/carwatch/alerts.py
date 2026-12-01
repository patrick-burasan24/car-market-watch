"""Regulile de alertă. Funcții pure peste baza de date, fără rețea.

Trei tipuri de alertă:
  * price_drop   - prețul unui anunț urmărit a scăzut peste un prag (% SAU sumă);
  * below_target - anunțul a ajuns la/sub max_price setat de tine în config;
  * good_deal    - anunț NOU cu preț mult sub mediana anunțurilor comparabile.

De ce mediana și nu media? Un singur anunț greșit („1 EUR” sau „999999 EUR”)
strică media, dar abia mișcă mediana. E o statistică robustă la valori aberante.
"""

from __future__ import annotations

from dataclasses import dataclass
from statistics import median

from . import storage
from .config import AlertConfig, SearchConfig
from .parser import Listing


@dataclass(frozen=True)
class Alert:
    kind: str
    listing: Listing
    old_price: int | None
    new_price: int
    pct: float | None
    message: str


def evaluate(conn, search: SearchConfig, listing: Listing, run_id: int,
             cfg: AlertConfig, simulated: bool = False) -> list[Alert]:
    """Se apelează ÎNAINTE de a salva observația curentă."""
    alerts: list[Alert] = []
    prev = storage.previous_observation(conn, listing.id, run_id)
    new = listing.price
    cur = listing.currency
    label = f"{listing.title} ({listing.year or '?'}, {_km(listing.mileage_km)})"

    # Comparăm doar prețuri în aceeași monedă. EUR->RON ar cere un curs BNR.
    old = prev["price"] if prev is not None and prev["currency"] == cur else None

    if old is not None and new < old:
        drop = old - new
        pct = 100.0 * drop / old
        if pct >= cfg.min_drop_pct or drop >= cfg.min_drop_abs:
            alerts.append(Alert("price_drop", listing, old, new, round(pct, 1),
                                f"{label}: {_n(old)} -> {_n(new)} {cur} (-{pct:.1f}%)"))

    if search.max_price is not None and cur == "EUR" and new <= search.max_price:
        crossed = old is None or old > search.max_price  # alertăm doar la „trecerea” pragului
        if crossed:
            alerts.append(Alert("below_target", listing, old, new, None,
                                f"{label}: {_n(new)} {cur} ≤ ținta ta de {_n(search.max_price)} {cur}"))

    if prev is None:  # anunț nou
        peers = storage.comparable_prices(conn, search.name, cur, listing.year, listing.id, simulated)
        if len(peers) >= cfg.deal_min_samples:
            med = median(peers)
            pct = 100.0 * (med - new) / med
            if pct >= cfg.deal_pct:
                alerts.append(Alert("good_deal", listing, int(med), new, round(pct, 1),
                                    f"{label}: {_n(new)} {cur}, cu {pct:.0f}% sub mediana "
                                    f"de {_n(int(med))} {cur} ({len(peers)} anunțuri comparabile)"))
    return alerts


def _n(value) -> str:
    """1234567 -> 1.234.567 (separatorul românesc de mii)."""
    return f"{int(value):,}".replace(",", ".")


def _km(value: int | None) -> str:
    return f"{_n(value)} km".replace(",", ".") if value is not None else "? km"
