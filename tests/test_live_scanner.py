# -*- coding: utf-8 -*-
"""Tests for the deterministic live scanner service and HTTP/WebSocket API."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.deps import get_config_dep, get_database_manager
from api.v1.endpoints import live_scanner
from src.services.live_scanner_service import (
    LiveScannerHub,
    MAX_POSITION_ALLOCATION_PCT,
    compute_bar_indicators,
    compute_conservative_sizing,
    evaluate_candidate_rules,
)


def _synthetic_uptrend_bars(count: int = 40, base: float = 100.0) -> list[dict[str, float]]:
    bars: list[dict[str, float]] = []
    price = base
    for idx in range(count):
        # Gentle steady uptrend with small pullback on last 2 bars so bias_ma5 stays inside [-1.5%, +3.0%]
        step = 0.6 if idx < count - 2 else -0.15
        price = round(price + step, 4)
        bars.append(
            {
                "open": price - 0.3,
                "high": price + 1.2,
                "low": price - 1.2,
                "close": price,
                "volume": 1000.0 + (idx * 25.0),
            }
        )
    return bars


def test_compute_bar_indicators_and_conservative_sizing_caps_position_at_15pct() -> None:
    bars = _synthetic_uptrend_bars(40, 100.0)
    ind = compute_bar_indicators(bars)
    assert ind["bars_count"] == 40
    assert ind["close"] is not None and ind["ma20"] is not None
    assert ind["close"] > ind["ma20"]
    assert ind["atr14"] is not None and ind["atr14"] > 0
    assert ind["rsi14"] is not None and 40.0 <= ind["rsi14"] <= 85.0

    # Very tight ATR would normally imply a huge position for 1% risk, so hard 15% cap must clamp it
    sizing_us = compute_conservative_sizing(
        price=100.0,
        atr14=0.4,
        market="us",
        equity_base=10_000.0,
        risk_pct=1.0,
    )
    assert sizing_us["position_pct"] is not None
    assert sizing_us["position_pct"] <= MAX_POSITION_ALLOCATION_PCT
    assert sizing_us["one_way_cost_bps"] == 10.0
    assert sizing_us["roundtrip_cost_bps"] == 20.0
    assert sizing_us["quantity"] == 15.0  # $1,500 / $100 floored to integer shares

    sizing_tr = compute_conservative_sizing(
        price=300.0,
        atr14=8.0,
        market="tr",
        equity_base=100_000.0,
        risk_pct=1.0,
    )
    assert sizing_tr["one_way_cost_bps"] == 25.0
    assert sizing_tr["roundtrip_cost_bps"] == 50.0


def test_evaluate_candidate_rules_passes_clean_pullback_and_filters_violations() -> None:
    ind = {
        "bars_count": 45,
        "close": 105.0,
        "pct_chg": 0.4,
        "ma5": 104.2,
        "ma20": 101.0,
        "ma60": 96.0,
        "bias_ma5_pct": 0.77,
        "rsi14": 56.0,
        "atr14": 2.0,
        "atr_pct": 1.9,
        "volume_ratio": 1.25,
    }
    clean = evaluate_candidate_rules(
        symbol="AAPL",
        market="us",
        currency="USD",
        indicators=ind,
        regime_ok=True,
        benchmark_symbol="SPY",
        min_reward_risk=1.4,
    )
    assert clean["setup"] == "trend_pullback"
    assert clean["verdict"] == "PASS"
    assert clean["filter_reasons"] == []
    assert clean["sizing"]["position_pct"] <= MAX_POSITION_ALLOCATION_PCT

    blocked = evaluate_candidate_rules(
        symbol="BTCUSDT",
        market="crypto",
        currency="USDT",
        indicators={**ind, "bias_ma5_pct": 6.4, "rsi14": 78.0},
        regime_ok=False,
        benchmark_symbol="BTCUSDT",
        spread_bps=28.5,
        max_spread_bps=15.0,
        ai_signal={"action": "watch", "downgrade_reasons": ["risk_agent_veto_buy"]},
    )
    assert blocked["verdict"] == "FILTERED"
    reasons = blocked["filter_reasons"]
    assert "regime_risk_off:BTCUSDT" in reasons
    assert any(r.startswith("bias_ma5_chasing:") for r in reasons)
    assert any(r.startswith("rsi_overheated:") for r in reasons)
    assert any(r.startswith("spread_exceeds_cap:") for r in reasons)
    assert "ai_gate_downgraded:risk_agent_veto_buy" in reasons


def test_live_scanner_hub_ws_ingest_and_fastapi_routes() -> None:
    hub = LiveScannerHub(symbols=("BTCUSDT", "ETHUSDT"))
    sym1 = hub.ingest_ws_payload(
        {
            "stream": "btcusdt@bookTicker",
            "data": {"s": "BTCUSDT", "b": "95000.00", "a": "95009.50"},
        }
    )
    sym2 = hub.ingest_ws_payload(
        {
            "stream": "btcusdt@miniTicker",
            "data": {"s": "BTCUSDT", "c": "95005.00", "o": "93000.00", "q": "1250000000"},
        }
    )
    assert sym1 == "BTCUSDT"
    assert sym2 == "BTCUSDT"
    tick = hub._ticks["BTCUSDT"]
    assert tick.bid == 95000.0
    assert tick.ask == 95009.5
    assert tick.spread_bps == 1.0
    assert tick.change_24h_pct is not None and tick.change_24h_pct > 2.0

    fake_cfg = SimpleNamespace(
        stock_list=["AAPL", "THYAO.IS"],
        alpaca_paper=True,
        alpaca_auto_execute=False,
        binance_testnet=True,
        binance_auto_execute=False,
        signal_reliability_gate_enabled=True,
    )
    fake_bars = {
        "AAPL": (_synthetic_uptrend_bars(40, 200.0), "2026-11-27"),
        "THYAO.IS": (_synthetic_uptrend_bars(40, 300.0), "2026-11-27"),
        "SPY": (_synthetic_uptrend_bars(60, 500.0), "2026-11-27"),
        "XU100.IS": (_synthetic_uptrend_bars(60, 9500.0), "2026-11-27"),
    }

    app = FastAPI()
    app.include_router(live_scanner.router, prefix="/api/v1/scanner")
    app.dependency_overrides[get_config_dep] = lambda: fake_cfg
    app.dependency_overrides[get_database_manager] = lambda: object()

    with patch.object(live_scanner, "get_live_scanner_hub", return_value=hub), \
         patch.object(hub, "_load_bulk_daily_bars", return_value=fake_bars), \
         patch.object(hub, "_fetch_crypto_klines_cached", return_value=_synthetic_uptrend_bars(60, 94000.0)), \
         patch.object(hub, "refresh_crypto_rest_quotes", return_value=None), \
         patch.object(hub, "_load_active_ai_signals_map", return_value=({}, [])), \
         patch.object(hub, "_load_walkforward_verdicts", return_value=[]), \
         patch.object(hub, "_load_forward_validation_summary", return_value=[]), \
         patch("src.services.live_scanner_service.PaperTradingService") as mock_pt, \
         patch("src.services.live_scanner_service.evaluate_signal_outcomes", return_value={"hit": 2, "miss": 6}):
        mock_pt.return_value.get_summary.return_value = {
            "positions": [],
            "trade_count": 0,
            "closed_count": 0,
            "win_rate_pct": None,
            "totals_by_currency": {},
        }
        client = TestClient(app)

        snap = client.get("/api/v1/scanner/snapshot?refresh_crypto=false")
        assert snap.status_code == 200
        body = snap.json()
        assert body["scanner_meta"]["llm_in_hot_loop"] is False
        assert body["safety_locks"]["live_orders_blocked"] is True
        assert body["stage_counts"]["scanned_total"] == 4  # 2 crypto + 2 watchlist
        assert "filter_reason_summary" in body

        scan_resp = client.post(
            "/api/v1/scanner/scan",
            json={"refresh_crypto": False, "max_spread_bps": 12.0, "min_reward_risk": 1.4},
        )
        assert scan_resp.status_code == 200

        # WebSocket rejects unauthenticated client when ADMIN_AUTH_ENABLED=true
        with patch.object(live_scanner, "is_auth_enabled", return_value=True):
            try:
                with client.websocket_connect("/api/v1/scanner/ws") as ws:
                    ws.receive_json()
                    raise AssertionError("Expected unauthorized WebSocket close")
            except Exception:
                pass

        # WebSocket streams immediate tick frame when auth is disabled
        with patch.object(live_scanner, "is_auth_enabled", return_value=False), \
             patch.object(hub, "_run_ws_loop", return_value=None):
            with client.websocket_connect("/api/v1/scanner/ws") as ws:
                first_msg = ws.receive_json()
                assert first_msg["type"] == "crypto_ticks"
                assert any(t["symbol"] == "BTCUSDT" for t in first_msg["ticks"])
