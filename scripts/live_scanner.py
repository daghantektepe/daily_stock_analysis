#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Live rule-based crypto scanner (paper execution only).

Windows: use .venv\\Scripts\\python.exe instead of python.

    python scripts/live_scanner.py run              # loop (WebSocket quotes, REST fallback); Ctrl+C to stop
    python scripts/live_scanner.py run --no-stream  # REST polling only
    python scripts/live_scanner.py once             # one cycle, print the decision table
    python scripts/live_scanner.py status           # read-only summary of the paper book
    python scripts/live_scanner.py reset --yes      # archive the paper book and start fresh

Trades only the validated daily trend-ensemble rule on CRYPTO_TREND_ASSETS
(default BTC, ETH) with simulated fills at the live bid/ask plus fees. Never
sends an order to Binance or any broker. State: data/live_scanner/.
"""

from __future__ import annotations

import argparse
import logging
import signal
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def _build(stream: bool):
    from src.services.live_scanner import LiveScanner, ScannerSettings
    from src.services.live_scanner_feed import BinanceMarketFeed, BinanceQuoteStream

    settings = ScannerSettings.from_config()
    quote_stream = None
    if stream:
        quote_stream = BinanceQuoteStream(settings.all_assets)
        if not quote_stream.start():
            print(f"[Bilgi] {quote_stream.last_error}")
            quote_stream = None
    feed = BinanceMarketFeed(stream=quote_stream)
    return LiveScanner(feed, settings), feed, quote_stream


def _print_table(snap: dict) -> None:
    c = snap.get("counts") or {}
    print(
        f"[{snap.get('last_cycle_at')}] TARANDI {c.get('scanned', 0)} → FİLTREDEN GEÇTİ {c.get('passed', 0)} → "
        f"BOYUTLANDI {c.get('sized', 0)} → SANAL İŞLEM {c.get('executed', 0)} | GÖZLEM {c.get('observed', 0)}"
    )
    for row in snap.get("rows") or []:
        price = row.get("price")
        weight = row.get("trend_weight")
        print(
            f"  {row['asset']:<9} {price if price is not None else '—':>14} "
            f"fark {row.get('spread_bps') if row.get('spread_bps') is not None else '—':>6} bps  "
            f"trend {f'{weight:.0%}' if weight is not None else '—':>4}  {row['decision']:<7} {row['reason']}"
        )
    bench = snap.get("benchmark_return_pct")
    print(
        f"  Özsermaye {snap.get('equity'):,.2f} USDT ({snap.get('return_pct'):+.2f}%) · BTC al-tut "
        f"{f'{bench:+.2f}%' if bench is not None else '—'} · işlem {snap.get('trade_count')} · "
        f"kayıp sigortası {'AÇIK' if snap.get('kill_switch') else 'kapalı'} · mod: SANAL"
    )


def cmd_once(args) -> int:
    scanner, _, stream = _build(stream=False)
    snap = scanner.run_once()
    _print_table(snap)
    return 0


def cmd_run(args) -> int:
    from src.services.live_scanner import ScannerBusyError

    scanner, feed, stream = _build(stream=not args.no_stream)
    interval = int(args.interval or scanner.settings.interval_seconds)
    stop = {"flag": False}

    def _stop(*_a):
        stop["flag"] = True

    signal.signal(signal.SIGINT, _stop)
    print(f"Canlı tarayıcı başladı (her {interval} sn, mod: SANAL). Durdurmak için Ctrl+C.")
    if stream is not None:
        time.sleep(3)  # let the first WebSocket quotes arrive
    cycles = 0
    while not stop["flag"]:
        started = time.time()
        try:
            snap = scanner.run_once()
            status = feed.stream_status()
            print(f"--- veri: {status.get('transport')}")
            _print_table(snap)
        except ScannerBusyError as exc:
            print(f"[Atlandı] {exc}")
        except Exception as exc:  # noqa: BLE001 - keep the loop alive
            print(f"[Hata] {exc}")
        cycles += 1
        if args.cycles and cycles >= args.cycles:
            break
        while not stop["flag"] and time.time() - started < interval:
            time.sleep(0.5)
    if stream is not None:
        stream.stop()
    print("Tarayıcı durdu.")
    return 0


def cmd_status(_args) -> int:
    from src.services.live_scanner import LiveScanner, ScannerSettings

    snap = LiveScanner(feed=None, settings=ScannerSettings.from_config()).snapshot(event_limit=10)  # type: ignore[arg-type]
    if not snap.get("ok"):
        print(snap.get("message"))
        return 0
    _print_table(snap)
    for event in snap.get("events") or []:
        print(f"  {event['ts']} [{event['kind']}] {event['message']}")
    return 0


def cmd_reset(args) -> int:
    from src.services.live_scanner import ScannerStore

    if not args.yes:
        answer = input("Sanal tarayıcı defteri arşivlenip sıfırdan başlatılacak. Devam? [e/H] ").strip().lower()
        if answer not in ("e", "evet", "y", "yes"):
            print("İptal edildi.")
            return 1
    archived = ScannerStore().archive_state()
    print(f"Arşivlendi: {archived}" if archived else "Arşivlenecek defter yok.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Live rule-based crypto scanner (paper only)")
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="scan in a loop")
    run.add_argument("--interval", type=int, default=0, help="seconds between cycles (default LIVE_SCANNER_INTERVAL_SECONDS)")
    run.add_argument("--no-stream", action="store_true", help="REST polling only, no WebSocket")
    run.add_argument("--cycles", type=int, default=0, help="stop after N cycles (0 = forever)")
    sub.add_parser("once", help="run one cycle")
    sub.add_parser("status", help="read-only summary")
    reset = sub.add_parser("reset", help="archive the paper book")
    reset.add_argument("--yes", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(levelname)s %(message)s")
    return {"run": cmd_run, "once": cmd_once, "status": cmd_status, "reset": cmd_reset}[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
