# -*- coding: utf-8 -*-
"""Comprehensive tests for 100+ crypto scanner, 5-pillar scoring, vetoes, and Telegram /kripto flow."""

from __future__ import annotations

import os
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np
import pandas as pd

from data_provider.crypto_intelligence_fetcher import (
    CryptoDerivativesSnapshot,
    CryptoIntelligenceFetcher,
    CryptoMacroSnapshot,
    CryptoTickerSnapshot,
    normalize_crypto_base,
)
from src.config import Config
from src.services.crypto_signal_service import (
    DECISION_NOTE,
    UNPROVEN_SIGNAL_NOTE,
    CryptoAssetAnalysis,
    CryptoScanReport,
    CryptoSignalService,
    _classify_oi_regime,
    apply_decision_layer,
    format_intraday_alert,
    intraday_changes,
    rule_code,
    score_crypto_asset,
    trend_rule_targets,
)
from src.services.midas_portfolio_service import (
    MidasPortfolioService,
    crypto_position_decision,
    normalize_midas_symbol,
)
from src.services.telegram_report_service import TelegramReportService
from src.storage import DatabaseManager


def _make_ohlcv(start_price: float, end_price: float, bars: int = 265, *, vol_spike: float = 1.0) -> pd.DataFrame:
    d0 = date(2026, 1, 1)
    closes = np.linspace(start_price, end_price, bars)
    # Add gentle oscillation so RSI/ADX/ATR are well-behaved
    wave = np.sin(np.linspace(0, 18, bars)) * (end_price * 0.012)
    closes = np.maximum(closes + wave, 0.0001)
    closes[-1] = end_price
    highs = closes * 1.022
    lows = closes * 0.978
    opens = closes * 0.996
    vols = np.full(bars, 1_000_000.0)
    vols[-1] = 1_000_000.0 * vol_spike
    return pd.DataFrame(
        {
            "date": [(d0 + timedelta(days=i)).isoformat() for i in range(bars)],
            "open": opens,
            "high": highs,
            "low": lows,
            "close": closes,
            "volume": vols,
            "quote_volume": vols * closes,
        }
    )


