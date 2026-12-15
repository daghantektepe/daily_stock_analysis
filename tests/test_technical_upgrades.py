# -*- coding: utf-8 -*-
"""Tests for universal OHLCV capital-flow proxy (A) and extended technical indicators (B)."""

from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from src.analyzer import AnalysisResult, GeminiAnalyzer, stabilize_decision_with_structure
from src.core.pipeline import StockAnalysisPipeline
from src.stock_analyzer import StockTrendAnalyzer, benchmark_for_stock


def _make_trend_df(n: int = 60, *, direction: str = "up", flat_tail: bool = False) -> pd.DataFrame:
    dates = pd.date_range("2026-09-01", periods=n, freq="B")
    closes = []
    price = 100.0
    for i in range(n):
        if flat_tail and i >= n - 20:
            price = price * 1.0002
        elif direction == "up":
            price = price * 1.006
        elif direction == "down":
            price = price * 0.994
        else:
            price = price * (1.002 if i % 2 == 0 else 0.9985)
        closes.append(price)

    rows = []
    for i, (dt, cl) in enumerate(zip(dates, closes)):
        if direction == "up" and not (flat_tail and i >= n - 20):
            # Strong close near high on heavier volume -> bullish CMF + OBV + MFI
            lo = cl * 0.985
            hi = cl * 1.002
            op = cl * 0.99
            vol = 2_000_000 + i * 25_000
        elif direction == "down":
            lo = cl * 0.998
            hi = cl * 1.015
            op = cl * 1.01
            vol = 2_000_000 + i * 25_000
        else:
            lo = cl * 0.998
            hi = cl * 1.002
            op = cl
            vol = 1_000_000
        rows.append(
            {
                "date": dt.strftime("%Y-%m-%d"),
                "open": round(op, 4),
                "high": round(hi, 4),
                "low": round(lo, 4),
                "close": round(cl, 4),
                "volume": vol,
            }
        )
    return pd.DataFrame(rows)


class TestUniversalCapitalFlowProxy(unittest.TestCase):
    def test_inflow_and_outflow_detected_from_ohlcv(self) -> None:
        analyzer = StockTrendAnalyzer()

        up_res = analyzer.analyze(_make_trend_df(60, direction="up"), "THYAO.IS")
        self.assertEqual(up_res.ohlcv_flow_bias, "inflow")
        self.assertIsNotNone(up_res.cmf_20)
        self.assertGreater(up_res.cmf_20, 0.05)
        self.assertIsNotNone(up_res.mfi_14)
        self.assertGreater(up_res.mfi_14, 55.0)
        self.assertGreater(up_res.obv_delta_5d, 0)

        down_res = analyzer.analyze(_make_trend_df(60, direction="down"), "ASELS.IS")
        self.assertEqual(down_res.ohlcv_flow_bias, "outflow")
        self.assertLess(down_res.cmf_20, -0.05)
        self.assertLess(down_res.obv_delta_5d, 0)

    def test_zero_volume_stays_unavailable(self) -> None:
        df = _make_trend_df(40, direction="up")
        df["volume"] = 0
        res = StockTrendAnalyzer().analyze(df, "TEST")
        self.assertEqual(res.ohlcv_flow_bias, "unavailable")

    def test_pipeline_enriches_unsupported_capital_flow_and_preserves_buy(self) -> None:
        analyzer = StockTrendAnalyzer()
        up_res = analyzer.analyze(_make_trend_df(60, direction="up"), "THYAO.IS")
        raw_ctx = {
            "capital_flow": {"status": "not_supported", "data": {}, "source_chain": []},
            "coverage": {"capital_flow": "not_supported"},
        }
        enriched = StockAnalysisPipeline._enrich_capital_flow_from_ohlcv(raw_ctx, up_res)
        self.assertEqual(enriched["capital_flow"]["status"], "ok")
        self.assertEqual(enriched["coverage"]["capital_flow"], "ok")
        self.assertEqual(enriched["capital_flow"]["data"]["stock_flow"]["flow_source"], "ohlcv_proxy")

        buy_result = AnalysisResult(
            code="THYAO.IS",
            name="Türk Hava Yolları",
            sentiment_score=82,
            trend_prediction="Boğa",
            operation_advice="Al",
            decision_type="buy",
            report_language="tr",
            current_price=up_res.current_price,
            dashboard={
                "core_conclusion": {"one_sentence": "Güçlü alım sinyali"},
                "data_perspective": {
                    "price_position": {
                        "current_price": up_res.current_price,
                        "support_level": up_res.current_price * 0.95,
                        "resistance_level": up_res.current_price * 1.12,
                    }
                },
            },
        )
        stabilize_decision_with_structure(buy_result, up_res, enriched)
        self.assertEqual(buy_result.decision_type, "buy")
        self.assertEqual(buy_result.operation_advice, "Al")
        self.assertGreaterEqual(buy_result.sentiment_score, 80)

    def test_pipeline_does_not_override_native_cn_capital_flow(self) -> None:
        analyzer = StockTrendAnalyzer()
        up_res = analyzer.analyze(_make_trend_df(60, direction="up"), "600519")
        native_ctx = {
            "capital_flow": {
                "status": "ok",
                "data": {"stock_flow": {"main_net_inflow": -999999}},
            }
        }
        res = StockAnalysisPipeline._enrich_capital_flow_from_ohlcv(native_ctx, up_res)
        self.assertEqual(res["capital_flow"]["data"]["stock_flow"]["main_net_inflow"], -999999)


