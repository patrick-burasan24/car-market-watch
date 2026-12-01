"""Teste: rulează cu `pytest` din rădăcina proiectului.

Testăm fiecare piesă izolat, fără rețea: parserul pe HTML sintetic,
robots pe reguli reale de la Autovit, alertele pe o bază SQLite în memorie,
fetcher-ul pe un server fals.
"""

from datetime import datetime, timezone
from pathlib import Path

import pytest

from carwatch import storage
from carwatch.config import load_config
from carwatch.fetcher import BlockedError, DisallowedError, PoliteFetcher
from carwatch.parser import parse_listing_page
from carwatch.pipeline import page_url, process_listings
from carwatch.report import build_report
from carwatch.robots import RobotsRules
from carwatch.simulate import seed_fake_history

from fixtures import json_ld_page, listing_page, node

ROOT = Path(__file__).resolve().parents[1]
UA = "CarMarketWatch/1.0 (test)"

AUTOVIT_ROBOTS = """
User-agent: trovitBot
Disallow: /
User-agent: *
Disallow: /api/
Disallow: *[order]=*
Disallow: *_price*
Disallow: /*--*
Allow: /
"""


@pytest.fixture
def cfg():
    return load_config(ROOT / "config.toml")


@pytest.fixture
def conn():
    c = storage.connect(":memory:")
    yield c
    c.close()


# --- parser --------------------------------------------------------------
def test_parser_reads_next_data_and_drops_seller():
    html = listing_page([node("1", "Dacia Logan", 9000), node("2", "Dacia Logan", 7500)])
    out = parse_listing_page(html)
    assert [l.id for l in out] == ["1", "2"]
    assert out[0].price == 9000 and out[0].year == 2018 and out[0].mileage_km == 120000
    assert out[0].city == "Cluj-Napoca"
    assert not hasattr(out[0], "seller")


def test_parser_rejects_garbage_and_foreign_urls():
    html = listing_page([node("1", "ok", 9000), node("2", "zero", 0),
                         node("3", "evil", 5000, url="https://evil.example/x"),
                         node("1", "duplicat", 9000)])
    assert [l.id for l in parse_listing_page(html)] == ["1"]


def test_parser_falls_back_to_json_ld():
    out = parse_listing_page(json_ld_page())
    assert len(out) == 1 and out[0].id == "7HR7sH" and out[0].price == 15100


# --- robots --------------------------------------------------------------
def test_robots_wildcards():
    r = RobotsRules(AUTOVIT_ROBOTS)
    assert r.can_fetch(UA, "https://www.autovit.ro/autoturisme/dacia/logan")
    assert r.can_fetch(UA, "https://www.autovit.ro/autoturisme/dacia/logan?page=2")
    assert not r.can_fetch(UA, "https://www.autovit.ro/autoturisme?search[filter_float_price:to]=5000")
    assert not r.can_fetch(UA, "https://www.autovit.ro/x?search[order]=created_at:desc")
    assert not r.can_fetch(UA, "https://www.autovit.ro/api/v1/x")
    assert not r.can_fetch("trovitBot/2.0", "https://www.autovit.ro/")


def test_page_url():
    assert page_url("https://www.autovit.ro/a/b", 1) == "https://www.autovit.ro/a/b"
    assert page_url("https://www.autovit.ro/a/b", 3) == "https://www.autovit.ro/a/b?page=3"


# --- alerte --------------------------------------------------------------
def _run(conn, cfg, listings, ts):
    run_id = storage.start_run(conn, ts)
    n = process_listings(conn, cfg, cfg.searches[0], listings, run_id, ts)
    conn.commit()
    return n


def test_price_drop_and_target_alerts(cfg, conn):
    from carwatch.parser import Listing
    base = Listing(id="A", title="Logan", url="https://www.autovit.ro/a", price=6500, currency="EUR", year=2018)
    assert _run(conn, cfg, [base], "2026-12-01T00:00:00") == 0
    # 6500 -> 5900: -9.2% și sub ținta de 6000 => 2 alerte
    from dataclasses import replace
    assert _run(conn, cfg, [replace(base, price=5900)], "2026-12-01T06:00:00") == 2
    # același preț din nou => nicio alertă duplicat
    assert _run(conn, cfg, [replace(base, price=5900)], "2026-12-01T12:00:00") == 0
    # scădere mică (5870: -0.5%, -30 EUR) => sub ambele praguri
    assert _run(conn, cfg, [replace(base, price=5870)], "2026-12-01T18:00:00") == 0
    kinds = {r["kind"] for r in conn.execute("SELECT kind FROM alerts")}
    assert kinds == {"price_drop", "below_target"}


