# -*- coding: utf-8 -*-
"""Comprehensive tests for Midas portfolio integration, TUT engine, 260-bar indicators, QVM ranker, and Telegram uploads."""

from __future__ import annotations

import json
import os
import sqlite3
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pandas as pd

from scripts.telegram_bot import TelegramBotRunner
from src.config import Config
from src.services.crypto_signal_service import UNPROVEN_SIGNAL_NOTE
from src.services.midas_portfolio_service import (
    HeldPosition,
    MidasPortfolioService,
    normalize_midas_symbol,
    parse_midas_pdf_text,
    parse_midas_screenshot_bytes,
    resolve_position_decision,
)
from src.services.qvm_ranker import QvmRanker
from src.services.telegram_report_service import AnalysisRow, TelegramReportService
from src.stock_analyzer import StockTrendAnalyzer
from src.storage import DatabaseManager


def _make_bars(n: int = 265, *, daily_ret: float = 0.002, start_price: float = 100.0) -> pd.DataFrame:
    dates = pd.date_range("2025-11-01", periods=n, freq="B")
    price = start_price
    rows = []
    for i, dt in enumerate(dates):
        price = price * (1.0 + daily_ret)
        rows.append(
            {
                "date": dt.strftime("%Y-%m-%d"),
                "open": round(price * 0.995, 4),
                "high": round(price * 1.01, 4),
                "low": round(price * 0.99, 4),
                "close": round(price, 4),
                "volume": 1_500_000 + i * 5000,
            }
        )
    return pd.DataFrame(rows)


class TestMidasParsersAndDecisions(unittest.TestCase):
    def test_normalize_midas_symbol(self) -> None:
        self.assertEqual(normalize_midas_symbol("THYAO"), ("THYAO.IS", "BIST", "TRY"))
        self.assertEqual(normalize_midas_symbol("akbnk", market_hint="BIST"), ("AKBNK.IS", "BIST", "TRY"))
        self.assertEqual(normalize_midas_symbol("NVDA"), ("NVDA", "ABD", "USD"))
        self.assertEqual(normalize_midas_symbol("SAP.DE"), ("SAP.DE", "EU", "EUR"))

    def test_parse_midas_pdf_text_tr_and_us(self) -> None:
        sample = """
        Midas Menkul Değerler Hesap Ekstresi
        12.12.2026 10:15 THYAO Alış 10 312,50 3.125,00
        12.12.2026 ASELS Satış 5 1.250,50 6.252,50
        2026-12-13 NVDA Buy 2 140.25 280.50 USD
        """
        rows = parse_midas_pdf_text(sample)
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0].symbol, "THYAO.IS")
        self.assertEqual(rows[0].side, "buy")
        self.assertAlmostEqual(rows[0].price, 312.50)
        self.assertEqual(rows[1].symbol, "ASELS.IS")
        self.assertEqual(rows[1].side, "sell")
        self.assertAlmostEqual(rows[1].price, 1250.50)
        self.assertEqual(rows[2].symbol, "NVDA")
        self.assertEqual(rows[2].currency, "USD")

    def test_parse_midas_screenshot_bytes_via_mock_vision(self) -> None:
        fake_resp = SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(
                        content='```json\n[{"symbol":"THYAO","market":"BIST","currency":"TRY","quantity":100,"avg_cost":"312,50"},{"symbol":"NVDA","market":"ABD","currency":"USD","quantity":5,"avg_cost":135.4}]\n```'
                    )
                )
            ]
        )
        with patch("litellm.completion", return_value=fake_resp):
            snaps = parse_midas_screenshot_bytes(b"fakejpeg", model="gemini/gemini-3.5-flash", api_key="k")
        self.assertEqual(len(snaps), 2)
        self.assertEqual(snaps[0].symbol, "THYAO.IS")
        self.assertAlmostEqual(snaps[0].avg_cost, 312.50)
        self.assertEqual(snaps[1].symbol, "NVDA")
        self.assertEqual(snaps[1].currency, "USD")

    def test_position_aware_tut_vs_izle_matrix(self) -> None:
        held = HeldPosition(
            account_id=1, account_name="Midas BIST", broker="midas_bist",
            symbol="THYAO.IS", market="BIST", currency="TRY",
            quantity=100, avg_cost=300.0, current_price=330.0, weight_pct=18.0,
        )
        watch_row = AnalysisRow(
            code="THYAO.IS", name="THY", market="BIST", signal="IZLE",
            raw_advice="İzle", score=56, trend="", summary="",
            ideal_buy="", secondary_buy="", stop_loss="", take_profit="",
            created_at="2026-12-15 23:15:00", report_date="2026-12-15",
        )
        # Same 56p IZLE row -> IZLE for unheld, TUT with trailing stop for held!
        dec_unheld = resolve_position_decision(held=None, analysis=watch_row, atr_14=6.0, ma20=320.0)
        dec_held = resolve_position_decision(held=held, analysis=watch_row, atr_14=6.0, ma20=320.0, recent_high_20d=335.0)
        self.assertEqual(dec_unheld.action_code, "IZLE")
        self.assertEqual(dec_held.action_code, "TUT")
        self.assertIsNotNone(dec_held.trailing_stop)

        # Strong buy row -> EKLE when weight < 25%, TUT when weight >= 25%
        al_row = AnalysisRow(**{**watch_row.__dict__, "signal": "AL", "score": 76})
        self.assertEqual(resolve_position_decision(held=held, analysis=al_row, atr_14=6.0).action_code, "EKLE")
        heavy_held = HeldPosition(**{**held.__dict__, "weight_pct": 28.0})
        self.assertEqual(resolve_position_decision(held=heavy_held, analysis=al_row, atr_14=6.0).action_code, "TUT")

        # Very heavy weight >= 35% + non-AL -> AZALT
        very_heavy = HeldPosition(**{**held.__dict__, "weight_pct": 40.0})
        self.assertEqual(resolve_position_decision(held=very_heavy, analysis=watch_row, atr_14=6.0).action_code, "AZALT")

        # Critical score < 25 -> SAT
        bad_row = AnalysisRow(**{**watch_row.__dict__, "signal": "SAT", "score": 20})
        self.assertEqual(resolve_position_decision(held=held, analysis=bad_row, atr_14=6.0).action_code, "SAT")


