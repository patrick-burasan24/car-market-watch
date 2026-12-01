"""Generează reports/ALERTS.md: raportul pe care îl citești direct pe GitHub.

GitHub randează Markdown automat, deci nu ne trebuie server sau notificări.
Deschizi repo-ul și vezi ultimele alerte, starea botului și statistici.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from statistics import median

KIND_LABEL = {"price_drop": "📉 Scădere preț", "below_target": "🎯 Sub țintă", "good_deal": "💎 Ofertă bună"}
STATUS_LABEL = {"ok": "✅ ok", "partial": "⚠️ parțial", "blocked": "⛔ blocat", "error": "❌ eroare",
                "running": "⏳ în curs"}


def _md(text) -> str:
    """Escapare minimă: un titlu de anunț cu `|` sau `[` ne-ar strica tabelul/link-urile."""
    s = "" if text is None else str(text)
    for ch in "\\|[]<>*_`":
        s = s.replace(ch, "\\" + ch)
    return s.replace("\n", " ")


def _n(value) -> str:
    return f"{int(value):,}".replace(",", ".")


def _short(ts: str) -> str:
    return ts[:16].replace("T", " ") if ts else "-"


def build_report(conn, path: str | Path, run_until: str) -> str:
    lines = ["# 🚗 Car Market Watch: raport de prețuri", ""]
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    lines += [f"_Generat automat: {now}. Botul rulează la ~6 ore până pe {run_until}._", ""]
    lines += ["> Rândurile marcate cu 🧪 sunt **date simulate** (20 nov–1 dec), generate ca "
              "demo. Restul sunt observații reale de pe Autovit.ro.", ""]

    # --- ultimele rulări -------------------------------------------------
    runs = conn.execute("SELECT * FROM runs ORDER BY id DESC LIMIT 8").fetchall()
    lines += ["## Ultimele rulări", "", "| Pornită (UTC) | Stare | Pagini | Anunțuri | Notă |",
              "|---|---|---:|---:|---|"]
    for r in runs:
        sim = "🧪 " if r["is_simulated"] else ""
        lines.append(f"| {sim}{_short(r['started_at'])} | {STATUS_LABEL.get(r['status'], r['status'])} "
                     f"| {r['pages_fetched']} | {r['listings_seen']} | {_md(r['note'] or '')} |")
    lines.append("")

    # --- piața pe căutări --------------------------------------------------
    lines += ["## Piața pe scurt (ultima observație a fiecărui anunț, EUR)", "",
              "| Căutare | Anunțuri urmărite | Min | Mediană | Max |", "|---|---:|---:|---:|---:|"]
    searches = [r["search"] for r in conn.execute("SELECT DISTINCT search FROM listings ORDER BY search")]
    for s in searches:
        prices = [r["price"] for r in conn.execute(
            """SELECT o.price FROM observations o JOIN listings l ON l.id=o.listing_id
               WHERE l.search=? AND o.currency='EUR'
                 AND o.run_id=(SELECT MAX(run_id) FROM observations WHERE listing_id=l.id)""", (s,))]
        if prices:
            lines.append(f"| {_md(s)} | {len(prices)} | {_n(min(prices))} | {_n(median(prices))} "
                         f"| {_n(max(prices))} |")
    lines.append("")

    # --- alerte -----------------------------------------------------------
    rows = conn.execute(
        """SELECT a.*, l.url, l.search FROM alerts a JOIN listings l ON l.id=a.listing_id
           ORDER BY a.created_at DESC, a.id DESC LIMIT 60""").fetchall()
    total = conn.execute("SELECT COUNT(*) FROM alerts").fetchone()[0]
    lines += [f"## Alerte (ultimele {len(rows)} din {total})", "",
              "| Când (UTC) | Tip | Căutare | Detalii | Link |", "|---|---|---|---|---|"]
    for a in rows:
        sim = "🧪 " if a["is_simulated"] else ""
        link = "simulat" if a["is_simulated"] else f"[anunț]({a['url']})"
        lines.append(f"| {sim}{_short(a['created_at'])} | {KIND_LABEL.get(a['kind'], a['kind'])} "
                     f"| {_md(a['search'])} | {_md(a['message'])} | {link} |")
    lines.append("")

    text = "\n".join(lines)
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(text, encoding="utf-8")
    return text
