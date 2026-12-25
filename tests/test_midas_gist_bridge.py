# -*- coding: utf-8 -*-
"""Tests for Midas private GitHub Gist bridge and compact hourly live report."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from src.config import Config
from src.services.midas_gist_bridge import (
    format_hourly_portfolio_update,
    parse_midas_gist_payload,
    sync_midas_from_gist,
)
from src.services.midas_portfolio_service import MidasPortfolioService
from src.storage import DatabaseManager


class TestMidasGistBridge(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "midas_gist_test.db"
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
        self.state_path = Path(self._tmp.name) / "midas_watch_state.json"
        self.svc = MidasPortfolioService(db_path=str(self.db_path))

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

    def test_parse_payload_handles_tr_numbers_and_skips_bad_rows(self) -> None:
        raw = json.dumps({
            "updated_at": "2026-12-25T13:15:00+03:00",
            "source": "midas_atlas_grok",
            "replace_missing": True,
            "scope": "present_markets",
            "cash": {"TRY": "12.500,75", "USD": 420.5},
            "positions": [
                {"symbol": "THYAO", "quantity": "100", "avg_cost": "295,50"},
                {"symbol": "NVDA", "market": "ABD", "quantity": 5, "avg_cost": 135.2},
                {"symbol": "BAD", "quantity": -3, "avg_cost": 10},
                {"symbol": "", "quantity": 10, "avg_cost": 10},
            ],
        })
        parsed = parse_midas_gist_payload(raw)
        self.assertEqual(len(parsed.positions), 2)
        self.assertEqual(parsed.positions[0].symbol, "THYAO.IS")
        self.assertEqual(parsed.positions[0].market, "BIST")
        self.assertAlmostEqual(parsed.positions[0].avg_cost, 295.5)
        self.assertEqual(parsed.positions[1].symbol, "NVDA")
        self.assertEqual(parsed.positions[1].market, "ABD")
        self.assertAlmostEqual(parsed.cash["TRY"], 12500.75)
        self.assertEqual(len(parsed.warnings), 2)

    def test_sync_from_gist_unconfigured_304_sync_replace_and_empty_guard(self) -> None:
        unconf = sync_midas_from_gist(
            db_path=str(self.db_path),
            gist_id="",
            token="",
            state_path=self.state_path,
        )
        self.assertEqual(unconf["status"], "unconfigured")

        # Seed pre-existing BIST + CRYPTO positions to test market-scoped replace_missing
        self.svc.sync_position(raw_symbol="ASELS.IS", quantity=10, avg_cost=60.0)
        self.svc.sync_position(raw_symbol="BTC", quantity=0.1, avg_cost=45000.0, market_hint="CRYPTO")

        payload_v1 = json.dumps({
            "updated_at": "2026-12-25T13:20:00+03:00",
            "replace_missing": True,
            "scope": "present_markets",
            "cash": {"TRY": 5000.0, "USD": 120.0},
            "positions": [
                {"symbol": "THYAO.IS", "market": "BIST", "quantity": 50, "avg_cost": 300.0},
                {"symbol": "NVDA", "market": "ABD", "quantity": 4, "avg_cost": 140.0},
            ],
        })
        res1 = sync_midas_from_gist(
            db_path=str(self.db_path),
            gist_id="g123",
            token="tok",
            state_path=self.state_path,
            fetcher=lambda **_: ("ok", payload_v1, '"etag1"', "2026-12-25T10:20:00Z"),
        )
        self.assertEqual(res1["status"], "synced")
        self.assertEqual(res1["updated"], 2)
        self.assertEqual(res1["removed"], 1)  # ASELS.IS removed inside BIST, BTC-USD preserved

        held_syms = {p.symbol for p in self.svc.get_held_positions()}
        self.assertEqual(held_syms, {"THYAO.IS", "NVDA", "BTC-USD"})

        # 304 Not Modified keeps ETag and makes zero DB writes
        res304 = sync_midas_from_gist(
            db_path=str(self.db_path),
            gist_id="g123",
            token="tok",
            state_path=self.state_path,
            fetcher=lambda **kw: ("not_modified", None, kw.get("etag"), None),
        )
        self.assertEqual(res304["status"], "not_modified")

        # Empty positions payload without allow_empty_wipe=True must NOT wipe holdings
        empty_payload = json.dumps({"updated_at": "2026-12-25T13:30:00+03:00", "positions": []})
        res_empty = sync_midas_from_gist(
            db_path=str(self.db_path),
            gist_id="g123",
            token="tok",
            state_path=self.state_path,
            force=True,
            fetcher=lambda **_: ("ok", empty_payload, '"etag2"', None),
        )
        self.assertEqual(res_empty["status"], "skipped_empty_payload")
        self.assertEqual({p.symbol for p in self.svc.get_held_positions()}, {"THYAO.IS", "NVDA", "BTC-USD"})

    def test_format_hourly_portfolio_update_empty_live_pnl_and_stale_warning(self) -> None:
        self.assertIsNone(
            format_hourly_portfolio_update(
                self.svc,
                live_prices={},
                sync_state={},
                now=datetime(2026, 12, 25, 14, 27),
            )
        )

        self.svc.sync_position(raw_symbol="THYAO.IS", quantity=100, avg_cost=300.0)
        self.svc.sync_position(raw_symbol="NVDA", quantity=10, avg_cost=130.0)
        txt = format_hourly_portfolio_update(
            self.svc,
            live_prices={
                "THYAO.IS": {"price": 330.0, "day_change_pct": 2.5},
                "NVDA": {"price": 143.0, "day_change_pct": -0.5},
            },
            sync_state={
                "last_gist_updated_at": "2026-12-24T10:00:00",
                "last_cash": {"TRY": 1500.0, "USD": 80.0},
            },
            now=datetime(2026, 12, 25, 14, 27),
            next_slot_text="15:18",
        )
        self.assertIsNotNone(txt)
        self.assertIn("14:27 TSİ", txt)
        self.assertIn("THYAO.IS: 330 (+2.5% gün) | K/Z: +10.0%", txt)
        self.assertIn("NVDA: 143 (-0.5% gün) | K/Z: +10.0%", txt)
        self.assertIn("Nakit: 1,500.00 TRY", txt)
        self.assertIn("yüksek tek hisse yoğunlaşması (%100)", txt)
        self.assertIn("saattir güncellenmedi", txt)
        self.assertIn("Sıradaki: 15:18", txt)


if __name__ == "__main__":
    unittest.main()
