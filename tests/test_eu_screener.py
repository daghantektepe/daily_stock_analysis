# -*- coding: utf-8 -*-
"""Unit tests for Stage-1 European equity screener."""

from __future__ import annotations

import unittest
from datetime import date, timedelta

from src.services.eu_screener import (
    DEFAULT_EU_UNIVERSE,
    EU_BENCHMARK_SYMBOL,
    format_eu_screener_report,
    score_eu_candidate,
    screen_eu_stocks,
)


def _make_bars(count: int, *, start: float = 100.0, daily_step: float = 0.8, volume: float = 500_000.0, spike_last: bool = False):
    bars = []
    d0 = date(2026, 6, 1)
    for i in range(count):
        close = start + i * daily_step
        high = close * 1.01
        vol = volume * (2.2 if (spike_last and i == count - 1) else 1.0)
        bars.append({
            "date": (d0 + timedelta(days=i)).isoformat(),
            "close": round(close, 2),
            "high": round(high, 2),
            "low": round(close * 0.99, 2),
            "volume": vol,
        })
    return bars


class TestEuScreener(unittest.TestCase):
    def test_default_universe_includes_major_european_leaders(self) -> None:
        codes = {sym for sym, _ in DEFAULT_EU_UNIVERSE}
        for req in ("ASML.AS", "SAP.DE", "MC.PA", "NOVO-B.CO", "RHM.DE", "AZN.L"):
            self.assertIn(req, codes)

    def test_score_eu_candidate_rewards_breakout_vgk_outperformance_and_flags_ipo(self) -> None:
        bmk = _make_bars(30, start=70.0, daily_step=0.05, volume=1_000_000.0)
        strong = _make_bars(22, start=100.0, daily_step=1.4, volume=400_000.0, spike_last=True)

        cand = score_eu_candidate("NEW.EU", strong, stock_name="New EU Corp", benchmark_bars=bmk)
        self.assertIsNotNone(cand)
        self.assertTrue(cand["is_recent_ipo"])
        self.assertGreaterEqual(cand["score"], 40.0)
        self.assertTrue(any("Yeni Halka Arz" in r for r in cand["reasons"]))
        self.assertTrue(any("VGK" in r for r in cand["reasons"]))

    def test_score_eu_candidate_applies_anti_chase_penalty_and_turnover_floor(self) -> None:
        illiquid = _make_bars(25, start=10.0, daily_step=0.1, volume=50.0)
        self.assertIsNone(score_eu_candidate("THIN.DE", illiquid))

        overheated = _make_bars(25, start=100.0, daily_step=0.2, volume=300_000.0)
        overheated[-1]["close"] = round(overheated[-2]["close"] * 1.09, 2)
        cand = score_eu_candidate("HOT.DE", overheated)
        self.assertIsNotNone(cand)
        self.assertTrue(any("yüksek günlük prim" in r for r in cand["reasons"]))

    def test_screen_eu_stocks_ranks_and_formats(self) -> None:
        bmk = _make_bars(30, start=70.0, daily_step=0.02, volume=1_000_000.0)
        winner = _make_bars(30, start=200.0, daily_step=2.0, volume=300_000.0, spike_last=True)
        flat = _make_bars(30, start=100.0, daily_step=0.0, volume=200_000.0)
        universe = [("ASML.AS", "ASML"), ("SAP.DE", "SAP")]

        res = screen_eu_stocks(
            top_n=2,
            universe=universe,
            bars_provider=lambda syms: {EU_BENCHMARK_SYMBOL: bmk, "ASML.AS": winner, "SAP.DE": flat},
        )
        self.assertEqual(res["universe_count"], 2)
        self.assertEqual(res["evaluated_count"], 2)
        self.assertEqual(res["selected_codes"], ["ASML.AS"])
        report = format_eu_screener_report(res)
        self.assertIn("ASML.AS", report)
        self.assertIn("Avrupa Günlük Tarama Özeti", report)


if __name__ == "__main__":
    unittest.main()
