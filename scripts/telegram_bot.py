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
import math
import os
import re
import secrets
import signal
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, List, Optional, Set, Tuple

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
    {"command": "aldim", "description": "Alış bildir (butonlarla veya /aldim THYAO 50 312,50)"},
    {"command": "sattim", "description": "Satış bildir (butonlarla veya /sattim THYAO 50 312,50)"},
    {"command": "rapor", "description": "Günlük özet rapor (/rapor [tarih])"},
    {"command": "borsa", "description": "Borsa bazlı toplu analiz (/borsa bist|abd|eu [tarih])"},
    {"command": "sinyaller", "description": "Toplu AL/SAT/İZLE sinyalleri"},
    {"command": "al", "description": "AL sinyalleri (/al [tarih] [borsa])"},
    {"command": "tut", "description": "Portföyde TUT pozisyonları & iz süren stoplar"},
    {"command": "sat", "description": "SAT/AZALT sinyalleri (/sat [tarih] [borsa])"},
    {"command": "izle", "description": "Portföy dışı İZLE sinyalleri (/izle [tarih] [borsa])"},
    {"command": "portfoy", "description": "Midas portföyüm & aksiyon danışmanı"},
    {"command": "qvm", "description": "QVM (Kalite+Değer+Momentum) sıralaması"},
    {"command": "kripto", "description": "100+ kripto tarayıcı, sinyaller ve derin coin analizi"},
    {"command": "hisse", "description": "Tek hisse detayı (/hisse THYAO [tarih])"},
    {"command": "karne", "description": "Sinyal karnesi: öneriler endekse göre işe yarıyor mu?"},
    {"command": "tarihler", "description": "Rapor bulunan son tarihler"},
    {"command": "durum", "description": "Sunucu, 120G ileri sınav ve kripto durumu"},
    {"command": "yardim", "description": "Komut menüsü ve butonlar"},
]

# Always-visible buttons under the message box; Telegram sends their label back as plain text.
QUICK_ACTIONS = {
    "🟢 Aldım": "/aldim",
    "🔴 Sattım": "/sattim",
    "💼 Portföyüm": "/portfoy",
    "📊 Son Rapor": "/rapor",
}
QUICK_KEYBOARD = [["🟢 Aldım", "🔴 Sattım"], ["💼 Portföyüm", "📊 Son Rapor"]]


def _plain_num(value: float) -> str:
    """Exact machine-readable number for callback data and button labels."""
    return f"{float(value):.8f}".rstrip("0").rstrip(".")


