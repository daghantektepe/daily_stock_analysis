# -*- coding: utf-8 -*-
"""Hourly random-minute Midas portfolio sync (via Private Gist) + Telegram digest."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path
from typing import Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.config import get_config, setup_env
from src.services.automation_service import AutomationService, _latest_and_next_jitter_slot, _resolve_jitter_config, JOBS
from src.services.midas_gist_bridge import format_hourly_portfolio_update, sync_midas_from_gist
from src.services.midas_portfolio_service import MidasPortfolioService
from src.services.portfolio_service import PortfolioService

logger = logging.getLogger(__name__)


def _next_slot_label(auto_svc: AutomationService) -> Optional[str]:
    spec = JOBS.get("midas_portfolio_watch")
    if spec is None:
        return None
    try:
        from datetime import datetime

        now = datetime.now()
        start_h, end_h, weekdays_only = _resolve_jitter_config(spec)
        slots = auto_svc.get_today_jitter_slots("midas_portfolio_watch", now=now)
        parsed = {int(s.split(":")[0]): int(s.split(":")[1]) for s in slots}
        _, nxt = _latest_and_next_jitter_slot(now, parsed, weekdays_only=weekdays_only)
        return nxt.strftime("%H:%M") if nxt else f"sonraki iş günü {start_h:02d}:xx"
    except Exception:
        return None


def main(argv: Optional[Sequence[str]] = None) -> int:
    setup_env()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")

    parser = argparse.ArgumentParser(description="Midas Gist senkronizasyonu ve saatlik portföy bildirimi")
    sub = parser.add_subparsers(dest="cmd")

    p_run = sub.add_parser("run", help="Gist'ten portföyü eşitle ve Telegram'a saatlik özet gönder")
    p_run.add_argument("--no-notify", action="store_true", help="Telegram gönderimini atla (kuru test)")
    p_run.add_argument("--force-sync", action="store_true", help="ETag önbelleğini yoksayarak Gist'ten zorla çek")

    sub.add_parser("sync", help="Yalnızca özel GitHub Gist'ten portföyü eşitle")
    sub.add_parser("schedule", help="Bugünün rastgele küsuratlı bildirim saatlerini yazdır")

    args = parser.parse_args(list(argv) if argv is not None else None)
    cmd = args.cmd or "run"

    cfg = get_config()
    db_path = getattr(cfg, "database_path", "./data/stock_analysis.db")
    auto_svc = AutomationService(root=REPO_ROOT)

    if cmd == "schedule":
        slots = auto_svc.get_today_jitter_slots("midas_portfolio_watch")
        print("Bugünkü rastgele Midas portföy bildirim saatleri:", ", ".join(slots))
        print("Durum:", auto_svc.next_run_text("midas_portfolio_watch"))
        return 0

    try:
        sync_res = sync_midas_from_gist(db_path=db_path, force=(cmd == "sync" or getattr(args, "force_sync", False)))
        logger.info(
            "[MidasWatch] Gist senkron sonucu: status=%s updated=%s removed=%s",
            sync_res.get("status"),
            sync_res.get("updated", 0),
            sync_res.get("removed", 0),
        )
    except Exception as exc:
        logger.warning("[MidasWatch] Gist senkronizasyonu başarısız (mevcut DB korunuyor): %s", exc)
        sync_res = {"status": "error", "error": str(exc)}

    if cmd == "sync":
        print(sync_res)
        return 0 if sync_res.get("status") != "error" else 1

    # Portfolio totals only read cached rates, so keep them fresh here (also while the portfolio is empty).
    try:
        logger.info("[MidasWatch] Kur yenileme: %s", PortfolioService().refresh_fx_rates())
    except Exception as exc:
        logger.warning("[MidasWatch] Kur yenileme başarısız (son kayıtlı kur kullanılacak): %s", exc)

    portfolio_svc = MidasPortfolioService(db_path=db_path)
    msg = format_hourly_portfolio_update(
        portfolio_svc,
        next_slot_text=_next_slot_label(auto_svc),
    )
    if not msg:
        logger.info("[MidasWatch] Portföy boş, saatlik Telegram bildirimi atlandı.")
        return 0

    if getattr(args, "no_notify", False):
        print(msg)
        return 0

    from src.notification import NotificationService

    notifier = NotificationService()
    sent = notifier.send_to_telegram(msg)
    logger.info("[MidasWatch] Telegram saatlik özet gönderildi=%s (%d karakter)", sent, len(msg))
    return 0 if sent else 1


if __name__ == "__main__":
    raise SystemExit(main())
