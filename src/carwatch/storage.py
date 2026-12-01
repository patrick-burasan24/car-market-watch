"""Stocare în SQLite: un singur fișier, data/carwatch.db, salvat în repo.

De ce SQLite? E SQL adevărat (același limbaj ca pentru magazinul NERGISMED),
nu cere server și merge perfect pe un runner GitHub Actions efemer:
la fiecare rulare descărcăm repo-ul cu baza, o actualizăm și o urcăm înapoi.

Securitate: TOATE interogările folosesc parametri `?`. Nu construim niciodată
SQL prin concatenare de string-uri, pentru că un titlu de anunț ca
`'); DROP TABLE listings;--` ar deveni altfel cod executat (SQL injection).

Datele fictive au coloana is_simulated = 1, ca să nu poată fi confundate
niciodată cu cele reale în rapoarte.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from .parser import Listing

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at    TEXT NOT NULL,
    finished_at   TEXT,
    status        TEXT NOT NULL DEFAULT 'running',  -- ok | partial | blocked | error | running
    pages_fetched INTEGER NOT NULL DEFAULT 0,
    listings_seen INTEGER NOT NULL DEFAULT 0,
    note          TEXT,
    is_simulated  INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS listings (
    id           TEXT PRIMARY KEY,
    search       TEXT NOT NULL,
    title        TEXT NOT NULL,
    url          TEXT NOT NULL,
    year         INTEGER,
    mileage_km   INTEGER,
    fuel         TEXT,
    engine_cc    INTEGER,
    power_hp     INTEGER,
    city         TEXT,
    region       TEXT,
    first_seen   TEXT NOT NULL,
    last_seen    TEXT NOT NULL,
    is_simulated INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS observations (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    listing_id  TEXT NOT NULL REFERENCES listings(id),
    run_id      INTEGER NOT NULL REFERENCES runs(id),
    observed_at TEXT NOT NULL,
    price       INTEGER NOT NULL CHECK (price > 0),
    currency    TEXT NOT NULL,
    UNIQUE (listing_id, run_id)
);
CREATE INDEX IF NOT EXISTS idx_obs_listing ON observations(listing_id, observed_at);

CREATE TABLE IF NOT EXISTS alerts (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    listing_id   TEXT NOT NULL REFERENCES listings(id),
    run_id       INTEGER NOT NULL REFERENCES runs(id),
    created_at   TEXT NOT NULL,
    kind         TEXT NOT NULL,         -- price_drop | below_target | good_deal
    old_price    INTEGER,
    new_price    INTEGER NOT NULL,
    currency     TEXT NOT NULL,
    pct          REAL,
    message      TEXT NOT NULL,
    is_simulated INTEGER NOT NULL DEFAULT 0,
    -- aceeași alertă pentru același preț nu se repetă la fiecare rulare
    UNIQUE (listing_id, kind, new_price)
);
"""


def connect(path: str | Path) -> sqlite3.Connection:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row          # rândurile se citesc ca dicționare
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    return conn


def start_run(conn, started_at: str, simulated: bool = False) -> int:
    cur = conn.execute(
        "INSERT INTO runs (started_at, is_simulated) VALUES (?, ?)", (started_at, int(simulated))
    )
    return int(cur.lastrowid)


def finish_run(conn, run_id: int, finished_at: str, status: str,
               pages: int, seen: int, note: str | None = None) -> None:
    conn.execute(
        "UPDATE runs SET finished_at=?, status=?, pages_fetched=?, listings_seen=?, note=? WHERE id=?",
        (finished_at, status, pages, seen, note, run_id),
    )


def previous_observation(conn, listing_id: str, run_id: int):
    """Ultimul preț văzut ÎNAINTE de rularea curentă (sau None dacă e anunț nou)."""
    return conn.execute(
        "SELECT price, currency FROM observations WHERE listing_id=? AND run_id<? "
        "ORDER BY run_id DESC LIMIT 1",
        (listing_id, run_id),
    ).fetchone()


def save_observation(conn, search: str, listing: Listing, run_id: int,
                     observed_at: str, simulated: bool = False) -> None:
    # UPSERT: dacă anunțul există, actualizăm doar ce se poate schimba.
    conn.execute(
        """
        INSERT INTO listings (id, search, title, url, year, mileage_km, fuel, engine_cc,
                              power_hp, city, region, first_seen, last_seen, is_simulated)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(id) DO UPDATE SET
            title=excluded.title, mileage_km=excluded.mileage_km, last_seen=excluded.last_seen
        """,
        (listing.id, search, listing.title, listing.url, listing.year, listing.mileage_km,
         listing.fuel, listing.engine_cc, listing.power_hp, listing.city, listing.region,
         observed_at, observed_at, int(simulated)),
    )
    conn.execute(
        "INSERT OR IGNORE INTO observations (listing_id, run_id, observed_at, price, currency) "
        "VALUES (?, ?, ?, ?, ?)",
        (listing.id, run_id, observed_at, listing.price, listing.currency),
    )


def comparable_prices(conn, search: str, currency: str, year: int | None,
                      exclude_id: str, simulated: bool) -> list[int]:
    """Prețul curent (ultima observație) al anunțurilor similare din aceeași căutare."""
    if year is None:
        return []
    rows = conn.execute(
        """
        SELECT o.price FROM observations o
        JOIN listings l ON l.id = o.listing_id
        WHERE l.search=? AND o.currency=? AND l.year BETWEEN ? AND ?
          AND l.id<>? AND l.is_simulated=?
          AND o.run_id = (SELECT MAX(run_id) FROM observations WHERE listing_id=l.id)
        """,
        (search, currency, year - 1, year + 1, exclude_id, int(simulated)),
    ).fetchall()
    return [r["price"] for r in rows]


def save_alert(conn, *, listing_id, run_id, created_at, kind, old_price, new_price,
               currency, pct, message, simulated=False) -> bool:
    cur = conn.execute(
        """INSERT OR IGNORE INTO alerts (listing_id, run_id, created_at, kind, old_price,
               new_price, currency, pct, message, is_simulated)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (listing_id, run_id, created_at, kind, old_price, new_price, currency, pct,
         message, int(simulated)),
    )
    return cur.rowcount == 1
