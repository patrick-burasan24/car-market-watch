"""Transformă HTML-ul unei pagini de listare Autovit în obiecte `Listing`.

„Încearcă întâi ușa cea mai ieftină” (slide-ul 9): pagina Autovit e
construită cu Next.js și conține deja datele structurate într-un
<script id="__NEXT_DATA__"> (JSON). E mult mai stabil decât să ghicim
clase CSS precum `ooa-tc5357`, care se schimbă la fiecare build al lor.

Ordinea strategiilor:
  1. __NEXT_DATA__ -> urqlState -> advertSearch.edges[].node   (complet)
  2. JSON-LD (schema.org OfferCatalog)                           (rezervă)

Regula 7 (fără date personale): NU extragem câmpul `seller`. Păstrăm doar
ce ține de mașină și de preț, plus orașul/județul (date publice, agregate).
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass

from bs4 import BeautifulSoup

log = logging.getLogger(__name__)

MAX_REASONABLE_PRICE = 5_000_000
ID_FROM_URL = re.compile(r"-ID([A-Za-z0-9]+)\.html")


@dataclass(frozen=True)
class Listing:
    id: str
    title: str
    url: str
    price: int
    currency: str
    year: int | None = None
    mileage_km: int | None = None
    fuel: str | None = None
    engine_cc: int | None = None
    power_hp: int | None = None
    city: str | None = None
    region: str | None = None
    created_at: str | None = None


def _to_int(value) -> int | None:
    try:
        return int(str(value).replace(" ", ""))
    except (TypeError, ValueError):
        return None


def _valid(listing: Listing) -> bool:
    return (0 < listing.price < MAX_REASONABLE_PRICE
            and listing.currency in {"EUR", "RON"}
            and listing.url.startswith("https://www.autovit.ro/"))


def _from_next_data(soup: BeautifulSoup) -> list[Listing] | None:
    tag = soup.find("script", id="__NEXT_DATA__")
    if tag is None or not tag.string:
        return None
    try:
        urql = json.loads(tag.string)["props"]["pageProps"]["urqlState"]
    except (KeyError, TypeError, json.JSONDecodeError):
        return None

    # urqlState e un dicționar {hash: {"data": "<alt JSON, ca text>"}}.
    # Căutăm intrarea care conține rezultatul căutării, fără să depindem de hash.
    for entry in urql.values():
        data_text = entry.get("data") if isinstance(entry, dict) else None
        if not data_text or "advertSearch" not in data_text:
            continue
        try:
            edges = json.loads(data_text)["advertSearch"]["edges"]
        except (KeyError, TypeError, json.JSONDecodeError):
            continue

        out = []
        for edge in edges:
            node = edge.get("node") or {}
            try:
                amount = node["price"]["amount"]
                params = {p["key"]: p.get("value") for p in node.get("parameters", [])}
                loc = node.get("location") or {}
                listing = Listing(
                    id=str(node["id"]),
                    title=str(node["title"]).strip(),
                    url=str(node["url"]),
                    price=int(amount["units"]),
                    currency=str(amount["currencyCode"]).upper(),
                    year=_to_int(params.get("year")),
                    mileage_km=_to_int(params.get("mileage")),
                    fuel=params.get("fuel_type"),
                    engine_cc=_to_int(params.get("engine_capacity")),
                    power_hp=_to_int(params.get("engine_power")),
                    city=((loc.get("city") or {}).get("name")),
                    region=((loc.get("region") or {}).get("name")),
                    created_at=node.get("createdAt"),
                )
            except (KeyError, TypeError, ValueError) as exc:
                log.debug("Nod sărit: %r", exc)
                continue
            if _valid(listing):
                out.append(listing)
        return out
    return None


def _from_json_ld(soup: BeautifulSoup) -> list[Listing]:
    out = []
    for tag in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(tag.string or "")
        except json.JSONDecodeError:
            continue
        items = (data.get("mainEntity") or {}).get("itemListElement", []) if isinstance(data, dict) else []
        for offer in items:
            try:
                car = offer["itemOffered"]
                spec = offer["priceSpecification"]
                url = car.get("url") or offer.get("url") or ""
                m = ID_FROM_URL.search(url)
                if not m:
                    continue  # fără un id stabil nu putem urmări prețul în timp
                listing = Listing(
                    id=m.group(1), title=str(car["name"]), url=url,
                    price=int(float(spec["price"])), currency=str(spec["priceCurrency"]).upper(),
                    year=_to_int(car.get("modelDate")), fuel=car.get("fuelType"),
                )
            except (KeyError, TypeError, ValueError):
                continue
            if _valid(listing):
                out.append(listing)
    return out


def parse_listing_page(html: str) -> list[Listing]:
    soup = BeautifulSoup(html, "lxml")
    listings = _from_next_data(soup)
    if listings is None:
        log.warning("__NEXT_DATA__ lipsește sau s-a schimbat; încerc JSON-LD.")
        listings = _from_json_ld(soup)
    # De-duplicare după id: anunțurile promovate pot apărea de două ori.
    unique: dict[str, Listing] = {}
    for item in listings:
        unique.setdefault(item.id, item)
    return list(unique.values())
