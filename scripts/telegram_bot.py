#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Interactive Telegram long-polling bot for Daily Stock Analysis.

Runs outbound getUpdates long-polling (no public webhook/port required),
enforces strict TELEGRAM_CHAT_ID allowlist authorization, registers the
Telegram '/' command menu, and handles both slash commands and inline buttons.
"""

from __future__ import annotations

import logging
import os
import signal
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

import requests

# Ensure repo root is importable when invoked as `python scripts/telegram_bot.py`
REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.config import get_config  # noqa: E402
from src.services.telegram_report_service import (  # noqa: E402
    TelegramReportService,
    chunk_telegram_text,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-7s | telegram_bot | %(message)s",
)
logger = logging.getLogger("telegram_bot")

BOT_COMMANDS = [
    {"command": "rapor", "description": "Günlük özet rapor (/rapor [tarih])"},
    {"command": "borsa", "description": "Borsa bazlı toplu analiz (/borsa bist|abd|eu [tarih])"},
    {"command": "sinyaller", "description": "Toplu AL/SAT/İZLE sinyalleri"},
    {"command": "al", "description": "AL sinyalleri (/al [tarih] [borsa])"},
    {"command": "sat", "description": "SAT/AZALT sinyalleri (/sat [tarih] [borsa])"},
    {"command": "izle", "description": "İZLE/TUT sinyalleri (/izle [tarih] [borsa])"},
    {"command": "hisse", "description": "Tek hisse detayı (/hisse THYAO [tarih])"},
    {"command": "tarihler", "description": "Rapor bulunan son tarihler"},
    {"command": "durum", "description": "Sunucu, 120G ileri sınav ve kripto durumu"},
    {"command": "yardim", "description": "Komut menüsü ve butonlar"},
]


class TelegramBotRunner:
    """Lightweight long-polling Telegram bot locked to allowed chat IDs."""

    def __init__(
        self,
        bot_token: str,
        allowed_chat_ids: Set[str],
        report_service: TelegramReportService,
        *,
        poll_timeout: int = 25,
    ):
        self.bot_token = bot_token
        self.allowed_chat_ids = {str(cid).strip() for cid in allowed_chat_ids if str(cid).strip()}
        self.report_service = report_service
        self.poll_timeout = max(5, int(poll_timeout))
        self.api_base = f"https://api.telegram.org/bot{bot_token}"
        self.session = requests.Session()
        self._stop = False
        self._offset: Optional[int] = None

    def stop(self) -> None:
        self._stop = True

    def is_authorized(self, chat_id: Any) -> bool:
        if not self.allowed_chat_ids:
            return False
        return str(chat_id).strip() in self.allowed_chat_ids

    def register_menu(self) -> bool:
        try:
            resp = self.session.post(
                f"{self.api_base}/setMyCommands",
                json={"commands": BOT_COMMANDS},
                timeout=15,
            )
            ok = resp.status_code == 200 and bool(resp.json().get("ok"))
            if ok:
                logger.info("Telegram bot komut menüsü kaydedildi (%s komut)", len(BOT_COMMANDS))
            else:
                logger.warning("setMyCommands başarısız: HTTP %s %s", resp.status_code, resp.text[:160])
            return ok
        except Exception as exc:
            logger.warning("setMyCommands hatası: %s", exc)
            return False

    def send_text(
        self,
        chat_id: str,
        text: str,
        *,
        inline_keyboard: Optional[List[List[Dict[str, str]]]] = None,
    ) -> bool:
        chunks = chunk_telegram_text(text, max_chars=3900)
        if not chunks:
            return False
        all_ok = True
        for idx, chunk in enumerate(chunks):
            payload: Dict[str, Any] = {
                "chat_id": str(chat_id),
                "text": chunk,
                "disable_web_page_preview": True,
            }
            if inline_keyboard and idx == len(chunks) - 1:
                payload["reply_markup"] = {"inline_keyboard": inline_keyboard}
            try:
                resp = self.session.post(
                    f"{self.api_base}/sendMessage",
                    json=payload,
                    timeout=15,
                )
                if resp.status_code != 200 or not resp.json().get("ok"):
                    logger.warning("sendMessage hatası: HTTP %s %s", resp.status_code, resp.text[:200])
                    all_ok = False
            except Exception as exc:
                logger.warning("sendMessage istisnası: %s", exc)
                all_ok = False
        return all_ok

    def answer_callback(self, callback_query_id: str) -> None:
        try:
            self.session.post(
                f"{self.api_base}/answerCallbackQuery",
                json={"callback_query_id": callback_query_id},
                timeout=10,
            )
        except Exception:
            pass

    def handle_update(self, update: Dict[str, Any]) -> None:
        if "callback_query" in update:
            cb = update["callback_query"] or {}
            cb_id = cb.get("id")
            if cb_id:
                self.answer_callback(str(cb_id))
            msg = cb.get("message") or {}
            chat_id = (msg.get("chat") or {}).get("id")
            data = (cb.get("data") or "").strip()
            if not chat_id or not data:
                return
            if not self.is_authorized(chat_id):
                logger.warning("Yetkisiz callback_query reddedildi: chat_id=%s", chat_id)
                return
            reply_text, kb = self.report_service.handle_command(data)
            self.send_text(str(chat_id), reply_text, inline_keyboard=kb)
            return

        msg = update.get("message") or update.get("edited_message")
        if not msg:
            return
        chat_id = (msg.get("chat") or {}).get("id")
        text = (msg.get("text") or "").strip()
        if not chat_id or not text:
            return
        if not self.is_authorized(chat_id):
            logger.warning("Yetkisiz mesaj reddedildi: chat_id=%s", chat_id)
            return

        logger.info("Komut alındı (chat=%s): %s", chat_id, text[:80])
        reply_text, kb = self.report_service.handle_command(text)
        self.send_text(str(chat_id), reply_text, inline_keyboard=kb)

    def poll_once(self) -> int:
        params: Dict[str, Any] = {
            "timeout": self.poll_timeout,
            "allowed_updates": ["message", "callback_query"],
        }
        if self._offset is not None:
            params["offset"] = self._offset
        resp = self.session.get(
            f"{self.api_base}/getUpdates",
            params=params,
            timeout=self.poll_timeout + 10,
        )
        if resp.status_code != 200:
            logger.warning("getUpdates HTTP %s: %s", resp.status_code, resp.text[:200])
            return 0
        payload = resp.json()
        if not payload.get("ok"):
            logger.warning("getUpdates ok=false: %s", str(payload)[:200])
            return 0
        updates = payload.get("result") or []
        for upd in updates:
            uid = upd.get("update_id")
            if uid is not None:
                self._offset = int(uid) + 1
            try:
                self.handle_update(upd)
            except Exception as exc:
                logger.exception("Update işleme hatası (update_id=%s): %s", uid, exc)
        return len(updates)

    def run_forever(self) -> None:
        self.register_menu()
        logger.info(
            "Telegram bot dinlemeye başladı (izinli chat sayısı: %s)",
            len(self.allowed_chat_ids),
        )
        backoff = 2
        while not self._stop:
            try:
                self.poll_once()
                backoff = 2
            except requests.exceptions.Timeout:
                continue
            except Exception as exc:
                logger.warning("Polling hatası (%s sn sonra tekrar): %s", backoff, exc)
                time.sleep(backoff)
                backoff = min(backoff * 2, 30)
        logger.info("Telegram bot durduruldu.")


def _collect_allowed_chats(cfg: Any) -> Set[str]:
    chats: Set[str] = set()
    primary = getattr(cfg, "telegram_chat_id", None) or os.getenv("TELEGRAM_CHAT_ID", "")
    if primary:
        chats.add(str(primary).strip())
    extra = os.getenv("TELEGRAM_ALLOWED_CHAT_IDS", "")
    for item in extra.split(","):
        if item.strip():
            chats.add(item.strip())
    return chats


def main() -> int:
    cfg = get_config()
    token = getattr(cfg, "telegram_bot_token", None) or os.getenv("TELEGRAM_BOT_TOKEN", "")
    if not token:
        logger.error("TELEGRAM_BOT_TOKEN tanımlı değil, çıkılıyor.")
        return 1
    allowed = _collect_allowed_chats(cfg)
    if not allowed:
        logger.error("TELEGRAM_CHAT_ID tanımlı değil, güvenlik nedeniyle çıkılıyor.")
        return 1

    db_path = getattr(cfg, "database_path", None) or os.getenv("DATABASE_PATH", "./data/stock_analysis.db")
    tavily_budget_file = getattr(cfg, "tavily_budget_file", "./data/tavily_budget.json")
    api_port = getattr(cfg, "webui_port", None) or os.getenv("WEBUI_PORT", "8000")
    svc = TelegramReportService(
        db_path=db_path,
        tavily_budget_file=tavily_budget_file,
        api_base_url=f"http://127.0.0.1:{api_port}",
    )
    runner = TelegramBotRunner(token, allowed, svc)

    def _on_signal(_signum, _frame):
        runner.stop()

    signal.signal(signal.SIGTERM, _on_signal)
    signal.signal(signal.SIGINT, _on_signal)
    runner.run_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
