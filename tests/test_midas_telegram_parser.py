# -*- coding: utf-8 -*-
"""Tests for zero-bridge Telegram bulk portfolio paste & natural-language trade reporting."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from scripts.telegram_bot import TelegramBotRunner
from src.config import Config
from src.services.midas_gist_bridge import (
    format_hourly_portfolio_update,
    record_manual_portfolio_update,
)
from src.services.midas_portfolio_service import MidasPortfolioService
from src.services.midas_telegram_parser import (
    parse_bulk_portfolio_text,
    parse_natural_portfolio_message,
)
from src.services.telegram_report_service import TelegramReportService
from src.storage import DatabaseManager


class TestMidasTelegramDirectReporting(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "midas_telegram_test.db"
        self.env_path = Path(self._tmp.name) / ".env"
        self.env_path.write_text(
            f"STOCK_LIST=THYAO.IS,NVDA\nDATABASE_PATH={self.db_path}\n",
            encoding="utf-8",
        )
        self._old_env_file = os.environ.get("ENV_FILE")
        self._old_db_path = os.environ.get("DATABASE_PATH")
        os.environ["ENV_FILE"] = str(self.env_path)
        os.environ["DATABASE_PATH"] = str(self.db_path)
        Config.reset_instance()
        DatabaseManager.reset_instance()
        DatabaseManager.get_instance()
        self.report_svc = TelegramReportService(db_path=str(self.db_path))
        self.midas_svc = MidasPortfolioService(db_path=str(self.db_path), report_service=self.report_svc)
        self.state_path = self.db_path.parent / "midas_watch_state.json"

    def tearDown(self) -> None:
        DatabaseManager.reset_instance()
        Config.reset_instance()
        if self._old_env_file is None:
            os.environ.pop("ENV_FILE", None)
        else:
            os.environ["ENV_FILE"] = self._old_env_file
        if self._old_db_path is None:
            os.environ.pop("DATABASE_PATH", None)
        else:
            os.environ["DATABASE_PATH"] = self._old_db_path
        self._tmp.cleanup()

    def test_parse_bulk_portfolio_multiline_and_json(self) -> None:
        text = """
        # yorum satırı
        Sembol  Adet  Maliyet
        THYAO 100 295,50
        ISMEN 200 42,50 TL
        NVDA 5 135.20
        BTC 0.05 62000
        nakit 15.000 TL
        nakit 450 USD
        hatali tek kelime
        """
        res = parse_bulk_portfolio_text(text)
        self.assertEqual(len(res.snapshots), 4)
        by_sym = {s.symbol: s for s in res.snapshots}
        self.assertEqual(by_sym["THYAO.IS"].market, "BIST")
        self.assertAlmostEqual(by_sym["THYAO.IS"].avg_cost, 295.5)
        self.assertEqual(by_sym["ISMEN.IS"].market, "BIST")
        self.assertEqual(by_sym["NVDA"].market, "ABD")
        self.assertAlmostEqual(by_sym["NVDA"].quantity, 5.0)
        self.assertEqual(by_sym["BTC-USD"].market, "CRYPTO")
        self.assertAlmostEqual(res.cash["TRY"], 15000.0)
        self.assertAlmostEqual(res.cash["USD"], 450.0)
        self.assertEqual(res.ignored_lines, 1)

        raw_json = json.dumps({
            "cash": {"TRY": 12000},
            "positions": [{"symbol": "ASELS", "quantity": 50, "avg_cost": "70,25"}],
        })
        res_json = parse_bulk_portfolio_text(raw_json)
        self.assertEqual(len(res_json.snapshots), 1)
        self.assertEqual(res_json.snapshots[0].symbol, "ASELS.IS")
        self.assertAlmostEqual(res_json.cash["TRY"], 12000.0)

    def test_parse_natural_portfolio_messages_and_negative_guards(self) -> None:
        buy1 = parse_natural_portfolio_message("THYAO 50 adet 312,50 aldım")
        self.assertIsNotNone(buy1)
        self.assertEqual((buy1.kind, buy1.symbol, buy1.quantity, buy1.price), ("buy", "THYAO.IS", 50.0, 312.5))

        buy2 = parse_natural_portfolio_message("50 THYAO 312,50'den aldım")
        self.assertIsNotNone(buy2)
        self.assertEqual((buy2.kind, buy2.symbol, buy2.quantity, buy2.price), ("buy", "THYAO.IS", 50.0, 312.5))

        buy_swapped = parse_natural_portfolio_message("THYAO 312,50'den 50 adet aldım")
        self.assertIsNotNone(buy_swapped)
        self.assertEqual((buy_swapped.kind, buy_swapped.symbol, buy_swapped.quantity, buy_swapped.price), ("buy", "THYAO.IS", 50.0, 312.5))

        sell1 = parse_natural_portfolio_message("NVDA 3 adet 142$ sattım")
        self.assertIsNotNone(sell1)
        self.assertEqual((sell1.kind, sell1.symbol, sell1.quantity, sell1.price), ("sell", "NVDA", 3.0, 142.0))

        exit_all = parse_natural_portfolio_message("ASELS tamamen sattım")
        self.assertIsNotNone(exit_all)
        self.assertEqual((exit_all.kind, exit_all.symbol, exit_all.quantity), ("sell_all", "ASELS.IS", 0.0))

        exit_crypto = parse_natural_portfolio_message("BTC hepsini sattım")
        self.assertIsNotNone(exit_crypto)
        self.assertEqual((exit_crypto.kind, exit_crypto.symbol), ("sell_all", "BTC-USD"))

        set_act = parse_natural_portfolio_message("elimde 100 THYAO 295 maliyet")
        self.assertIsNotNone(set_act)
        self.assertEqual((set_act.kind, set_act.symbol, set_act.quantity, set_act.price), ("set", "THYAO.IS", 100.0, 295.0))

        cash_try = parse_natural_portfolio_message("nakit 15.000 TL")
        self.assertIsNotNone(cash_try)
        self.assertEqual((cash_try.kind, cash_try.currency, cash_try.price), ("cash", "TRY", 15000.0))

        cash_usd = parse_natural_portfolio_message("nakit 450 dolar")
        self.assertIsNotNone(cash_usd)
        self.assertEqual((cash_usd.kind, cash_usd.currency, cash_usd.price), ("cash", "USD", 450.0))

        for non_action in (
            "THYAO",
            "garanti",
            "THYAO aldım mı?",
            "/portfoy al THYAO 10 300",
            "Bugün borsa nasıl?",
            "NVDA analiz et",
            "THYAO al",
        ):
            self.assertIsNone(parse_natural_portfolio_message(non_action), msg=f"Should ignore: {non_action}")

    def test_manual_update_footer_removes_grok_warning_and_keeps_cash(self) -> None:
        self.midas_svc.sync_position(raw_symbol="THYAO.IS", quantity=100, avg_cost=300.0)
        state = record_manual_portfolio_update(
            cash={"TRY": 15000.0, "USD": 420.0},
            source="telegram_bulk",
            state_path=self.state_path,
            now=datetime(2026, 12, 25, 14, 10),
        )
        txt = format_hourly_portfolio_update(
            self.midas_svc,
            live_prices={"THYAO.IS": {"price": 315.0, "day_change_pct": 1.2}},
            sync_state=state,
            state_path=self.state_path,
            now=datetime(2026, 12, 25, 15, 27),
        )
        self.assertIsNotNone(txt)
        self.assertIn("Portföy kaynağı: Telegram kaydı", txt)
        self.assertIn("Nakit: 15,000.00 TRY", txt)
        self.assertNotIn("Grok Bot", txt)

    def test_portfoy_commands_toplu_nakit_canli_and_yardim(self) -> None:
        tpl, kb_tpl = self.report_svc.handle_command("/portfoy yardim")
        self.assertIn("Slashsız", tpl)
        self.assertEqual(kb_tpl, self.report_svc.portfolio_menu_keyboard())

        bulk_cmd = "/portfoy toplu\nTHYAO 100 295,50\nNVDA 5 135.20\nnakit 8500 TL"
        msg, kb = self.report_svc.handle_command(bulk_cmd)
        self.assertIn("2 pozisyon işlendi", msg)
        self.assertIn("THYAO.IS", msg)
        self.assertIn("NVDA", msg)
        self.assertEqual(kb, self.report_svc.portfolio_menu_keyboard())

        # Replace-all removes NVDA when omitted under `toplu sifirla`
        replace_cmd = "/portfoy toplu sifirla\nTHYAO 120 300"
        msg_rep, _ = self.report_svc.handle_command(replace_cmd)
        self.assertIn("1 eski pozisyon kapatıldı", msg_rep)
        held = {p.symbol: p.quantity for p in self.midas_svc.get_held_positions()}
        self.assertEqual(held, {"THYAO.IS": 120.0})

        cash_msg, _ = self.report_svc.handle_command("/portfoy nakit USD 500")
        self.assertIn("500.00 USD", cash_msg)
        self.assertIn("8,500.00 TRY", cash_msg)

        with patch(
            "src.services.midas_gist_bridge.fetch_live_position_prices",
            return_value={"THYAO.IS": {"price": 318.0, "day_change_pct": 1.5}},
        ):
            live_msg, _ = self.report_svc.handle_command("/portfoy canli")
        self.assertIn("Midas Portföy Anlık Özeti", live_msg)
        self.assertIn("THYAO.IS: 318", live_msg)
        self.assertIn("Portföy kaynağı: Telegram kaydı", live_msg)

    def test_bot_runner_natural_text_and_bulk_confirmation_flow(self) -> None:
        runner = TelegramBotRunner("dummy-token", {"12345"}, self.report_svc, midas_service=self.midas_svc)
        sent: list[tuple[str, str, object]] = []
        runner.send_text = lambda cid, txt, inline_keyboard=None: (sent.append((cid, txt, inline_keyboard)) or True)
        runner.answer_callback = lambda _cb_id: None

        # 1) Send natural buy message -> staged, DB untouched until confirmed
        runner.handle_update({"message": {"chat": {"id": 12345}, "text": "THYAO 50 adet 312,50 aldım"}})
        self.assertEqual(len(sent), 1)
        self.assertIn("ALIŞ İşlemi Algılandı", sent[0][1])
        self.assertEqual(self.midas_svc.get_held_positions(), [])

        kb = sent[0][2]
        cancel_cb = kb[0][1]["callback_data"]
        confirm_cb = kb[0][0]["callback_data"]

        # Cancel leaves DB empty
        runner.handle_update({"callback_query": {"id": "cb1", "message": {"chat": {"id": 12345}}, "data": cancel_cb}})
        self.assertIn("iptal edildi", sent[-1][1])
        self.assertEqual(self.midas_svc.get_held_positions(), [])

        # Confirm updates DB and records manual state
        runner.handle_update({"message": {"chat": {"id": 12345}, "text": "THYAO 50 adet 312,50 aldım"}})
        confirm_cb = sent[-1][2][0][0]["callback_data"]
        runner.handle_update({"callback_query": {"id": "cb2", "message": {"chat": {"id": 12345}}, "data": confirm_cb}})
        held = {p.symbol: (p.quantity, p.avg_cost) for p in self.midas_svc.get_held_positions()}
        self.assertEqual(held, {"THYAO.IS": (50.0, 312.5)})
        self.assertTrue(self.state_path.exists())

        # 2) Unprefixed multi-line paste stages bulk confirmation -> confirms cleanly
        runner.handle_update({"message": {"chat": {"id": 12345}, "text": "NVDA 4 140\nBTC 0.05 60000\nnakit 200 USD"}})
        self.assertIn("Toplu Portföy Listesi Algılandı", sent[-1][1])
        bulk_cb = sent[-1][2][0][0]["callback_data"]
        runner.handle_update({"callback_query": {"id": "cb3", "message": {"chat": {"id": 12345}}, "data": bulk_cb}})
        held2 = {p.symbol for p in self.midas_svc.get_held_positions()}
        self.assertEqual(held2, {"THYAO.IS", "NVDA", "BTC-USD"})


if __name__ == "__main__":
    unittest.main()
