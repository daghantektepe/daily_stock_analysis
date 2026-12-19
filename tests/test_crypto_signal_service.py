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
    UNPROVEN_SIGNAL_NOTE,
    CryptoSignalService,
    _classify_oi_regime,
    score_crypto_asset,
)
from src.services.midas_portfolio_service import MidasPortfolioService, normalize_midas_symbol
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

        out_kripto, kb = rep_svc.handle_command("/kripto")
        self.assertIn("105 Coin Tarandı", out_kripto)
        self.assertIn("Çekirdek Majörler", out_kripto)
        self.assertIn("Sıra Dışı Hareketler", out_kripto)
        self.assertIn(UNPROVEN_SIGNAL_NOTE, out_kripto)
        self.assertIsNotNone(kb)

        out_sig, _ = rep_svc.handle_command("/kripto sinyaller")
        self.assertIn("AL / EKLE Sinyalleri", out_sig)
        self.assertIn(UNPROVEN_SIGNAL_NOTE, out_sig)

        with patch("src.services.crypto_signal_service.CryptoIntelligenceFetcher", return_value=mock_fetcher):
            out_btc, _ = rep_svc.handle_command("/kripto BTC")
            self.assertIn("5-Sütun Puan Dağılımı", out_btc)
            self.assertIn("Türev & Akıllı Para (3-Borsa)", out_btc)
            self.assertIn(UNPROVEN_SIGNAL_NOTE, out_btc)

        # Portfolio & /portfoy picks up live crypto price from crypto_analysis_history!
        out_pf, _ = rep_svc.handle_command("/portfoy")
        self.assertIn("BTC-USD", out_pf)
        self.assertIn("Kripto Portföy", out_pf)
        self.assertIn(UNPROVEN_SIGNAL_NOTE, out_pf)


if __name__ == "__main__":
    unittest.main()