class TestCryptoScoringAndVetoes(unittest.TestCase):
    def setUp(self) -> None:
        self.macro_bull = CryptoMacroSnapshot(
            fetched_at="2026-12-16 00:00 UTC",
            fear_greed_value=52,
            fear_greed_label="Neutral",
            btc_dominance_pct=54.0,
            stablecoin_total_usd=220e9,
            stablecoin_change_7d_pct=1.4,
            stablecoin_change_30d_pct=4.5,
            chain_tvl_usd={"Solana": 11e9, "Ethereum": 72e9},
            sources_ok=["Fear&Greed", "CoinGecko", "DeFiLlama-Stablecoins", "DeFiLlama-TVL"],
        )

    def test_universe_filtering_excludes_stables_and_scales_to_105(self) -> None:
        raw_tickers = [
            {"symbol": "USDCUSDT", "lastPrice": "1.0", "priceChangePercent": "0.01", "quoteVolume": "9000000000"},
            {"symbol": "FDUSDUSDT", "lastPrice": "1.0", "priceChangePercent": "0.0", "quoteVolume": "5000000000"},
            {"symbol": "BTCUPUSDT", "lastPrice": "12.0", "priceChangePercent": "3.0", "quoteVolume": "50000000"},
            {"symbol": "WBTCUSDT", "lastPrice": "90000", "priceChangePercent": "1.0", "quoteVolume": "200000000"},
            {"symbol": "TRYUSDT", "lastPrice": "0.03", "priceChangePercent": "0.0", "quoteVolume": "100000000"},
        ]
        for i in range(110):
            sym = f"COIN{i}USDT" if i >= 3 else ["BTCUSDT", "ETHUSDT", "SOLUSDT"][i]
            raw_tickers.append(
                {
                    "symbol": sym,
                    "lastPrice": str(10.0 + i),
                    "priceChangePercent": str(round((i % 15) - 5, 2)),
                    "quoteVolume": str(500_000_000 - i * 1_000_000),
                }
            )
        fetcher = CryptoIntelligenceFetcher()
        fetcher.fetch_marketcap_ranks = MagicMock(return_value={})
        fetcher.fetch_bulk_binance_funding = MagicMock(return_value={})
        fetcher._get_json = MagicMock(return_value=raw_tickers)
        uni = fetcher.fetch_top_liquid_universe(limit=105)
        self.assertEqual(len(uni), 105)
        bases = {u.base for u in uni}
        self.assertIn("BTC", bases)
        self.assertIn("SOL", bases)
        self.assertNotIn("USDC", bases)
        self.assertNotIn("FDUSD", bases)
        self.assertNotIn("WBTC", bases)
        self.assertNotIn("BTCUP", bases)
        self.assertEqual(normalize_crypto_base("btc-usd"), "BTC")
        self.assertEqual(normalize_crypto_base("SOL/USDT"), "SOL")

    def test_marketcap_tiered_universe_and_radar_movers(self) -> None:
        raw_tickers = []
        mcap_ranks = {}
        perps = {}
        for i in range(1, 55):
            sym = "BTC" if i == 1 else ("ETH" if i == 2 else f"MC{i}")
            raw_tickers.append(
                {
                    "symbol": f"{sym}USDT",
                    "lastPrice": "10.0",
                    "priceChangePercent": "2.0",
                    "quoteVolume": str(100_000_000 - i * 500_000),
                }
            )
            mcap_ranks[sym] = (i, float(100_000_000_000 // i))
            perps[sym] = {"funding_pct": 0.01, "basis_pct": 0.01}
        # Outside-universe sharp mover -> should land in radar_movers, not scored universe
        raw_tickers.append(
            {"symbol": "PUMPXUSDT", "lastPrice": "1.2", "priceChangePercent": "38.5", "quoteVolume": "45000000"}
        )
        fetcher = CryptoIntelligenceFetcher()
        fetcher.fetch_marketcap_ranks = MagicMock(return_value=mcap_ranks)
        fetcher.fetch_bulk_binance_funding = MagicMock(return_value=perps)
        fetcher._get_json = MagicMock(return_value=raw_tickers)
        uni = fetcher.fetch_top_liquid_universe(limit=100)
        bases = [u.base for u in uni]
        self.assertEqual(bases[0], "BTC")
        self.assertNotIn("PUMPX", bases)
        self.assertTrue(any(r["symbol"] == "PUMPX" for r in fetcher.radar_movers))

    def test_bull_crypto_buy_and_4quadrant_oi(self) -> None:
        self.assertIn("Yeni Long", _classify_oi_regime(5.0, 8.0)[0])
        self.assertIn("Short Kapama", _classify_oi_regime(5.0, -6.0)[0])
        self.assertIn("Agresif Short", _classify_oi_regime(-5.0, 8.0)[0])
        self.assertIn("Long Tasfiyesi", _classify_oi_regime(-5.0, -8.0)[0])

        df = _make_ohlcv(100.0, 170.0, bars=265, vol_spike=2.2)
        ticker = CryptoTickerSnapshot("SOL", "SOLUSDT", price=170.0, change_24h_pct=8.5, quote_volume_24h_usd=950e6)
        deriv = CryptoDerivativesSnapshot(
            base="SOL",
            pair="SOLUSDT",
            funding_binance_pct=0.01,
            funding_okx_pct=0.011,
            funding_bybit_pct=0.009,
            funding_consensus_pct=0.01,
            oi_usd=3.2e9,
            oi_change_7d_pct=11.0,
            top_trader_ls_ratio=1.85,
            retail_ls_ratio=1.35,
            whale_vs_retail_ratio=1.37,
            taker_buy_sell_ratio=1.14,
            deep_fetched=True,
        )
        res = score_crypto_asset(
            ticker=ticker,
            ohlcv_df=df,
            btc_ret_30d=4.0,
            btc_regime="BULL",
            derivatives=deriv,
            macro=self.macro_bull,
        )
        self.assertGreaterEqual(res.total_score, 72)
        self.assertEqual(res.decision_code, "AL")
        self.assertIn("🐋 BALİNA AYRIŞMASI+", res.anomaly_tags)
        self.assertIn("🚀 HACİMLİ KIRILIM", res.anomaly_tags)

    def test_veto_extreme_funding_fomo_and_btc_bear_gate(self) -> None:
        df = _make_ohlcv(50.0, 160.0, bars=265)
        ticker = CryptoTickerSnapshot("AVAX", "AVAXUSDT", price=160.0, change_24h_pct=9.0, quote_volume_24h_usd=400e6)
        # 1) Extreme funding + high RSI -> vetoed to IZLE
        fomo_deriv = CryptoDerivativesSnapshot(
            base="AVAX",
            pair="AVAXUSDT",
            funding_binance_pct=0.09,
            funding_consensus_pct=0.09,
            oi_change_7d_pct=12.0,
            top_trader_ls_ratio=1.6,
            retail_ls_ratio=1.2,
            whale_vs_retail_ratio=1.33,
            taker_buy_sell_ratio=1.15,
            deep_fetched=True,
        )
        res_fomo = score_crypto_asset(
            ticker=ticker,
            ohlcv_df=df,
            btc_ret_30d=3.0,
            btc_regime="BULL",
            derivatives=fomo_deriv,
            macro=self.macro_bull,
        )
        self.assertEqual(res_fomo.decision_code, "IZLE")
        self.assertTrue(any("Funding" in v for v in res_fomo.veto_reasons))

        # 2) BTC Bear Gate blocks altcoin fresh AL when RS is moderate
        ok_deriv = CryptoDerivativesSnapshot(
            base="AVAX",
            pair="AVAXUSDT",
            funding_binance_pct=0.01,
            funding_consensus_pct=0.01,
            oi_change_7d_pct=8.0,
            top_trader_ls_ratio=1.5,
            retail_ls_ratio=1.2,
            whale_vs_retail_ratio=1.25,
            taker_buy_sell_ratio=1.1,
            deep_fetched=True,
        )
        res_bear = score_crypto_asset(
            ticker=ticker,
            ohlcv_df=df,
            btc_ret_30d=5.0,
            btc_regime="BEAR",
            derivatives=ok_deriv,
            macro=self.macro_bull,
        )
        self.assertEqual(res_bear.decision_code, "IZLE")
        self.assertTrue(any("BTC ayı rejimi" in v for v in res_bear.veto_reasons))

    def test_position_aware_crypto_tut_and_chandelier_sat(self) -> None:
        # Sideways/mid-trend held coin (score in 45..67 hysteresis band) -> TUT (not IZLE!)
        d0 = date(2026, 1, 1)
        bars = 265
        closes = np.full(bars, 100.0) + np.sin(np.linspace(0, 12, bars)) * 6.0
        closes[-1] = 100.5
        df_flat = pd.DataFrame(
            {
                "date": [(d0 + timedelta(days=i)).isoformat() for i in range(bars)],
                "open": closes * 0.998,
                "high": closes * 1.015,
                "low": closes * 0.985,
                "close": closes,
                "volume": np.full(bars, 1_000_000.0),
                "quote_volume": closes * 1_000_000.0,
            }
        )
        ticker_flat = CryptoTickerSnapshot("ETH", "ETHUSDT", price=100.5, change_24h_pct=0.2, quote_volume_24h_usd=800e6)
        res_tut = score_crypto_asset(
            ticker=ticker_flat,
            ohlcv_df=df_flat,
            btc_ret_30d=2.0,
            btc_regime="NEUTRAL",
            derivatives=None,
            macro=self.macro_bull,
            held_quantity=2.0,
            held_avg_cost=96.0,
            held_weight_pct=20.0,
            account_position_count=3,
        )
        self.assertEqual(res_tut.decision_code, "TUT")
        self.assertEqual(res_tut.decision_label, "🔵 TUT")

        # Crashing held coin below Chandelier Stop -> SAT
        df_crash = _make_ohlcv(200.0, 80.0, bars=265)
        ticker_crash = CryptoTickerSnapshot("LINK", "LINKUSDT", price=80.0, change_24h_pct=-9.5, quote_volume_24h_usd=200e6)
        res_sat = score_crypto_asset(
            ticker=ticker_crash,
            ohlcv_df=df_crash,
            btc_ret_30d=2.0,
            btc_regime="BEAR",
            derivatives=CryptoDerivativesSnapshot("LINK", "LINKUSDT", funding_consensus_pct=0.01, oi_change_7d_pct=15.0, deep_fetched=True),
            macro=self.macro_bull,
            held_quantity=10.0,
            held_avg_cost=150.0,
            held_weight_pct=15.0,
            account_position_count=3,
        )
        self.assertEqual(res_sat.decision_code, "SAT")
        self.assertIn("🩸 SERT DÜŞÜŞ", res_sat.anomaly_tags)


class TestShortHistoryGuard(unittest.TestCase):
    def test_thin_liquidity_blocks_al(self) -> None:
        macro = CryptoMacroSnapshot(fetched_at="x", fear_greed_value=50, stablecoin_change_30d_pct=3.0)
        df = _make_ohlcv(100.0, 170.0, bars=265, vol_spike=2.2)
        thin = CryptoTickerSnapshot("THIN", "THINUSDT", price=170.0, change_24h_pct=8.0, quote_volume_24h_usd=4_400_000)
        deriv = CryptoDerivativesSnapshot(
            "THIN", "THINUSDT", funding_consensus_pct=0.01, oi_change_7d_pct=11.0,
            whale_vs_retail_ratio=1.3, taker_buy_sell_ratio=1.12, deep_fetched=True,
        )
        res = score_crypto_asset(
            ticker=thin, ohlcv_df=df, btc_ret_30d=4.0, btc_regime="BULL", derivatives=deriv, macro=macro
        )
        self.assertNotEqual(res.decision_code, "AL")
        self.assertTrue(any("likidite" in v for v in res.veto_reasons))

    def test_new_listing_score_capped_and_never_al(self) -> None:
        macro = CryptoMacroSnapshot(fetched_at="x", fear_greed_value=50, stablecoin_change_30d_pct=3.0)
        df = _make_ohlcv(0.05, 0.16, bars=40, vol_spike=3.0)
        ticker = CryptoTickerSnapshot("NEWC", "NEWCUSDT", price=0.16, change_24h_pct=12.0, quote_volume_24h_usd=80e6)
        deriv = CryptoDerivativesSnapshot(
            "NEWC", "NEWCUSDT", funding_consensus_pct=0.01, oi_change_7d_pct=12.0,
            whale_vs_retail_ratio=1.3, taker_buy_sell_ratio=1.12, deep_fetched=True,
        )
        res = score_crypto_asset(
            ticker=ticker, ohlcv_df=df, btc_ret_30d=1.0, btc_regime="BULL", derivatives=deriv, macro=macro
        )
        self.assertLessEqual(res.total_score, 64)
        self.assertNotEqual(res.decision_code, "AL")
        self.assertTrue(any("KISA GEÇMİŞ" in t for t in res.anomaly_tags))


class TestCryptoScanPersistenceAndTelegramFlow(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test_crypto.db"
        self.env_path = Path(self.temp_dir.name) / ".env"
        self.env_path.write_text(f"DATABASE_PATH={self.db_path}\n", encoding="utf-8")
        os.environ["ENV_FILE"] = str(self.env_path)
        os.environ["DATABASE_PATH"] = str(self.db_path)
        Config.reset_instance()
        DatabaseManager.reset_instance()
        DatabaseManager.get_instance()

    def tearDown(self) -> None:
        DatabaseManager.reset_instance()
        Config.reset_instance()
        os.environ.pop("ENV_FILE", None)
        os.environ.pop("DATABASE_PATH", None)
        self.temp_dir.cleanup()

    def test_105_coin_scan_db_roundtrip_and_telegram_commands(self) -> None:
        self.assertEqual(normalize_midas_symbol("BTC"), ("BTC-USD", "CRYPTO", "USD"))
        self.assertEqual(normalize_midas_symbol("SOLUSDT"), ("SOL-USD", "CRYPTO", "USD"))

        # Build mock fetcher with 105 liquid coins
        mock_fetcher = MagicMock(spec=CryptoIntelligenceFetcher)
        tickers = []
        ohlcvs = {}
        bulk_fr = {}
        names = ["BTC", "ETH", "SOL", "BNB", "XRP", "AVAX", "LINK", "SUI", "ADA", "DOGE"] + [
            f"ALT{i}" for i in range(95)
        ]
        for idx, sym in enumerate(names):
            px = 65000.0 if sym == "BTC" else (3000.0 if sym == "ETH" else 10.0 + idx)
            chg = 8.5 if sym == "SOL" else (-9.2 if sym == "ALT1" else 1.5)
            tickers.append(CryptoTickerSnapshot(sym, f"{sym}USDT", px, chg, 500e6 - idx * 1e6))
            ohlcvs[sym] = _make_ohlcv(px * 0.85, px, bars=265)
            bulk_fr[sym] = {"funding_pct": 0.01, "basis_pct": 0.02}

        mock_fetcher.fetch_top_liquid_universe.return_value = tickers
        mock_fetcher.fetch_bulk_binance_funding.return_value = bulk_fr
        mock_fetcher.fetch_daily_ohlcv_batch.return_value = ohlcvs
        mock_fetcher.fetch_macro_context.return_value = CryptoMacroSnapshot(
            fetched_at="2026-12-16 00:00 UTC",
            fear_greed_value=45,
            fear_greed_label="Fear",
            btc_dominance_pct=55.5,
            stablecoin_total_usd=215e9,
            stablecoin_change_7d_pct=1.1,
            stablecoin_change_30d_pct=3.8,
            chain_tvl_usd={"Solana": 10e9, "Ethereum": 70e9},
        )
        mock_fetcher.fetch_deep_derivatives_batch.side_effect = lambda syms, **kw: {
            s: CryptoDerivativesSnapshot(
                base=s,
                pair=f"{s}USDT",
                funding_binance_pct=0.01,
                funding_okx_pct=0.012,
                funding_bybit_pct=0.009,
                funding_consensus_pct=0.0103,
                oi_usd=1.2e9,
                oi_change_7d_pct=6.5,
                top_trader_ls_ratio=1.6,
                retail_ls_ratio=1.3,
                whale_vs_retail_ratio=1.23,
                taker_buy_sell_ratio=1.07,
                deep_fetched=True,
            )
            for s in syms
        }
        mock_fetcher.fetch_single_ticker.return_value = tickers[0]
        mock_fetcher.fetch_daily_ohlcv.return_value = ohlcvs["BTC"]
        mock_fetcher.fetch_deep_derivatives.return_value = CryptoDerivativesSnapshot(
            base="BTC",
            pair="BTCUSDT",
            funding_binance_pct=0.01,
            funding_okx_pct=0.01,
            funding_bybit_pct=0.01,
            funding_consensus_pct=0.01,
            oi_usd=18e9,
            oi_change_7d_pct=7.2,
            top_trader_ls_ratio=1.7,
            retail_ls_ratio=1.4,
            whale_vs_retail_ratio=1.21,
            taker_buy_sell_ratio=1.09,
            deep_fetched=True,
        )

        # Add held crypto via Telegram /kripto ayarla
        rep_svc = TelegramReportService(db_path=str(self.db_path))
        out_set, _ = rep_svc.handle_command("/kripto ayarla BTC 0.05 60000")
        self.assertIn("BTC-USD", out_set)
        self.assertIn("Kripto Portföy", out_set)

        # Verify stock held_symbols excludes crypto while crypto list includes it
        midas_svc = MidasPortfolioService(db_path=str(self.db_path), report_service=rep_svc)
        self.assertEqual(midas_svc.get_held_symbols(), [])
        self.assertEqual(midas_svc.get_held_crypto_symbols(), ["BTC-USD"])

        # Run 105-coin scan & save to SQLite
        c_svc = CryptoSignalService(db_path=str(self.db_path), fetcher=mock_fetcher, midas_service=midas_svc)
        scan = c_svc.scan_universe(limit=105, save_to_db=True)
        self.assertEqual(scan.universe_count, 105)
        self.assertEqual(scan.btc_regime, "BULL")

        # Reload from SQLite and verify Telegram /kripto, /kripto sinyaller, /portfoy, /tut
        loaded = c_svc.load_saved_scan()
        self.assertIsNotNone(loaded)
        self.assertEqual(loaded.universe_count, 105)
        by_sym = {a.symbol: a for a in loaded.assets}
        btc_targets = trend_rule_targets(ohlcvs["BTC"])
        self.assertEqual(by_sym["BTC"].trend_target_pct, round(btc_targets[1] * 100))  # survives the DB round trip
        self.assertEqual({a.decision_code for s, a in by_sym.items() if s not in ("BTC", "ETH")}, {"RADAR"})

        out_kripto, kb = rep_svc.handle_command("/kripto")
        self.assertIn("105 Coin Tarandı", out_kripto)
        self.assertIn("🧭 Karar — 5-SMA trend kuralı", out_kripto)
        self.assertIn(f"• BTC: {by_sym['BTC'].decision_label} — hedef %{by_sym['BTC'].trend_target_pct}", out_kripto)
        self.assertIn("Radar — Büyük Coin'ler", out_kripto)
        self.assertIn("Sıra Dışı Hareketler", out_kripto)
        self.assertIn(DECISION_NOTE, out_kripto)
        self.assertIsNotNone(kb)

        out_sig, _ = rep_svc.handle_command("/kripto sinyaller")
        self.assertIn("Radar — 5 Sütun Skoru En Yüksek 15 Coin", out_sig)
        self.assertNotIn("🟢 AL", out_sig.split("📡 Radar")[1])  # radar coins never read AL/SAT
        self.assertIn(DECISION_NOTE, out_sig)

        with patch("src.services.crypto_signal_service.CryptoIntelligenceFetcher", return_value=mock_fetcher):
            out_btc, _ = rep_svc.handle_command("/kripto BTC")
            self.assertIn("🧭 Karar (5-SMA trend kuralı)", out_btc)
            self.assertIn("5-Sütun Puan Dağılımı", out_btc)
            self.assertIn("Türev & Akıllı Para (3-Borsa)", out_btc)
            self.assertIn(DECISION_NOTE, out_btc)

        # Portfolio & /portfoy picks up live crypto price from crypto_analysis_history!
        out_pf, _ = rep_svc.handle_command("/portfoy")
        self.assertIn("BTC-USD", out_pf)
        self.assertIn("Kripto Portföy", out_pf)
        self.assertIn(f"5-SMA trend kuralı: hedef %{by_sym['BTC'].trend_target_pct}", out_pf)
        self.assertIn(UNPROVEN_SIGNAL_NOTE, out_pf)


class TestClosedBarsAndIntradayWatch(unittest.TestCase):
    def test_daily_klines_drop_the_candle_still_forming(self) -> None:
        import time as _time

        now_ms = int(_time.time() * 1000)
        day = 86_400_000
        start = now_ms - now_ms % day - 2 * day  # two closed UTC days, then today's open candle

        def kline(open_ms: int, close: float) -> list:
            return [open_ms, "1", "2", "0.5", str(close), "10", open_ms + day - 1, "100"]

        fetcher = CryptoIntelligenceFetcher()
        fetcher._get_json = MagicMock(return_value=[kline(start, 1.0), kline(start + day, 1.1), kline(start + 2 * day, 9.9)])
        df = fetcher.fetch_daily_ohlcv("BTC", force_refresh=True)
        self.assertEqual(df["close"].tolist(), [1.0, 1.1])

        # a cache filled before 00:00 UTC must not hide the candle that has just closed
        fetcher._klines_cache["BTCUSDT"] = (start / 1000 + 2 * 86_400 - 60, df.iloc[:1])
        with patch("data_provider.crypto_intelligence_fetcher.time.time", return_value=start / 1000 + 2 * 86_400 + 60):
            self.assertEqual(len(fetcher.fetch_daily_ohlcv("BTC")), 2)

    @staticmethod
    def _report(assets: list) -> CryptoScanReport:
        return CryptoScanReport(
            scanned_at="2026-12-20 10:05 UTC", scan_date="2026-12-20", universe_count=len(assets),
            btc_regime="NEUTRAL", btc_price=None, btc_sma5_exposure_pct=0.0, macro=CryptoMacroSnapshot(fetched_at="t"), assets=assets,
        )

    def test_intraday_watch_previews_the_trend_rule_and_held_stops_only(self) -> None:
        def coin(sym, held=0.0, price=10.0, target=None, live=None, raw="IZLE"):
            return CryptoAssetAnalysis(symbol=sym, pair=f"{sym}USDT", price=price, raw_signal=raw, held_quantity=held,
                                       chandelier_stop=11.0, trend_target_pct=target, trend_live_target_pct=live)

        record = self._report([coin("BTC", held=1.0, target=60, live=60), coin("ETH", target=0, live=0),
                               coin("SOL", held=1.0, price=12.0), coin("ADA", held=1.0, price=10.5),
                               coin("XRP", raw="IZLE")])
        current = self._report([coin("BTC", held=1.0, target=60, live=40), coin("ETH", target=0, live=20),
                                coin("SOL", held=1.0, price=10.0), coin("ADA", held=1.0, price=9.0),
                                coin("DOT", held=1.0, price=12.0), coin("XRP", raw="AL")])
        # a radar coin turning AL raises nothing; ADA was already under its stop at the close
        changes = intraday_changes(record, current)
        self.assertEqual([key for key, _ in changes], ["TREND:BTC:40", "TREND:ETH:20", "STOP:SOL"])
        text = format_intraday_alert(changes, current.scanned_at)
        self.assertIn("BTC: hedef %60 → %40 (🟠 AZALT)", text)
        self.assertIn("ETH: hedef %0 → %20 (🟢 AL)", text)
        self.assertIn("SOL: $10.00 < stop $11.00", text)
        self.assertIn(DECISION_NOTE, text)
        self.assertEqual(intraday_changes(record, self._report([coin("BTC", held=1.0, target=60, live=60)])), [])

    def test_decision_layer_uses_the_5_sma_rule_for_btc_eth_and_radar_for_the_rest(self) -> None:
        closes = np.linspace(100.0, 200.0, 300)
        closes[-1] = 180.0  # under the 50/100-day averages, above the 150/200/250-day ones
        df = pd.DataFrame({"date": [(date(2026, 1, 1) + timedelta(days=i)).isoformat() for i in range(300)],
                           "close": closes})
        self.assertEqual(trend_rule_targets(df, live_price=150.0), (1.0, 0.6, 0.0))
        self.assertIsNone(trend_rule_targets(df.tail(250)))  # needs 250 closes before the last one

        btc = apply_decision_layer(CryptoAssetAnalysis(symbol="BTC", pair="BTCUSDT", price=150.0), df)
        self.assertEqual((btc.decision_code, btc.trend_prev_target_pct, btc.trend_target_pct, btc.trend_live_target_pct),
                         ("AZALT", 100, 60, 0))
        sol = apply_decision_layer(CryptoAssetAnalysis(symbol="SOL", pair="SOLUSDT", price=1.0, raw_signal="AL"), df)
        self.assertEqual((sol.decision_code, sol.decision_label, sol.raw_signal), ("RADAR", "📡 RADAR", "AL"))
        self.assertEqual([rule_code(0, 0, False), rule_code(0, 0, True), rule_code(0, 0.4, True), rule_code(0.6, 0.6, True)],
                         ["IZLE", "SAT", "EKLE", "TUT"])

    def test_midas_crypto_positions_follow_the_rule_or_stay_on_radar(self) -> None:
        btc = crypto_position_decision({"decision_code": "TUT", "trend_target_pct": 60, "trend_prev_target_pct": 60,
                                        "score": 40, "chandelier_stop": 1.0})
        self.assertEqual((btc.action_code, btc.action_label, btc.trailing_stop), ("TUT", "🔵 TUT", None))
        self.assertIn("hedef %60", btc.reason)
        sol = crypto_position_decision({"decision_code": "RADAR", "trend_target_pct": None, "score": 71,
                                        "chandelier_stop": 9.5})
        self.assertEqual((sol.action_code, sol.trailing_stop), ("RADAR", 9.5))
        self.assertEqual(crypto_position_decision(None).action_code, "RADAR")

if __name__ == "__main__":
    unittest.main()