class TestMidasDbQvmAndTelegramFlow(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "midas_test.db"
        self.env_path = Path(self.temp_dir.name) / ".env"
        self.env_path.write_text(
            f"STOCK_LIST=THYAO.IS,NVDA\nGEMINI_API_KEY=test\nDATABASE_PATH={self.db_path}\n",
            encoding="utf-8",
        )
        os.environ["ENV_FILE"] = str(self.env_path)
        os.environ["DATABASE_PATH"] = str(self.db_path)
        Config.reset_instance()
        DatabaseManager.reset_instance()
        self.db = DatabaseManager.get_instance()

        # Populate price bars + analysis row + fundamental snapshots
        for sym, ret, px0 in [("THYAO.IS", 0.0025, 250.0), ("NVDA", 0.003, 110.0), ("ASELS.IS", 0.0005, 80.0)]:
            df = _make_bars(265, daily_ret=ret, start_price=px0)
            self.db.save_daily_data(df, sym, "test")

        conn = sqlite3.connect(str(self.db_path))
        conn.execute(
            """
            INSERT INTO analysis_history
            (query_id, code, name, report_type, sentiment_score, operation_advice, trend_prediction, analysis_summary, created_at)
            VALUES ('q1', 'THYAO.IS', 'Türk Hava Yolları', 'simple', 58, 'İzle', 'Yatay', 'Dengeli görünüm.', '2026-12-15 23:15:00')
            """
        )
        conn.execute(
            """
            INSERT INTO fundamental_snapshot (query_id, code, payload, source_chain, coverage, created_at)
            VALUES ('q1', 'THYAO.IS', ?, '[]', '{}', '2026-12-15 23:15:00')
            """,
            (json.dumps({"growth": {"roe": 24.0, "net_margin": 14.0}, "valuation": {"pe_ratio": 5.5, "pb_ratio": 1.1}}),),
        )
        conn.execute(
            """
            INSERT INTO fundamental_snapshot (query_id, code, payload, source_chain, coverage, created_at)
            VALUES ('q2', 'ASELS.IS', ?, '[]', '{}', '2026-12-15 23:15:00')
            """,
            (json.dumps({"growth": {"roe": 12.0, "net_margin": 8.0}, "valuation": {"pe_ratio": 22.0, "pb_ratio": 3.5}}),),
        )
        conn.commit()
        conn.close()

    def tearDown(self) -> None:
        DatabaseManager.reset_instance()
        Config.reset_instance()
        os.environ.pop("ENV_FILE", None)
        os.environ.pop("DATABASE_PATH", None)
        self.temp_dir.cleanup()

    def test_midas_service_sync_trade_context_and_telegram_commands(self) -> None:
        rep_svc = TelegramReportService(db_path=str(self.db_path))
        midas_svc = MidasPortfolioService(db_path=str(self.db_path), report_service=rep_svc)

        # Quick command: /portfoy ayarla THYAO 100 300
        out1, _ = rep_svc.handle_command("/portfoy ayarla THYAO 100 300")
        self.assertIn("THYAO.IS", out1)
        self.assertIn("100 adet", out1)

        # Buy US stock: /portfoy al NVDA 5 120
        out2, _ = rep_svc.handle_command("/portfoy al NVDA 5 120")
        self.assertIn("NVDA", out2)
        self.assertIn("Midas BIST (TRY)", out2)
        self.assertIn("Midas ABD (USD)", out2)
        self.assertIn(UNPROVEN_SIGNAL_NOTE, out2)

        # THYAO is 58p -> should appear in /tut (HOLD)!
        tut_out, _ = rep_svc.handle_command("/tut")
        self.assertIn("THYAO.IS", tut_out)
        self.assertIn("İz Süren Stop", tut_out)
        self.assertIn(UNPROVEN_SIGNAL_NOTE, tut_out)

        # portfolio_context builder works automatically for pipeline
        pctx = midas_svc.build_portfolio_context_for_stock("THYAO.IS")
        self.assertIsNotNone(pctx)
        self.assertTrue(pctx["has_position"])
        self.assertEqual(pctx["quantity"], 100.0)

        # Screenshot upload preview -> confirm callback commits!
        runner = TelegramBotRunner("dummy_token", {"1537207341"}, rep_svc, midas_service=midas_svc)
        runner.send_text = MagicMock()
        runner._download_telegram_file = MagicMock(return_value=b"fake_img_bytes")
        with patch("src.services.midas_portfolio_service.parse_midas_screenshot_bytes") as mock_vis:
            from src.services.midas_portfolio_service import ParsedPositionSnapshot
            mock_vis.return_value = [
                ParsedPositionSnapshot(symbol="ASELS.IS", market="BIST", currency="TRY", quantity=25, avg_cost=75.0)
            ]
            runner.handle_update({"message": {"chat": {"id": 1537207341}, "photo": [{"file_id": "f1", "file_size": 100}]}})

        preview_call = runner.send_text.call_args_list[-1]
        kb = preview_call.kwargs["inline_keyboard"]
        confirm_cb = kb[0][0]["callback_data"]
        self.assertTrue(confirm_cb.startswith("midas_confirm:"))

        # Confirm updates DB
        runner.handle_update({"callback_query": {"id": "cb1", "message": {"chat": {"id": 1537207341}}, "data": confirm_cb}})
        held_syms = midas_svc.get_held_symbols()
        self.assertIn("ASELS.IS", held_syms)

    def test_260_bar_indicators_and_qvm_ranker(self) -> None:
        stock_df = _make_bars(265, daily_ret=0.0025, start_price=100.0)
        bench_df = _make_bars(265, daily_ret=0.0008, start_price=100.0)
        res = StockTrendAnalyzer().analyze(stock_df, "THYAO.IS", benchmark_df=bench_df)
        self.assertIsNotNone(res.ma200)
        self.assertTrue(res.above_ma200)
        self.assertTrue(res.benchmark_above_ma200)
        self.assertIsNotNone(res.rs_126d_diff)
        self.assertIsNotNone(res.rs_12_1_diff)
        self.assertGreater(res.rs_12_1_diff, 2.0)
        self.assertIsNotNone(res.chandelier_stop)

        ranker = QvmRanker(db_path=str(self.db_path))
        bist_ranks = ranker.rank_market(market="BIST", limit=5)
        self.assertEqual([r.symbol for r in bist_ranks], ["THYAO.IS", "ASELS.IS"])
        self.assertEqual(bist_ranks[0].data_mode, "QVM")
        self.assertEqual(bist_ranks[0].momentum_window, "12-1M")

        rep = TelegramReportService(db_path=str(self.db_path))
        qvm_text, _ = rep.handle_command("/qvm bist")
        self.assertIn("QVM Çok-Faktör Sıralaması", qvm_text)
        self.assertIn("THYAO.IS", qvm_text)


if __name__ == "__main__":
    unittest.main()