class TestExtendedTechnicalIndicators(unittest.TestCase):
    def test_atr_adx_bollinger_weekly_and_relative_strength(self) -> None:
        self.assertEqual(benchmark_for_stock("THYAO.IS"), "XU100.IS")
        self.assertEqual(benchmark_for_stock("NVDA"), "SPY")
        self.assertIsNone(benchmark_for_stock("SPY"))

        stock_df = _make_trend_df(60, direction="up")
        bench_df = _make_trend_df(60, direction="flat")

        res = StockTrendAnalyzer().analyze(stock_df, "NVDA", benchmark_df=bench_df)
        self.assertIsNotNone(res.atr_14)
        self.assertGreater(res.atr_pct, 0)
        self.assertLess(res.suggested_stop_loss, res.current_price)
        self.assertGreater(res.suggested_take_profit, res.current_price)

        self.assertIsNotNone(res.adx_14)
        self.assertGreater(res.adx_14, 20.0)
        self.assertGreater(res.plus_di_14, res.minus_di_14)

        self.assertIsNotNone(res.bb_bandwidth_pct)
        self.assertIsNotNone(res.bb_pct_b)
        self.assertEqual(res.weekly_trend, "BULLISH")

        self.assertEqual(res.benchmark_code, "SPY")
        self.assertIsNotNone(res.rs_20d_diff)
        self.assertGreater(res.rs_20d_diff, 2.0)
        self.assertEqual(res.relative_strength_label, "OUTPERFORM")

        sq_res = StockTrendAnalyzer().analyze(_make_trend_df(60, direction="up", flat_tail=True), "NVDA")
        self.assertTrue(sq_res.bb_squeeze)

    def test_prompt_renders_extended_metrics_and_ohlcv_proxy_flow(self) -> None:
        with patch.object(GeminiAnalyzer, "_init_litellm", return_value=None):
            ga = GeminiAnalyzer()
        trend = StockTrendAnalyzer().analyze(_make_trend_df(60, direction="up"), "NVDA", benchmark_df=_make_trend_df(60, direction="flat")).to_dict()
        ctx = {
            "code": "NVDA",
            "stock_name": "NVIDIA",
            "date": "2026-12-15",
            "today": {"close": trend["current_price"], "ma5": trend["ma5"], "ma10": trend["ma10"], "ma20": trend["ma20"]},
            "trend_analysis": trend,
            "fundamental_context": {
                "capital_flow": {
                    "status": "ok",
                    "data": {
                        "stock_flow": {
                            "main_net_inflow": 18.5,
                            "inflow_5d": 1200000,
                            "inflow_10d": 2500000,
                            "cmf_20": 0.185,
                            "mfi_14": 71.2,
                            "flow_source": "ohlcv_proxy",
                            "flow_bias": "inflow",
                        }
                    },
                }
            },
        }
        prompt = ga._format_prompt(ctx, "NVIDIA", news_context=None)
        self.assertIn("OHLCV量价资金代理", prompt)
        self.assertIn("扩展技术与风控指标", prompt)
        self.assertIn("ATR(14)", prompt)
        self.assertIn("ADX(14)", prompt)
        self.assertIn("相对强弱(vs SPY)", prompt)


if __name__ == "__main__":
    unittest.main()
