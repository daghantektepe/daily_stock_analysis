# -*- coding: utf-8 -*-
"""Unit tests for TelegramReportService and TelegramBotRunner."""

import sqlite3
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock

from scripts.telegram_bot import TelegramBotRunner
from src.services.telegram_report_service import (
    TelegramReportService,
    chunk_telegram_text,
    classify_market,
    normalize_signal,
    parse_date_arg,
)


def _create_sample_db(db_path: Path) -> None:
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        """
        CREATE TABLE analysis_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            code TEXT,
            name TEXT,
            sentiment_score INTEGER,
            operation_advice TEXT,
            trend_prediction TEXT,
            analysis_summary TEXT,
            ideal_buy REAL,
            secondary_buy REAL,
            stop_loss REAL,
            take_profit REAL,
            created_at TEXT
        )
        """
    )
    rows = [
        # Dec 14: duplicate THYAO.IS (later one should win!)
        ("THYAO.IS", "Türk Hava Yolları", 55, "İzle", "Yatay", "Eski kayıt", "", "", "", "", "2026-12-14 16:00:00"),
        ("THYAO.IS", "Türk Hava Yolları", 82, "Al", "Yükseliş", "Güçlü yolcu trafiği ve marj artışı.", "310", "300", "290", "360", "2026-12-14 23:15:00"),
        ("ASELS.IS", "Aselsan", 42, "İzle / Azalt", "Zayıf", "Kısa vadeli kâr realizasyonu riski.", "", "", "68", "", "2026-12-14 23:16:00"),
        ("NVDA", "NVIDIA", 78, "Buy", "Bullish", "Data center demand remains strong.", "130", "", "120", "160", "2026-12-14 23:17:00"),
        ("MSFT", "Microsoft", 60, "Hold and watch", "Neutral", "Cloud growth steady.", "", "", "", "", "2026-12-14 23:18:00"),
        ("SAP.DE", "SAP SE", 35, "Sat", "Düşüş", "Değerleme baskısı artıyor.", "", "", "", "", "2026-12-14 23:19:00"),
        # Dec 11 older day
        ("THYAO.IS", "Türk Hava Yolları", 68, "İzle", "Yatay", "11 Aralık izleme notu.", "", "", "", "", "2026-12-11 23:15:00"),
    ]
    conn.executemany(
        """
        INSERT INTO analysis_history
        (code, name, sentiment_score, operation_advice, trend_prediction, analysis_summary,
         ideal_buy, secondary_buy, stop_loss, take_profit, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        rows,
    )
    conn.commit()
    conn.close()


class TestTelegramHelpers(unittest.TestCase):
    def test_market_classification(self) -> None:
        self.assertEqual(classify_market("THYAO.IS"), "BIST")
        self.assertEqual(classify_market("NVDA"), "ABD")
        self.assertEqual(classify_market("BRK-B"), "ABD")
        self.assertEqual(classify_market("SAP.DE"), "EU")
        self.assertEqual(classify_market("ASML.AS"), "EU")
        self.assertEqual(classify_market("BTC-USD"), "CRYPTO")
        self.assertEqual(classify_market("588200"), "CN_HK")

    def test_signal_normalization(self) -> None:
        self.assertEqual(normalize_signal("Al"), "AL")
        self.assertEqual(normalize_signal("Güçlü Al"), "AL")
        self.assertEqual(normalize_signal("Buy"), "AL")
        self.assertEqual(normalize_signal("Sat"), "SAT")
        self.assertEqual(normalize_signal("Azalt"), "SAT")
        self.assertEqual(normalize_signal("İzle / Azalt"), "SAT")
        self.assertEqual(normalize_signal("Hold and watch"), "IZLE")
        self.assertEqual(normalize_signal("İzle / Tut"), "IZLE")
        self.assertEqual(normalize_signal("Değerlendirmeyi gör"), "IZLE")

    def test_date_parsing(self) -> None:
        ref = date(2026, 12, 15)
        self.assertEqual(parse_date_arg("bugün", today=ref), "2026-12-15")
        self.assertEqual(parse_date_arg("dün", today=ref), "2026-12-14")
        self.assertEqual(parse_date_arg("2026-12-11", today=ref), "2026-12-11")
        self.assertEqual(parse_date_arg("11.12.2026", today=ref), "2026-12-11")
        self.assertEqual(parse_date_arg("11.12", today=ref), "2026-12-11")
        self.assertIsNone(parse_date_arg("bist", today=ref))

    def test_chunk_telegram_text_respects_limit(self) -> None:
        big = "\n".join(f"Line {i}: " + ("x" * 60) for i in range(100))
        chunks = chunk_telegram_text(big, max_chars=500)
        self.assertGreater(len(chunks), 5)
        for ch in chunks:
            self.assertLessEqual(len(ch), 500)


class TestTelegramReportService(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "test.db"
        _create_sample_db(self.db_path)
        self.svc = TelegramReportService(db_path=str(self.db_path))
        self.ref = date(2026, 12, 15)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_daily_report_deduplicates_and_summarizes(self) -> None:
        text, kb = self.svc.handle_command("/rapor dün", today=self.ref)
        self.assertIn("2026-12-14", text)
        self.assertIn("Toplam 5 hisse", text)
        self.assertIn("🟢 2 AL", text)
        self.assertIn("🟡 1 İZLE", text)
        self.assertIn("🔴 2 SAT/AZALT", text)
        self.assertIn("THYAO.IS (82p", text)
        self.assertNotIn("Eski kayıt", text)
        self.assertIsNotNone(kb)

    def test_market_batch_filters_by_exchange_and_date(self) -> None:
        bist_text, _ = self.svc.handle_command("/borsa bist 14.12.2026", today=self.ref)
        self.assertIn("THYAO.IS", bist_text)
        self.assertIn("ASELS.IS", bist_text)
        self.assertNotIn("NVDA", bist_text)
        self.assertIn("Alım:310", bist_text)

        eu_text, _ = self.svc.handle_command("/borsa eu", today=self.ref)
        self.assertIn("SAP.DE", eu_text)
        self.assertNotIn("THYAO.IS", eu_text)

    def test_signals_shortcuts_and_flexible_arg_order(self) -> None:
        al_text, _ = self.svc.handle_command("/al bist 2026-12-14", today=self.ref)
        self.assertIn("THYAO.IS", al_text)
        self.assertNotIn("NVDA", al_text)
        self.assertNotIn("ASELS.IS", al_text)

        sat_text, _ = self.svc.handle_command("/sinyaller 14.12.2026 sat", today=self.ref)
        self.assertIn("ASELS.IS", sat_text)
        self.assertIn("SAP.DE", sat_text)
        self.assertNotIn("THYAO.IS", sat_text)

        all_text, _ = self.svc.handle_command("/sinyaller", today=self.ref)
        self.assertIn("🟢 AL (2)", all_text)
        self.assertIn("🔴 SAT/AZALT (2)", all_text)
        self.assertIn("🟡 İZLE (1)", all_text)

    def test_stock_detail_resolves_bist_without_suffix_and_shows_history(self) -> None:
        text, _ = self.svc.handle_command("/hisse THYAO", today=self.ref)
        self.assertIn("THYAO.IS", text)
        self.assertIn("82/100", text)
        self.assertIn("2026-12-11", text)

    def test_dates_list_returns_buttons(self) -> None:
        text, kb = self.svc.handle_command("/tarihler", today=self.ref)
        self.assertIn("2026-12-14", text)
        self.assertIn("2026-12-11", text)
        self.assertIsNotNone(kb)
        self.assertEqual(kb[0][0]["callback_data"], "/rapor 2026-12-14")

    def test_bot_runner_blocks_unauthorized_chat_id(self) -> None:
        runner = TelegramBotRunner("dummy_token", {"1537207341"}, self.svc)
        runner.send_text = MagicMock()
        # Unauthorized user must be ignored
        runner.handle_update({"message": {"chat": {"id": 9999999}, "text": "/rapor"}})
        runner.send_text.assert_not_called()
        # Authorized user gets response
        runner.handle_update({"message": {"chat": {"id": 1537207341}, "text": "/al"}})
        runner.send_text.assert_called_once()
        sent_chat_id, sent_text = runner.send_text.call_args[0]
        self.assertEqual(sent_chat_id, "1537207341")
        self.assertIn("THYAO.IS", sent_text)

    def test_search_symbols_fuzzy_hisse_plain_text_and_inline_query(self) -> None:
        # Fuzzy partial / name search (Turkish case folding too)
        matches = self.svc.search_symbols("türk hava")
        self.assertGreaterEqual(len(matches), 1)
        self.assertEqual(matches[0].code, "THYAO.IS")

        # Empty /hisse returns quick-select inline buttons
        empty_text, empty_kb = self.svc.handle_command("/hisse", today=self.ref)
        self.assertIn("Kullanım", empty_text)
        self.assertIsNotNone(empty_kb)
        self.assertTrue(any("callback_data" in btn for row in empty_kb for btn in row))

        # Partial /hisse query resolves single match directly
        fuzzy_text, _ = self.svc.handle_command("/hisse nvidia", today=self.ref)
        self.assertIn("NVDA", fuzzy_text)

        # Plain-text message without slash resolves stock detail
        plain_text, _ = self.svc.handle_command("aselsan", today=self.ref)
        self.assertIn("ASELS.IS", plain_text)

        # Inline query articles & auth gate in TelegramBotRunner
        runner = TelegramBotRunner("dummy_token", {"1537207341"}, self.svc)
        runner.answer_inline_query = MagicMock(return_value=True)
        runner.handle_update({"inline_query": {"id": "iq1", "from": {"id": 999999}, "query": "THY"}})
        runner.answer_inline_query.assert_called_once_with("iq1", [])

        runner.answer_inline_query.reset_mock()
        runner.handle_update({"inline_query": {"id": "iq2", "from": {"id": 1537207341}, "query": "THY"}})
        runner.answer_inline_query.assert_called_once()
        iq_id, iq_results = runner.answer_inline_query.call_args[0]
        self.assertEqual(iq_id, "iq2")
        self.assertGreaterEqual(len(iq_results), 1)
        self.assertIn("THYAO.IS", iq_results[0]["title"])

    def test_equity_radar_command_formats_markets_and_filter(self) -> None:
        import json

        radar_path = Path(self._tmp.name) / "equity_radar.json"
        radar_path.write_text(
            json.dumps({
                "updated_at": "2026-12-22 01:30:00",
                "base_count": 49,
                "merged_total": 52,
                "promoted_new_codes": ["RHM.DE", "CON.IS", "NBIS"],
                "markets": {
                    "BIST": {
                        "universe_count": 200,
                        "evaluated_count": 195,
                        "qualified_count": 6,
                        "candidates": [{"stock_code": "CON.IS", "score": 72, "close": 45.2, "reasons": ["hacim 2.3x"]}],
                    },
                    "ABD": {
                        "universe_count": 103,
                        "evaluated_count": 100,
                        "qualified_count": 6,
                        "candidates": [{"stock_code": "NBIS", "score": 68, "close": 39.5, "is_recent_ipo": True, "reasons": ["🆕 Yeni Halka Arz (85g)"]}],
                    },
                    "EU": {
                        "universe_count": 60,
                        "evaluated_count": 60,
                        "qualified_count": 4,
                        "candidates": [{"stock_code": "RHM.DE", "score": 75, "close": 612.0, "reasons": ["MA5>MA20 trend"]}],
                    },
                },
            }),
            encoding="utf-8",
        )
        svc = TelegramReportService(db_path=str(self.db_path), equity_radar_file=str(radar_path))
        txt, kb = svc.handle_command("/radar")
        self.assertIn("Çok-Pazarlı 1. Aşama Hisse Radarı", txt)
        self.assertIn("CON.IS", txt)
        self.assertIn("NBIS", txt)
        self.assertIn("RHM.DE", txt)
        self.assertIsNotNone(kb)
        self.assertTrue(any(btn["callback_data"] == "/hisse RHM.DE" for row in kb for btn in row))

        eu_txt, _ = svc.handle_command("/radar eu")
        self.assertIn("RHM.DE", eu_txt)
        self.assertNotIn("CON.IS (72p", eu_txt)

    def test_portfolio_gist_unconfigured_and_schedule_commands(self) -> None:
        import os
        from unittest.mock import patch

        with patch.dict(os.environ, {"MIDAS_GIST_ID": "", "MIDAS_GIST_TOKEN": ""}, clear=False):
            gist_txt, _ = self.svc.handle_command("/portfoy gist")
            self.assertIn("henüz yapılandırılmadı", gist_txt)

        sched_txt, _ = self.svc.handle_command("/portfoy saatler")
        self.assertIn("Rastgele Küsuratlı Midas Bildirim Saatleri", sched_txt)


if __name__ == "__main__":
    unittest.main()