class TelegramBotRunner:
    """Lightweight long-polling Telegram bot locked to allowed chat IDs."""

    MAX_FILE_BYTES = 15 * 1024 * 1024
    PENDING_TTL_SECONDS = 600

    def __init__(
        self,
        bot_token: str,
        allowed_chat_ids: Set[str],
        report_service: TelegramReportService,
        *,
        midas_service: Optional[Any] = None,
        poll_timeout: int = 25,
    ):
        self.bot_token = bot_token
        self.allowed_chat_ids = {str(cid).strip() for cid in allowed_chat_ids if str(cid).strip()}
        self.report_service = report_service
        self._midas_service = midas_service
        self.poll_timeout = max(5, int(poll_timeout))
        self.api_base = f"https://api.telegram.org/bot{bot_token}"
        self.file_base = f"https://api.telegram.org/file/bot{bot_token}"
        self.session = requests.Session()
        self._stop = False
        self._offset: Optional[int] = None
        self._pending_imports: Dict[str, Dict[str, Any]] = {}
        self._trade_drafts: Dict[str, Dict[str, Any]] = {}

    def _get_midas_service(self):
        if self._midas_service is None:
            from src.services.midas_portfolio_service import MidasPortfolioService

            self._midas_service = MidasPortfolioService(
                db_path=str(self.report_service.db_path),
                report_service=self.report_service,
            )
        return self._midas_service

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
        quick_keyboard: bool = False,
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
            elif quick_keyboard and idx == len(chunks) - 1:
                payload["reply_markup"] = {
                    "keyboard": [[{"text": label} for label in row] for row in QUICK_KEYBOARD],
                    "resize_keyboard": True,
                    "is_persistent": True,
                }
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

    def answer_inline_query(self, inline_query_id: str, results: List[Dict[str, Any]]) -> bool:
        try:
            resp = self.session.post(
                f"{self.api_base}/answerInlineQuery",
                json={
                    "inline_query_id": inline_query_id,
                    "results": results,
                    "cache_time": 10,
                    "is_personal": True,
                },
                timeout=10,
            )
            return resp.status_code == 200 and bool(resp.json().get("ok"))
        except Exception as exc:
            logger.warning("answerInlineQuery istisnası: %s", exc)
            return False

    def _download_telegram_file(self, file_id: str) -> bytes:
        meta_resp = self.session.get(
            f"{self.api_base}/getFile",
            params={"file_id": file_id},
            timeout=15,
        )
        meta_resp.raise_for_status()
        meta_json = meta_resp.json()
        if not meta_json.get("ok"):
            raise RuntimeError("Telegram getFile başarısız")
        result = meta_json.get("result") or {}
        file_size = int(result.get("file_size") or 0)
        if file_size > self.MAX_FILE_BYTES:
            raise ValueError("Dosya 15 MB sınırını aşıyor.")
        file_path = result.get("file_path")
        if not file_path:
            raise RuntimeError("Telegram dosya yolu alınamadı.")
        dl_resp = self.session.get(f"{self.file_base}/{file_path}", timeout=30)
        dl_resp.raise_for_status()
        if len(dl_resp.content) > self.MAX_FILE_BYTES:
            raise ValueError("Dosya 15 MB sınırını aşıyor.")
        return dl_resp.content

    def _prune_pending_imports(self) -> None:
        now = time.time()
        expired = [k for k, v in self._pending_imports.items() if (now - v.get("ts", 0.0)) > self.PENDING_TTL_SECONDS]
        for k in expired:
            self._pending_imports.pop(k, None)

    def _new_pending(self, chat_id: str, kind: str, items: Any) -> str:
        self._prune_pending_imports()
        token = secrets.token_hex(6)
        self._pending_imports[token] = {
            "chat_id": str(chat_id),
            "kind": kind,
            "items": items,
            "ts": time.time(),
        }
        return token

    def _stage_pending_import(self, chat_id: str, kind: str, items: Any, preview_text: str) -> None:
        token = self._new_pending(chat_id, kind, items)
        kb = [
            [
                {"text": "✅ Onayla ve Güncelle", "callback_data": f"midas_confirm:{token}"},
                {"text": "❌ İptal", "callback_data": f"midas_cancel:{token}"},
            ]
        ]
        self.send_text(str(chat_id), preview_text, inline_keyboard=kb)

    def _handle_pending_callback(self, chat_id: str, data: str) -> bool:
        if not data.startswith(("midas_confirm:", "midas_cancel:")):
            return False
        self._prune_pending_imports()
        action, token = data.split(":", 1)
        entry = self._pending_imports.pop(token, None)
        if not entry or str(entry.get("chat_id")) != str(chat_id):
            self.send_text(str(chat_id), "⏳ Bu isteğin süresi dolmuş veya işlem zaten tamamlanmış.")
            return True
        if action == "midas_cancel":
            self.send_text(str(chat_id), "❌ İşlem iptal edildi, portföyünüz değiştirilmedi.")
            return True

        midas_svc = self._get_midas_service()
        kind = entry.get("kind")
        items = entry.get("items")
        if kind == "snapshots":
            res = midas_svc.commit_parsed_snapshots(items)
            self.report_service._record_portfolio_touch(source="telegram_upload")
            msg = (
                f"✅ Midas portföyü ekran görüntüsünden güncellendi "
                f"({res['updated']} hisse işlendi"
                + (f", {res['failed']} hata" if res["failed"] else "")
                + ").\n\n"
                + midas_svc.format_portfolio_report()
            )
            self.send_text(str(chat_id), msg, inline_keyboard=self.report_service.portfolio_menu_keyboard())
        elif kind == "trades":
            res = midas_svc.commit_parsed_trades(items)
            self.report_service._record_portfolio_touch(source="telegram_upload")
            msg = (
                f"✅ Midas PDF ekstresi işlendi "
                f"(eklenen: {res['inserted']}, zaten kayıtlı: {res['skipped']}"
                + (f", atlanan: {res['failed']}" if res["failed"] else "")
                + ").\n\n"
                + midas_svc.format_portfolio_report()
            )
            self.send_text(str(chat_id), msg, inline_keyboard=self.report_service.portfolio_menu_keyboard())
        elif kind == "undo_trade":
            undone = midas_svc.undo_trade(**items)
            if undone:
                self.report_service._record_portfolio_touch(source="telegram_undo")
            self.send_text(
                str(chat_id),
                f"↩️ {items['raw_symbol']} işlemi geri alındı." if undone else "⚠️ Geri alınacak işlem bulunamadı.",
                inline_keyboard=self.report_service.portfolio_menu_keyboard(),
            )
        elif kind == "natural_action":
            act = items
            undo_kb: List[List[Dict[str, str]]] = []
            try:
                if act.kind in ("buy", "sell"):
                    res = midas_svc.record_quick_trade(
                        side=act.kind,
                        raw_symbol=act.symbol,
                        quantity=act.quantity,
                        price=act.price,
                        market_hint=act.market or None,
                    )
                    self.report_service._record_portfolio_touch(source="telegram_natural")
                    icon = "🟢 Alış" if act.kind == "buy" else "🔴 Satış"
                    head = (
                        f"✅ {icon} kaydedildi: {res['symbol']} · "
                        f"{_plain_num(act.quantity)} adet @ {_plain_num(act.price)} {res['currency']}"
                    )
                    undo_token = self._new_pending(
                        chat_id,
                        "undo_trade",
                        {
                            "trade_id": res["trade_id"],
                            "raw_symbol": res["symbol"],
                            "quantity": act.quantity,
                            "market_hint": res["market"],
                        },
                    )
                    undo_kb = [[{"text": "↩️ Bu işlemi geri al", "callback_data": f"midas_confirm:{undo_token}"}]]
                elif act.kind == "sell_all":
                    res = midas_svc.sync_position(
                        raw_symbol=act.symbol,
                        quantity=0.0,
                        avg_cost=0.0,
                        market_hint=act.market or None,
                    )
                    self.report_service._record_portfolio_touch(source="telegram_natural")
                    head = f"🗑️ {res['symbol']} pozisyonu tamamen kapatıldı."
                elif act.kind == "set":
                    res = midas_svc.sync_position(
                        raw_symbol=act.symbol,
                        quantity=act.quantity,
                        avg_cost=act.price,
                        market_hint=act.market or None,
                    )
                    self.report_service._record_portfolio_touch(source="telegram_natural")
                    head = f"✅ Pozisyon eşitlendi: {res['symbol']} → {res['quantity']:g} adet @ {res['avg_cost']:g} {res['currency']}"
                elif act.kind == "cash":
                    state = self.report_service._record_portfolio_touch(
                        cash={act.currency: act.price},
                        source="telegram_natural",
                    ) or {}
                    cash_map = state.get("last_cash") if isinstance(state.get("last_cash"), dict) else {act.currency: act.price}
                    balances = " · ".join(f"{float(v):,.2f} {k}" for k, v in sorted(cash_map.items()))
                    head = f"💵 Nakit bakiyesi güncellendi: {act.price:,.2f} {act.currency}\nKayıtlı Nakit: {balances}"
                else:
                    head = "✅ Güncelleme işlendi."
            except Exception as exc:
                self.send_text(str(chat_id), f"⚠️ İşlem kaydedilemedi: {exc}")
                return True
            self.send_text(
                str(chat_id),
                f"{head}\n\n{midas_svc.format_portfolio_report()}",
                inline_keyboard=undo_kb + self.report_service.portfolio_menu_keyboard(),
            )
        elif kind == "bulk_portfolio":
            parsed = items
            existing_before = midas_svc.get_held_positions()
            updated = 0
            synced_symbols: set[str] = set()
            synced_markets: set[str] = set()
            for snap in parsed.snapshots:
                res = midas_svc.sync_position(
                    raw_symbol=snap.symbol,
                    quantity=snap.quantity,
                    avg_cost=snap.avg_cost,
                    market_hint=snap.market,
                )
                updated += 1
                synced_markets.add(res["market"])
                if snap.quantity > 0:
                    synced_symbols.add(res["symbol"].upper())
            removed = 0
            if parsed.replace_all and parsed.snapshots:
                for existing in existing_before:
                    if existing.market in synced_markets and existing.symbol.upper() not in synced_symbols:
                        midas_svc.sync_position(
                            raw_symbol=existing.symbol,
                            quantity=0.0,
                            avg_cost=0.0,
                            market_hint=existing.market,
                        )
                        removed += 1
            self.report_service._record_portfolio_touch(cash=parsed.cash or None, source="telegram_bulk")
            parts = [f"{updated} pozisyon işlendi"]
            if removed:
                parts.append(f"{removed} eski pozisyon kapatıldı")
            if parsed.cash:
                cash_str = ", ".join(f"{amt:,.2f} {curr}" for curr, amt in sorted(parsed.cash.items()))
                parts.append(f"nakit: {cash_str}")
            head = "✅ Toplu portföy güncellendi (" + ", ".join(parts) + ")."
            if parsed.warnings:
                head += "\n⚠️ Atlanan satır: " + "; ".join(parsed.warnings[:4])
            self.send_text(
                str(chat_id),
                f"{head}\n\n{midas_svc.format_portfolio_report()}",
                inline_keyboard=self.report_service.portfolio_menu_keyboard(),
            )
        return True

    # ---- Guided buy/sell dialog: symbol -> quantity -> price -> confirm ----

    def _start_trade(
        self,
        chat_id: str,
        side: str,
        symbol: Optional[str] = None,
        raw_qty: Optional[str] = None,
        raw_price: Optional[str] = None,
    ) -> None:
        """Open a draft with whatever is already known and ask for the first missing detail."""
        self._trade_drafts[chat_id] = {
            "id": secrets.token_hex(3),
            "side": side,
            "symbol": None,
            "quantity": None,
            "price": None,
            "raw_qty": raw_qty,
            "raw_price": raw_price,
            "ts": time.time(),
        }
        if symbol is None or self._set_trade_symbol(chat_id, symbol):
            self._continue_trade(chat_id)

    def _active_draft(self, chat_id: str) -> Optional[Dict[str, Any]]:
        draft = self._trade_drafts.get(chat_id)
        if draft and time.time() - draft["ts"] <= self.PENDING_TTL_SECONDS:
            return draft
        self._trade_drafts.pop(chat_id, None)
        return None

    def _trade_keyboard(self, draft: Dict[str, Any], buttons: List[Tuple[str, str]], per_row: int = 3):
        items = [{"text": label, "callback_data": f"trade:{draft['id']}:{data}"} for label, data in buttons]
        rows = [items[i : i + per_row] for i in range(0, len(items), per_row)]
        return rows + [[{"text": "❌ Vazgeç", "callback_data": f"trade:{draft['id']}:cancel:"}]]

    def _set_trade_symbol(self, chat_id: str, raw_symbol: str, *, force: bool = False) -> bool:
        """Resolve the ticker and its last price; False when the user has to pick or retype it."""
        from src.services.midas_gist_bridge import fetch_live_position_prices
        from src.services.midas_portfolio_service import normalize_midas_symbol

        draft = self._trade_drafts[chat_id]
        held = self._get_midas_service().get_held_positions()
        wanted = raw_symbol.strip().upper()
        position = next((p for p in held if wanted in (p.symbol.upper(), p.symbol.upper().split(".")[0])), None)
        if position:
            symbol, market, currency = position.symbol, position.market, position.currency
        else:
            symbol, market, currency = normalize_midas_symbol(wanted)
            position = next((p for p in held if p.symbol.upper() == symbol), None)
        if draft["side"] == "sell" and position is None:
            draft["raw_qty"] = draft["raw_price"] = None  # they described another stock
            kb = self._trade_keyboard(draft, [(p.symbol.replace(".IS", ""), f"sym:{p.symbol}") for p in held[:30]])
            self.send_text(chat_id, f"⚠️ {symbol} portföyünüzde kayıtlı değil. Sattığınız hisseyi seçin:", inline_keyboard=kb)
            return False

        quote = fetch_live_position_prices([SimpleNamespace(symbol=symbol, market=market)]).get(symbol.upper()) or {}
        last = quote.get("price")
        if last is None and position is None and not force:
            matches = self.report_service.search_symbols(raw_symbol, limit=6)
            buttons = [(m.code, f"sym:{m.code}") for m in matches if m.code.upper() != symbol]
            if re.fullmatch(r"[A-Z0-9.\-]{2,15}", symbol):  # callback data is capped at 64 bytes
                buttons.append((f"Yine de {symbol}", f"force:{symbol}"))
            self.send_text(
                chat_id,
                f"🔎 {symbol} için fiyat bulamadım. Bunlardan biri mi? Değilse kodu tekrar yazın.",
                inline_keyboard=self._trade_keyboard(draft, buttons),
            )
            return False
        if last is None and position and position.current_price != position.avg_cost:
            last = position.current_price  # stored close; equal to the cost when there is no stored close
        draft.update(
            symbol=symbol,
            market=market,
            currency=currency,
            last=last,
            held=position.quantity if position else 0.0,
            avg_cost=position.avg_cost if position else 0.0,
        )
        return True

    def _parse_trade_price(self, draft: Dict[str, Any], raw: str) -> Optional[float]:
        """``1.250`` is 1.25 or 1250 depending on the reader; take the one nearer to the last price."""
        from src.services.midas_portfolio_service import _parse_tr_or_us_number, parse_trade_quantity

        plain, grouped, last = _parse_tr_or_us_number(raw), parse_trade_quantity(raw, "BIST"), draft.get("last")
        if plain and grouped and last:
            return min((plain, grouped), key=lambda v: abs(math.log(v / last)))
        return plain

    def _continue_trade(self, chat_id: str) -> None:
        from src.services.midas_portfolio_service import parse_trade_quantity
        from src.services.midas_telegram_parser import NaturalPortfolioAction

        draft = self._trade_drafts[chat_id]
        selling = draft["side"] == "sell"
        title = "🔴 Satış" if selling else "🟢 Alış"
        if not draft["symbol"]:
            held = self._get_midas_service().get_held_positions()
            if selling and not held:
                self._trade_drafts.pop(chat_id, None)
                self.send_text(
                    chat_id,
                    "📭 Kayıtlı hisseniz yok. Önce portföyünüzü bir kez yükleyin.",
                    inline_keyboard=[[{"text": "📥 Portföyü Yükle", "callback_data": "/portfoy toplu"}]],
                )
                return
            buttons = [(p.symbol.replace(".IS", ""), f"sym:{p.symbol}") for p in held[:30]]
            ask = "Hangi hisseyi sattınız?" if selling else "Hangi hisseyi aldınız? Kodunu yazın (örn. THYAO)"
            if held and not selling:
                ask += " veya seçin"
            self.send_text(chat_id, f"{title} · {ask}", inline_keyboard=self._trade_keyboard(draft, buttons))
            return

        name, currency, held_qty = draft["symbol"], draft["currency"], draft["held"]
        if draft["raw_qty"] is not None:
            draft["quantity"] = parse_trade_quantity(draft["raw_qty"], draft["market"])
            draft["raw_qty"] = None
        if draft["raw_price"] is not None:
            draft["price"] = self._parse_trade_price(draft, draft["raw_price"])
            draft["raw_price"] = None

        warning = ""
        if draft["quantity"] is not None and draft["quantity"] <= 0:
            draft["quantity"], warning = None, "⚠️ Adet 0'dan büyük olmalı.\n"
        elif selling and draft["quantity"] is not None and draft["quantity"] > held_qty + 1e-6:
            warning = f"⚠️ {_plain_num(draft['quantity'])} adet satılamaz, elinizde {_plain_num(held_qty)} adet var.\n"
            draft["quantity"] = None
        if draft["quantity"] is None:
            if selling:
                buttons = []
                for label, share in (("%25", 0.25), ("%50", 0.5), ("Tümü", 1.0)):
                    amount = held_qty * share
                    if draft["market"] == "BIST" and share < 1:
                        amount = float(int(amount))
                    if amount > 0:
                        buttons.append((f"{label} · {_plain_num(amount)}", f"qty:{_plain_num(amount)}"))
                ask = f"Kaç adet sattınız? (elinizde {_plain_num(held_qty)})"
            else:
                buttons = [(str(n), f"qty:{n}") for n in (1, 5, 10, 50, 100)]
                ask = "Kaç adet aldınız? Yazın veya seçin"
            self.send_text(chat_id, f"{warning}{title} · {name}\n{ask}", inline_keyboard=self._trade_keyboard(draft, buttons))
            return

        if draft["price"] is None or draft["price"] <= 0:
            draft["price"], last = None, draft["last"]
            buttons = [(f"Son fiyat: {_plain_num(round(last, 4))}", f"px:{_plain_num(round(last, 4))}")] if last else []
            self.send_text(
                chat_id,
                f"{title} · {name} · {_plain_num(draft['quantity'])} adet\nHangi fiyattan? ({currency}) Yazın"
                + (" veya son fiyatı seçin" if last else ""),
                inline_keyboard=self._trade_keyboard(draft, buttons, per_row=1),
            )
            return

        qty, price, last = draft["quantity"], draft["price"], draft["last"]
        lines = [
            f"{title} — doğru mu?",
            "",
            f"• {name} ({draft['market']})",
            f"• {_plain_num(qty)} adet × {_plain_num(price)} = {qty * price:,.2f} {currency}",
        ]
        if selling:
            lines.append(f"• Kalan: {_plain_num(max(0.0, held_qty - qty))} adet")
            lines.append(f"• Bu satışın K/Z'si: {(price - draft['avg_cost']) * qty:+,.2f} {currency}")
        elif held_qty:
            lines.append(f"• Yeni toplam: {_plain_num(held_qty + qty)} adet")
        if last and abs(price / last - 1.0) > 0.2:
            lines.append(f"⚠️ Fiyat son fiyattan ({_plain_num(round(last, 4))}) çok uzak, kontrol edin.")
        self._trade_drafts.pop(chat_id, None)
        self._stage_pending_import(
            chat_id,
            "natural_action",
            NaturalPortfolioAction(
                kind=draft["side"],
                symbol=name,
                market=draft["market"],
                currency=currency,
                quantity=qty,
                price=price,
                raw_text="",
            ),
            "\n".join(lines),
        )

    def _handle_trade_callback(self, chat_id: str, data: str) -> bool:
        if not data.startswith("trade:"):
            return False
        _, draft_id, step, value = (data.split(":", 3) + ["", "", ""])[:4]
        draft = self._active_draft(chat_id)
        if not draft or draft["id"] != draft_id:
            self.send_text(chat_id, "⏳ Bu adımın süresi dolmuş. Baştan başlamak için 🟢 Aldım veya 🔴 Sattım yazın.")
            return True
        if step == "cancel":
            self._trade_drafts.pop(chat_id, None)
            self.send_text(chat_id, "❌ Vazgeçildi, portföyünüz değişmedi.")
            return True
        if step in ("sym", "force"):
            if not self._set_trade_symbol(chat_id, value, force=step == "force"):
                return True
        elif step == "qty":
            draft["quantity"] = float(value)
        elif step == "px":
            draft["price"] = float(value)
        self._continue_trade(chat_id)
        return True

    def _handle_trade_command(self, chat_id: str, text: str) -> bool:
        """``/aldim`` / ``/sattim`` open the dialog; any other command closes an unfinished one."""
        if not text.startswith("/"):
            return False
        from src.services.midas_telegram_parser import split_trade_tokens

        command, _, rest = text.partition(" ")
        side = {"/aldim": "buy", "/aldım": "buy", "/sattim": "sell", "/sattım": "sell"}.get(command.split("@")[0].lower())
        if side is None:
            self._trade_drafts.pop(chat_id, None)
            return False
        tickers, numbers = split_trade_tokens(rest)
        self._start_trade(chat_id, side, *(([tickers[0]] if tickers else [None]) + numbers[:2]))
        return True

    def _handle_trade_text(self, chat_id: str, text: str) -> bool:
        """Feed free text into the dialog: a partial sentence opens it, plain answers continue it."""
        from src.services.midas_telegram_parser import parse_partial_trade_message, split_trade_tokens

        partial = parse_partial_trade_message(text)
        if partial is not None:
            self._start_trade(chat_id, *partial)
            return True
        draft = self._active_draft(chat_id)
        if draft is None or "\n" in text:
            return False
        tickers, numbers = split_trade_tokens(text)
        if draft["symbol"] is None:
            if not tickers:
                self._continue_trade(chat_id)
                return True
            if numbers:
                draft["raw_qty"], draft["raw_price"] = (numbers + [None])[:2]
            if not self._set_trade_symbol(chat_id, tickers[0] if len(tickers) == 1 else text):
                return True
        else:
            if draft["quantity"] is None and numbers:
                draft["raw_qty"] = numbers.pop(0)
            if draft["price"] is None and numbers:
                draft["raw_price"] = numbers.pop(0)
        self._continue_trade(chat_id)
        return True

    def _handle_photo_upload(self, chat_id: str, msg: Dict[str, Any]) -> None:
        from src.services.midas_portfolio_service import parse_midas_screenshot_bytes

        photos = msg.get("photo") or []
        if not photos:
            return
        best = max(photos, key=lambda p: int(p.get("file_size") or 0))
        file_id = best.get("file_id")
        if not file_id:
            return
        self.send_text(str(chat_id), "📸 Midas ekran görüntüsü okunuyor...")
        try:
            img_bytes = self._download_telegram_file(str(file_id))
            snapshots = parse_midas_screenshot_bytes(img_bytes, mime_type="image/jpeg")
        except Exception as exc:
            logger.warning("Midas screenshot parse failed: %s", exc)
            self.send_text(str(chat_id), f"⚠️ Ekran görüntüsü okunamadı: {exc}")
            return
        if not snapshots:
            self.send_text(
                str(chat_id),
                "📭 Görselden hisse pozisyonu çıkarılamadı. Lütfen Midas 'Portföyüm' tablosunun net göründüğü bir ekran görüntüsü gönderin.",
            )
            return

        lines = [f"📸 Midas Görselinden {len(snapshots)} Pozisyon Okundu (Onay Bekliyor):", ""]
        for s in snapshots:
            lines.append(f"• {s.symbol} ({s.market}) — {s.quantity:g} adet @ {s.avg_cost:g} {s.currency}")
        lines.append("")
        lines.append("Doğruysa '✅ Onayla ve Güncelle' butonuna basın:")
        self._stage_pending_import(str(chat_id), "snapshots", snapshots, "\n".join(lines))

    def _handle_document_upload(self, chat_id: str, msg: Dict[str, Any]) -> None:
        from src.services.midas_portfolio_service import extract_pdf_text, parse_midas_pdf_text

        doc = msg.get("document") or {}
        file_id = doc.get("file_id")
        fname = (doc.get("file_name") or "").strip()
        mime = (doc.get("mime_type") or "").lower()
        if not file_id:
            return

        is_image = mime.startswith("image/") or fname.lower().endswith((".png", ".jpg", ".jpeg", ".webp"))
        is_pdf = mime == "application/pdf" or fname.lower().endswith(".pdf")
        is_csv = fname.lower().endswith((".csv", ".txt")) or "csv" in mime

        if is_image:
            from src.services.midas_portfolio_service import parse_midas_screenshot_bytes
            self.send_text(str(chat_id), "📸 Görsel dosya okunuyor...")
            try:
                raw_bytes = self._download_telegram_file(str(file_id))
                snapshots = parse_midas_screenshot_bytes(raw_bytes, mime_type=mime or "image/png")
            except Exception as exc:
                self.send_text(str(chat_id), f"⚠️ Görsel okunamadı: {exc}")
                return
            if not snapshots:
                self.send_text(str(chat_id), "📭 Görselden pozisyon çıkarılamadı.")
                return
            lines = [f"📸 Midas Görselinden {len(snapshots)} Pozisyon Okundu (Onay Bekliyor):", ""]
            for s in snapshots:
                lines.append(f"• {s.symbol} ({s.market}) — {s.quantity:g} adet @ {s.avg_cost:g} {s.currency}")
            self._stage_pending_import(str(chat_id), "snapshots", snapshots, "\n".join(lines))
            return

        if is_pdf:
            self.send_text(str(chat_id), "📄 Midas PDF ekstresi ayrıştırılıyor...")
            try:
                pdf_bytes = self._download_telegram_file(str(file_id))
                raw_text = extract_pdf_text(pdf_bytes)
                trades = parse_midas_pdf_text(raw_text)
            except Exception as exc:
                self.send_text(str(chat_id), f"⚠️ PDF okunamadı: {exc}")
                return
            if not trades:
                self.send_text(
                    str(chat_id),
                    "📭 PDF içinde işlenebilir Midas Alış/Satış satırı bulunamadı.\n"
                    "İpucu: Midas Atlas/Mobil portföy ekran görüntüsünü doğrudan fotoğraf olarak da gönderebilirsiniz.",
                )
                return
            lines = [f"📄 PDF Ekstresinden {len(trades)} İşlem Okundu (Onay Bekliyor):", ""]
            for t in trades[:15]:
                side_tr = "Alış" if t.side == "buy" else "Satış"
                lines.append(f"• {t.trade_date.isoformat()} | {t.symbol} | {side_tr} | {t.quantity:g} @ {t.price:g} {t.currency}")
            if len(trades) > 15:
                lines.append(f"… ve {len(trades) - 15} işlem daha.")
            self._stage_pending_import(str(chat_id), "trades", trades, "\n".join(lines))
            return

        if is_csv:
            try:
                csv_bytes = self._download_telegram_file(str(file_id))
                res = self._get_midas_service().import_csv_bytes(csv_bytes)
                self.report_service._record_portfolio_touch(source="telegram_csv")
                msg_text = (
                    f"✅ Midas CSV içe aktarıldı (eklenen: {res.get('inserted_count', 0)}, "
                    f"atlanan: {res.get('skipped_count', 0)}, hatalı: {res.get('failed_count', 0)}).\n\n"
                    + self._get_midas_service().format_portfolio_report()
                )
                self.send_text(str(chat_id), msg_text, inline_keyboard=self.report_service.portfolio_menu_keyboard())
            except Exception as exc:
                self.send_text(str(chat_id), f"⚠️ CSV aktarılamadı: {exc}")
            return

        self.send_text(
            str(chat_id),
            "⚠️ Desteklenen dosyalar: Midas Ekran Görüntüsü (Fotoğraf/PNG/JPG), Hesap Ekstresi (PDF) veya CSV.",
        )

    def handle_update(self, update: Dict[str, Any]) -> None:
        if "inline_query" in update:
            iq = update["inline_query"] or {}
            iq_id = iq.get("id")
            if not iq_id:
                return
            user_id = (iq.get("from") or {}).get("id")
            if not user_id or not self.is_authorized(user_id):
                logger.warning("Yetkisiz inline_query reddedildi: user_id=%s", user_id)
                self.answer_inline_query(str(iq_id), [])
                return
            query = (iq.get("query") or "").strip()
            results = self.report_service.build_inline_query_results(query, limit=8)
            self.answer_inline_query(str(iq_id), results)
            return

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
            if self._handle_trade_callback(str(chat_id), data) or self._handle_pending_callback(str(chat_id), data):
                return
            if self._handle_trade_command(str(chat_id), data):
                return
            reply_text, kb = self.report_service.handle_command(data)
            self.send_text(str(chat_id), reply_text, inline_keyboard=kb)
            return

        msg = update.get("message") or update.get("edited_message")
        if not msg:
            return
        chat_id = (msg.get("chat") or {}).get("id")
        if not chat_id:
            return
        if not self.is_authorized(chat_id):
            logger.warning("Yetkisiz mesaj reddedildi: chat_id=%s", chat_id)
            return

        if msg.get("photo"):
            self._handle_photo_upload(str(chat_id), msg)
            return
        if msg.get("document"):
            self._handle_document_upload(str(chat_id), msg)
            return

        text = (msg.get("text") or "").strip()
        if not text:
            return
        text = QUICK_ACTIONS.get(text, text)
        if self._handle_trade_command(str(chat_id), text):
            return

        if not text.startswith("/"):
            from src.services.midas_telegram_parser import (
                format_bulk_preview,
                format_natural_action_preview,
                parse_bulk_portfolio_text,
                parse_natural_portfolio_message,
            )

            nat_action = parse_natural_portfolio_message(text)
            if nat_action is not None:
                self._trade_drafts.pop(str(chat_id), None)
                logger.info("Doğal portföy bildirimi algılandı (chat=%s): %s", chat_id, nat_action.kind)
                self._stage_pending_import(
                    str(chat_id),
                    "natural_action",
                    nat_action,
                    format_natural_action_preview(nat_action),
                )
                return

            if self._handle_trade_text(str(chat_id), text):
                return

            if "\n" in text or text.startswith("{"):
                try:
                    bulk_parsed = parse_bulk_portfolio_text(text)
                except Exception:
                    bulk_parsed = None
                if bulk_parsed is not None and (
                    (text.startswith("{") and (bulk_parsed.snapshots or bulk_parsed.cash))
                    or (len(bulk_parsed.snapshots) >= 2 and bulk_parsed.ignored_lines == 0)
                    or (len(bulk_parsed.snapshots) >= 1 and bool(bulk_parsed.cash) and bulk_parsed.ignored_lines == 0)
                ):
                    logger.info(
                        "Toplu portföy listesi algılandı (chat=%s): %s varlık",
                        chat_id,
                        len(bulk_parsed.snapshots),
                    )
                    self._stage_pending_import(
                        str(chat_id),
                        "bulk_portfolio",
                        bulk_parsed,
                        format_bulk_preview(bulk_parsed),
                    )
                    return

        logger.info("Komut alındı (chat=%s): %s", chat_id, text[:80])
        if text.split()[0].split("@")[0].lower() in ("/start", "/menu", "/yardim"):
            self.send_text(str(chat_id), "👇 Hızlı butonlar mesaj kutusunun altında.", quick_keyboard=True)
        reply_text, kb = self.report_service.handle_command(text)
        self.send_text(str(chat_id), reply_text, inline_keyboard=kb)

    def poll_once(self) -> int:
        params: Dict[str, Any] = {
            "timeout": self.poll_timeout,
            "allowed_updates": ["message", "callback_query", "inline_query"],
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
