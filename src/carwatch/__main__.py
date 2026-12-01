"""Punctul de intrare: `python -m carwatch <comandă>`.

Comenzi:
  run          o rulare reală (asta pornește GitHub Actions la ~6 ore)
  seed-fake    generează istoricul fictiv 20 nov – 1 dec
  report       regenerează doar reports/ALERTS.md

Coduri de ieșire (Actions le folosește ca să coloreze job-ul):
  0 = ok sau „după data limită, nu mai fac nimic”
  1 = eroare / parțial      2 = blocat de site (401/402/403)
"""

from __future__ import annotations

import argparse
import logging
import sys
from datetime import date, datetime, timezone

from . import report, simulate, storage
from .config import load_config
from .fetcher import PoliteFetcher
from .pipeline import run_once

DEFAULT_DB = "data/carwatch.db"
DEFAULT_REPORT = "reports/ALERTS.md"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="carwatch", description="Car Market Watch")
    p.add_argument("--config", default="config.toml")
    p.add_argument("--db", default=DEFAULT_DB)
    p.add_argument("--report", default=DEFAULT_REPORT)
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("run", help="o rulare reală de scraping")
    s = sub.add_parser("seed-fake", help="istoric simulat")
    s.add_argument("--start", default="2026-11-20")
    s.add_argument("--end", default=None, help="implicit: acum (UTC)")
    s.add_argument("--seed", type=int, default=42)
    s.add_argument("--reset", action="store_true", help="șterge întâi datele simulate existente")
    sub.add_parser("report", help="regenerează raportul")

    args = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    cfg = load_config(args.config)
    conn = storage.connect(args.db)

    try:
        if args.cmd == "run":
            today = datetime.now(timezone.utc).date()
            if today > cfg.bot.run_until:
                print(f"Azi ({today}) e după run_until ({cfg.bot.run_until}). Nu scrapez.")
                return 0
            fetcher = PoliteFetcher(cfg.bot.user_agent, cfg.bot.min_delay_seconds,
                                    cfg.bot.jitter_seconds, cfg.bot.max_retries)
            status, n_alerts = run_once(conn, cfg, fetcher)
            report.build_report(conn, args.report, cfg.bot.run_until.isoformat())
            print(f"Rulare: {status}, {fetcher.requests_made} cereri HTTP, {n_alerts} alerte noi.")
            return {"ok": 0, "blocked": 2}.get(status, 1)

        if args.cmd == "seed-fake":
            if args.reset:
                simulate.reset_simulated(conn)
            start = datetime.combine(date.fromisoformat(args.start), datetime.min.time(), timezone.utc)
            end = (datetime.fromisoformat(args.end).replace(tzinfo=timezone.utc)
                   if args.end else datetime.now(timezone.utc))
            stats = simulate.seed_fake_history(conn, cfg, start, end, seed=args.seed)
            report.build_report(conn, args.report, cfg.bot.run_until.isoformat())
            print(f"Simulat: {stats['runs']} rulări, {stats['alerts']} alerte.")
            return 0

        report.build_report(conn, args.report, cfg.bot.run_until.isoformat())
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main())
