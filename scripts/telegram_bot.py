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
import secrets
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
    {"command": "tut", "description": "Portföyde TUT pozisyonları & iz süren stoplar"},
    {"command": "sat", "description": "SAT/AZALT sinyalleri (/sat [tarih] [borsa])"},
    {"command": "izle", "description": "Portföy dışı İZLE sinyalleri (/izle [tarih] [borsa])"},
    {"command": "portfoy", "description": "Midas portföyüm & aksiyon danışmanı"},
    {"command": "qvm", "description": "QVM (Kalite+Değer+Momentum) sıralaması"},
    {"command": "kripto", "description": "100+ kripto tarayıcı, sinyaller ve derin coin analizi"},
    {"command": "hisse", "description": "Tek hisse detayı (/hisse THYAO [tarih])"},
    {"command": "tarihler", "description": "Rapor bulunan son tarihler"},
    {"command": "durum", "description": "Sunucu, 120G ileri sınav ve kripto durumu"},
    {"command": "yardim", "description": "Komut menüsü ve butonlar"},
]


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

    def _stage_pending_import(self, chat_id: str, kind: str, items: Any, preview_text: str) -> None:
        self._prune_pending_imports()
        token = secrets.token_hex(6)
        self._pending_imports[token] = {
            "chat_id": str(chat_id),
            "kind": kind,
            "items": items,
            "ts": time.time(),
        }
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
            self.send_text(str(chat_id), "⏳ Bu içe aktarma isteğinin süresi dolmuş veya iptal edilmiş.")
            return True
        if action == "midas_cancel":
            self.send_text(str(chat_id), "❌ İçe aktarma iptal edildi, portföyünüz değiştirilmedi.")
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
        elif kind == "natural_action":
            act = items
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
                    head = f"✅ {icon} kaydedildi: {res['symbol']} · {act.quantity:g} adet @ {act.price:g} {res['currency']}"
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
                inline_keyboard=self.report_service.portfolio_menu_keyboard(),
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
            if self._handle_pending_callback(str(chat_id), data):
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

        if not text.startswith("/"):
            from src.services.midas_telegram_parser import (
                format_bulk_preview,
                format_natural_action_preview,
                parse_bulk_portfolio_text,
                parse_natural_portfolio_message,
            )

            nat_action = parse_natural_portfolio_message(text)
            if nat_action is not None:
                logger.info("Doğal portföy bildirimi algılandı (chat=%s): %s", chat_id, nat_action.kind)
                self._stage_pending_import(
                    str(chat_id),
                    "natural_action",
                    nat_action,
                    format_natural_action_preview(nat_action),
                )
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
