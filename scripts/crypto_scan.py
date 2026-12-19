#!/usr/bin/env python
"""Crypto 5-pillar scan, run by the Automation Center.

    python scripts/crypto_scan.py close   # after the 00:00 UTC daily close: score 100+ coins on closed
                                           # bars and store the day's decisions (no message)
    python scripts/crypto_scan.py watch   # during the day: the first run sends the day's decisions,
                                           # later runs only critical changes since the close
    --dry-run                              # store nothing, send nothing, print the messages

Daily-bar signals change only when a daily candle closes, so the decisions of record come
from the close; intraday runs re-price them and warn, they do not replace them.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

STATE_PATH = REPO_ROOT / "data" / "crypto_scan_state.json"


def _service():
    from src.config import get_config
    from src.services.crypto_signal_service import CryptoSignalService

    return CryptoSignalService(db_path=getattr(get_config(), "database_path", "./data/stock_analysis.db"))


def _send(text: str, dry_run: bool) -> bool:
    if dry_run:
        print(text, end="\n\n")
        return True
    from src.notification import NotificationService

    return NotificationService().send(text)


def _load_state(today: str) -> dict:
    try:
        state = json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        state = {}
    return state if state.get("date") == today else {"date": today, "digest_sent": False, "alerted": []}


def _save_state(state: dict, dry_run: bool) -> None:
    if not dry_run:
        STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
        STATE_PATH.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")


def cmd_close(args) -> int:
    svc = _service()
    report = svc.scan_universe(limit=100, save_to_db=not args.dry_run)
    print(f"Kapanış taraması {report.scan_date}: {len(report.assets)} coin kapanmış mumla puanlandı")
    if args.dry_run:
        print(svc.format_overview_report(report))
    return 0 if report.assets else 1


def cmd_watch(args) -> int:
    from src.services.crypto_signal_service import format_intraday_alert, intraday_changes

    svc = _service()
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    state = _load_state(today)
    record = svc.load_saved_scan(scan_date=today)
    if record is None:  # the close scan was missed (PC off, job off): today's record is made now
        record = current = svc.scan_universe(limit=100, save_to_db=not args.dry_run)
    else:
        current = svc.scan_universe(limit=100, save_to_db=False)
    if not record.assets:
        print("Tarama boş döndü; bir sonraki saatte yeniden denenecek")
        return 1

    if not state["digest_sent"]:
        header = (
            f"🕒 Günün kripto kararları ({record.scan_date}) — son günlük mum 00:00 UTC'de (TR 03:00) kapandı. "
            "Yeni kapanışa kadar geçerli; gün içinde yalnız kritik değişiklik bildirilir.\n\n"
        )
        if not _send(header + svc.format_overview_report(record), args.dry_run):
            return 1
        state["digest_sent"] = True
        _save_state(state, args.dry_run)

    changes = [(key, line) for key, line in intraday_changes(record, current) if key not in state["alerted"]]
    if changes:
        if not _send(format_intraday_alert(changes, current.scanned_at), args.dry_run):
            return 1
        state["alerted"] += [key for key, _ in changes]
        _save_state(state, args.dry_run)
    print(f"Gün içi kontrol {current.scanned_at}: {len(changes)} yeni kritik değişiklik")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Kripto 5 sütunlu tarama (kapanış kaydı ve gün içi kontrol)")
    parser.add_argument("command", choices=("close", "watch"))
    parser.add_argument("--dry-run", action="store_true", help="kaydetme ve gönderme; mesajları ekrana yaz")
    args = parser.parse_args()
    return cmd_close(args) if args.command == "close" else cmd_watch(args)


if __name__ == "__main__":
    raise SystemExit(main())