def test_good_deal_uses_median(cfg, conn):
    from carwatch.parser import Listing
    peers = [Listing(id=f"P{i}", title="Logan", url="https://www.autovit.ro/p", price=p,
                     currency="EUR", year=2018) for i, p in enumerate([9500, 10000, 10200, 10500, 11000, 99999])]
    _run(conn, cfg, peers, "2026-12-01T00:00:00")
    cheap = Listing(id="C", title="Logan", url="https://www.autovit.ro/c", price=8000, currency="EUR", year=2019)
    _run(conn, cfg, peers + [cheap], "2026-12-01T06:00:00")
    deal = conn.execute("SELECT * FROM alerts WHERE kind='good_deal'").fetchone()
    assert deal is not None and deal["listing_id"] == "C"  # mediana 10350, nu media umflată de 99999


def test_sql_injection_title_is_just_text(cfg, conn):
    from carwatch.parser import Listing
    evil = Listing(id="X", title="'); DROP TABLE listings;--", url="https://www.autovit.ro/x",
                   price=5000, currency="EUR")
    _run(conn, cfg, [evil], "2026-12-01T00:00:00")
    assert conn.execute("SELECT title FROM listings").fetchone()[0].startswith("');")


# --- simulare + raport ---------------------------------------------------
def test_seed_is_deterministic_and_flagged(cfg, conn, tmp_path):
    start = datetime(2026, 11, 20, tzinfo=timezone.utc)
    end = datetime(2026, 12, 1, 10, tzinfo=timezone.utc)
    stats = seed_fake_history(conn, cfg, start, end, seed=7)
    assert stats["runs"] == 46  # 11 zile × 4 + 2 rulări pe 1 dec
    assert conn.execute("SELECT COUNT(*) FROM listings WHERE is_simulated=0").fetchone()[0] == 0
    assert stats["alerts"] > 0
    other = storage.connect(":memory:")
    assert seed_fake_history(other, cfg, start, end, seed=7) == stats
    text = build_report(conn, tmp_path / "r.md", "2026-12-11")
    assert "🧪" in text and "Alerte" in text


# --- fetcher (fără rețea reală) -----------------------------------------
class FakeResp:
    def __init__(self, status, body=b"", headers=None):
        import io
        self.status_code, self.headers, self.encoding = status, headers or {}, "utf-8"
        self.raw = io.BytesIO(body)
        self.raw.read = (lambda n, decode_content=True, _b=self.raw: io.BytesIO.read(_b, n))

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)

    def close(self):
        pass


class FakeSession:
    def __init__(self, routes):
        self.routes, self.headers, self.calls = routes, {}, []

    def get(self, url, timeout, stream):
        self.calls.append(url)
        r = self.routes[url]
        return r.pop(0) if isinstance(r, list) else r


def _fetcher(routes):
    sleeps = []
    f = PoliteFetcher(UA, session=FakeSession(routes), sleep=sleeps.append, clock=lambda: 0.0)
    return f, sleeps


def test_fetcher_respects_robots_and_caches():
    base = "https://www.autovit.ro"
    f, sleeps = _fetcher({base + "/robots.txt": FakeResp(200, AUTOVIT_ROBOTS.encode()),
                          base + "/a": FakeResp(200, b"<html>ok</html>")})
    assert f.get(base + "/a") == "<html>ok</html>"
    assert f.get(base + "/a") == "<html>ok</html>"       # din cache
    assert f.session.calls.count(base + "/a") == 1
    assert all(s >= 1.0 for s in sleeps)                   # pauză între cereri
    with pytest.raises(DisallowedError):
        f.get(base + "/x?a_price_b=1")


def test_fetcher_retries_429_then_stops_on_403():
    base = "https://www.autovit.ro"
    f, sleeps = _fetcher({base + "/robots.txt": FakeResp(404),
                          base + "/a": [FakeResp(429, headers={"Retry-After": "7"}), FakeResp(200, b"ok")],
                          base + "/b": FakeResp(403)})
    assert f.get(base + "/a") == "ok"
    assert 7.0 in sleeps
    with pytest.raises(BlockedError):
        f.get(base + "/b")
