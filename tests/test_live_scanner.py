# -*- coding: utf-8 -*-
"""Live rule-based crypto scanner: pipeline, risk filters, paper fills, persistence, feed."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
import pandas as pd
import pytest

from src.services import live_scanner as ls
from src.services.live_scanner import (
    LiveScanner,
    Quote,
    ScannerBusyError,
    ScannerSettings,
    ScannerStore,
    run_cycle,
    terminal_snapshot,
)

T0 = 1_800_000_000.0  # fixed clock


class FakeFeed:
    def __init__(self, prices: Dict[str, float], *, spread_bps: float = 2.0, volume: float = 1e9) -> None:
        self.prices = dict(prices)
        self.spread_bps = spread_bps
        self.volume = volume
        self.now = T0
        self.bars: Dict[str, List[Dict[str, Any]]] = {}
        self.fail_quotes: set = set()
        self.fail_daily = False

    def quotes(self, assets):
        out = {}
        for a in assets:
            if a in self.fail_quotes or a not in self.prices:
                out[a] = RuntimeError("HTTP 503")
                continue
            mid = self.prices[a]
            half = mid * self.spread_bps / 20_000.0
            out[a] = Quote(asset=a, bid=mid - half, ask=mid + half, ts=self.now, source="websocket")
        return out

    def stats_24h(self, asset):
        return {"quote_volume_usdt": self.volume}

    def daily_closes(self, assets):
        if self.fail_daily:
            raise RuntimeError("binance down")
        return pd.DataFrame()

    def hourly_bars(self, asset, limit):
        return self.bars.get(asset, [])


@pytest.fixture()
def weights(monkeypatch):
    """Stub the validated rule's output (it has its own tests); the scanner logic is under test here."""
    current: Dict[str, float] = {}

    def fake_targets(prices, config):
        return {a: {"weight": current.get(a, 0.0), "date": "2026-11-27", "above": []} for a in config.assets}

    monkeypatch.setattr(ls, "current_targets", fake_targets)
    return current


SETTINGS = ScannerSettings(trade_assets=("BTC-USD", "ETH-USD"), watch_assets=("BTC-USD", "ETH-USD", "SOL-USD"),
                           capital_usdt=10_000.0, fee_bps=10.0)


def _trades(events):
    return [e for e in events if e["kind"] == "trade"]


def test_buys_only_the_trend_weight_at_the_ask_with_fee(weights) -> None:
    weights.update({"BTC-USD": 0.6})
    feed = FakeFeed({"BTC-USD": 60_000.0, "ETH-USD": 1_600.0, "SOL-USD": 70.0})
    state, events = run_cycle(feed, SETTINGS, now=T0)
    (trade,) = _trades(events)
    data = trade["data"]
    assert data["side"] == "buy" and data["asset"] == "BTC-USD"
    assert data["notional"] == pytest.approx(0.6 * 5_000.0)  # 60 % of BTC's half of the capital
    assert data["price"] == pytest.approx(60_006.0)  # paid the ask, not the mid
    assert data["fee"] == pytest.approx(3.0)  # 10 bps
    assert data["slippage_bps"] == pytest.approx(1.0, abs=1e-6)
    assert state["cash"] == pytest.approx(7_000.0)
    assert state["positions"]["BTC-USD"]["weight_applied"] == 0.6
    counts = state["last_cycle"]["counts"]
    assert counts["scanned"] == 3 and counts["executed"] == 1


def test_price_drift_without_signal_change_never_trades(weights) -> None:
    weights.update({"BTC-USD": 0.6})
    feed = FakeFeed({"BTC-USD": 60_000.0, "ETH-USD": 1_600.0, "SOL-USD": 70.0})
    state, _ = run_cycle(feed, SETTINGS, now=T0)
    feed.prices["BTC-USD"] = 90_000.0  # +50 %, weight unchanged
    feed.now = T0 + 86_400
    state, events = run_cycle(feed, SETTINGS, state, now=T0 + 86_400)
    assert _trades(events) == []
    btc = next(r for r in state["last_cycle"]["rows"] if r["asset"] == "BTC-USD")
    assert btc["decision"] == "hold" and "sinyal değişmedi" in btc["reason"]


def test_weight_decrease_sells_the_changed_part_and_zero_exits(weights) -> None:
    weights.update({"BTC-USD": 0.6})
    feed = FakeFeed({"BTC-USD": 60_000.0, "ETH-USD": 1_600.0, "SOL-USD": 70.0})
    state, _ = run_cycle(feed, SETTINGS, now=T0)
    qty0 = state["positions"]["BTC-USD"]["qty"]

    weights["BTC-USD"] = 0.2
    feed.now = T0 + 86_400
    state, events = run_cycle(feed, SETTINGS, state, now=T0 + 86_400)
    (sell,) = _trades(events)
    assert sell["data"]["side"] == "sell"
    assert sell["data"]["qty"] == pytest.approx(qty0 * (0.4 / 0.6), rel=1e-6)
    assert state["positions"]["BTC-USD"]["weight_applied"] == 0.2

    weights["BTC-USD"] = 0.0
    feed.spread_bps = 80.0  # wide spread must not trap an exit
    feed.now = T0 + 2 * 86_400
    state, events = run_cycle(feed, SETTINGS, state, now=T0 + 2 * 86_400)
    (exit_trade,) = _trades(events)
    assert exit_trade["data"]["side"] == "sell"
    assert terminal_snapshot(state, [], SETTINGS)["positions"] == {}


def test_kill_switch_blocks_new_buys_but_allows_exits(weights) -> None:
    weights.update({"BTC-USD": 1.0})
    feed = FakeFeed({"BTC-USD": 60_000.0, "ETH-USD": 1_600.0, "SOL-USD": 70.0})
    state, _ = run_cycle(feed, SETTINGS, now=T0)
    state["equity_peak"] = 20_000.0  # pretend we were up a lot: now -50 %
    weights["ETH-USD"] = 1.0
    feed.now = T0 + 86_400
    state, events = run_cycle(feed, SETTINGS, state, now=T0 + 86_400)
    assert state["kill_switch"] is True
    assert any(e["kind"] == "kill_switch" for e in events)
    eth = next(r for r in state["last_cycle"]["rows"] if r["asset"] == "ETH-USD")
    assert eth["decision"] == "blocked" and "kayıp sigortası" in eth["reason"]
    weights["BTC-USD"] = 0.0
    feed.now = T0 + 2 * 86_400
    state, events = run_cycle(feed, SETTINGS, state, now=T0 + 2 * 86_400)
    assert [t["data"]["side"] for t in _trades(events)] == ["sell"]


def test_cooldown_blocks_rebuy_within_hours(weights) -> None:
    weights.update({"BTC-USD": 0.4})
    feed = FakeFeed({"BTC-USD": 60_000.0, "ETH-USD": 1_600.0, "SOL-USD": 70.0})
    state, _ = run_cycle(feed, SETTINGS, now=T0)
    weights["BTC-USD"] = 0.8
    feed.now = T0 + 3600
    state, events = run_cycle(feed, SETTINGS, state, now=T0 + 3600)
    btc = next(r for r in state["last_cycle"]["rows"] if r["asset"] == "BTC-USD")
    assert _trades(events) == [] and "bekleme süresi" in btc["reason"]
    feed.now = T0 + 7 * 3600
    state, events = run_cycle(feed, SETTINGS, state, now=T0 + 7 * 3600)
    assert [t["data"]["side"] for t in _trades(events)] == ["buy"]


def test_filters_block_entries_with_written_reasons(weights) -> None:
    weights.update({"BTC-USD": 1.0, "ETH-USD": 1.0, "SOL-USD": 1.0})
    feed = FakeFeed({"BTC-USD": 60_000.0, "ETH-USD": 1_600.0, "SOL-USD": 70.0}, spread_bps=50.0)
    state, events = run_cycle(feed, SETTINGS, now=T0)
    rows = {r["asset"]: r for r in state["last_cycle"]["rows"]}
    assert _trades(events) == []
    assert "geniş fiyat farkı" in rows["BTC-USD"]["reason"]
    assert rows["SOL-USD"]["reason"] == "doğrulanmamış varlık (yalnız izleme)"

    feed = FakeFeed({"BTC-USD": 60_000.0, "ETH-USD": 1_600.0, "SOL-USD": 70.0}, volume=1e6)
    state, _ = run_cycle(feed, SETTINGS, now=T0)
    assert "düşük hacim" in {r["asset"]: r for r in state["last_cycle"]["rows"]}["ETH-USD"]["reason"]


def test_unvalidated_asset_is_never_traded_even_in_strong_trend(weights) -> None:
    weights.update({"SOL-USD": 1.0})
    feed = FakeFeed({"BTC-USD": 60_000.0, "ETH-USD": 1_600.0, "SOL-USD": 70.0})
    state = None
    for day in range(3):
        feed.now = T0 + day * 86_400
        state, events = run_cycle(feed, SETTINGS, state, now=T0 + day * 86_400)
        assert _trades(events) == []
    assert "SOL-USD" not in terminal_snapshot(state, [], SETTINGS)["positions"]


def test_stale_quote_and_missing_data_are_reported_not_traded(weights) -> None:
    weights.update({"BTC-USD": 1.0, "ETH-USD": 1.0})
    feed = FakeFeed({"BTC-USD": 60_000.0, "ETH-USD": 1_600.0, "SOL-USD": 70.0})
    feed.now = T0 - 600  # quotes 10 minutes old
    feed.fail_quotes = {"ETH-USD"}
    state, events = run_cycle(feed, SETTINGS, now=T0)
    rows = {r["asset"]: r for r in state["last_cycle"]["rows"]}
    assert _trades(events) == []
    assert rows["BTC-USD"]["reason"].startswith("bayat fiyat")
    assert rows["ETH-USD"]["reason"].startswith("veri yok")

    feed = FakeFeed({"BTC-USD": 60_000.0, "ETH-USD": 1_600.0, "SOL-USD": 70.0})
    feed.fail_daily = True
    state, events = run_cycle(feed, SETTINGS, now=T0)
    assert _trades(events) == [] and any(e["kind"] == "error" for e in events)


def _bars(closes, volumes):
    return [
        {"open_time_ms": i * 3_600_000, "high": c * 1.001, "low": c * 0.999, "close": c, "volume": v,
         "close_time_ms": (i + 1) * 3_600_000 - 1}
        for i, (c, v) in enumerate(zip(closes, volumes))
    ]


def test_observational_breakout_is_logged_scored_and_never_traded(weights) -> None:
    feed = FakeFeed({"BTC-USD": 60_000.0, "ETH-USD": 1_600.0, "SOL-USD": 70.0})
    feed.bars["SOL-USD"] = _bars([70.0] * 24 + [75.0], [100.0] * 24 + [400.0])
    state, events = run_cycle(feed, SETTINGS, now=T0)
    assert any(e["kind"] == "observation" for e in events)
    assert _trades(events) == []
    state, events = run_cycle(feed, SETTINGS, state, now=T0 + 60)
    assert not any(e["kind"] == "observation" for e in events)  # same bar is recorded once

    feed.prices["SOL-USD"] = 77.0
    feed.now = T0 + 25 * 3600
    state, events = run_cycle(feed, SETTINGS, state, now=T0 + 25 * 3600)
    (result,) = [e for e in events if e["kind"] == "observation_result"]
    assert result["data"]["return_pct"] == pytest.approx(10.0, rel=1e-3)
    stats = ls.observation_stats(state)["breakout_1h"]
    assert stats["resolved"] == 1 and stats["avg_return_pct"] == pytest.approx(10.0, rel=1e-3)
    assert stats["enough_evidence"] is False
    assert ls.RULES["breakout_1h"]["evidence"] == "observational"


def test_real_trend_rule_integration_without_stub() -> None:
    """End to end with the validated current_targets on synthetic closes."""
    days = pd.date_range("2025-01-01", periods=300, freq="D")
    up = pd.Series(np.linspace(100, 200, 300), index=days)
    down = pd.Series(np.linspace(200, 100, 300), index=days)

    class Feed(FakeFeed):
        def daily_closes(self, assets):
            return pd.DataFrame({"BTC-USD": up, "ETH-USD": down, "SOL-USD": up})

    state, events = run_cycle(Feed({"BTC-USD": 200.0, "ETH-USD": 100.0, "SOL-USD": 200.0}), SETTINGS, now=T0)
    rows = {r["asset"]: r for r in state["last_cycle"]["rows"]}
    assert rows["BTC-USD"]["trend_weight"] == 1.0 and rows["BTC-USD"]["decision"] == "buy"
    assert rows["ETH-USD"]["trend_weight"] == 0.0 and rows["ETH-USD"]["decision"] == "hold"


def test_store_persists_trims_and_locks(tmp_path: Path, weights, monkeypatch) -> None:
    weights.update({"BTC-USD": 0.6})
    store = ScannerStore(tmp_path)
    scanner = LiveScanner(FakeFeed({"BTC-USD": 60_000.0, "ETH-USD": 1_600.0, "SOL-USD": 70.0}), SETTINGS, store)
    snap = scanner.run_once(now=T0)
    assert snap["ok"] and snap["trade_count"] == 1 and snap["mode"] == "paper"
    assert json.loads(store.state_path.read_text(encoding="utf-8"))["cycles"] == 1
    assert any(e["kind"] == "trade" for e in store.tail_events())

    store.lock_path.write_text("123", encoding="utf-8")
    with pytest.raises(ScannerBusyError):
        scanner.run_once(now=T0 + 60)
    old = time.time() - 3600
    os.utime(store.lock_path, (old, old))  # stale lock from a crashed process is taken over
    assert scanner.run_once(now=T0 + 120)["cycles"] == 2

    monkeypatch.setattr(ls, "MAX_EVENTS_KEPT", 10)
    store.append_events([{"ts": "x", "kind": "decision", "message": str(i)} for i in range(50)])
    assert len(store.events_path.read_text(encoding="utf-8").splitlines()) == 10

    archived = store.archive_state()
    assert archived is not None and archived.exists() and store.load_state() is None


def test_empty_snapshot_explains_how_to_start(tmp_path: Path) -> None:
    snap = LiveScanner(FakeFeed({}), SETTINGS, ScannerStore(tmp_path)).snapshot()
    assert snap["ok"] is False and "scripts/live_scanner.py once" in snap["message"]
    assert snap["locks"]["execution"] == "paper"


def test_scanner_never_touches_order_endpoints() -> None:
    root = Path(__file__).resolve().parents[1]
    for rel in ("src/services/live_scanner.py", "src/services/live_scanner_feed.py", "src/services/scanner_proof_gates.py",
                "scripts/live_scanner.py"):
        text = (root / rel).read_text(encoding="utf-8")
        for forbidden in ("place_market_order", "submit_paper_order", "submit_paper_orders", "_sign_params", "signed=True"):
            assert forbidden not in text, f"{rel} references {forbidden}"


def test_format_scanner_weekly_line_reports_gate_progress() -> None:
    from datetime import datetime, timezone

    from src.services.live_scanner import format_scanner_weekly_line

    state = {
        "created_at": "2026-12-01T00:00:00+00:00",
        "capital_usdt": 10000.0,
        "cash": 10000.0,
        "kill_switch": False,
        "trades": [],
        "observations": [],
        "last_cycle": {"equity": 10000.0, "benchmark_value": 9800.0},
    }
    line = format_scanner_weekly_line(
        state, fee_bps=10.0, now=datetime(2026, 12, 13, tzinfo=timezone.utc),
    )
    assert "özsermaye $10,000.00 (%+0.00)" in line
    assert "BTC al-tut %-2.00" in line
    assert "işlem 0" in line
    assert "dolum yok" in line
    assert "kayıp sigortası kapalı" in line
    assert "breakout_1h 0/30" in line
    assert "12/60 gün, 0/10 dolum (collecting)" in line
    assert format_scanner_weekly_line(None) == ""


def test_proof_gates_are_read_only_and_report_progress(tmp_path: Path) -> None:
    from datetime import datetime, timezone

    from src.services import scanner_proof_gates as pg

    now = datetime(2026, 12, 1, tzinfo=timezone.utc)
    assert pg.scanner_stage1_gate(None, 10.0, now)["status"] == "not_started"
    state = {"created_at": "2026-11-28T00:00:00+00:00", "trades": [{"slippage_bps": 1.0}, {"slippage_bps": 3.0}]}
    gate = pg.scanner_stage1_gate(state, 10.0, now)
    assert (gate["days_running"], gate["fills"], gate["avg_cost_bps"], gate["status"]) == (3, 2, 12.0, "collecting")
    assert gate["min_fills"] == 10
    old_start = "2026-09-01T00:00:00+00:00"  # 91 days before ``now``
    cheap = [{"slippage_bps": 2.0}] * 10
    expensive = [{"slippage_bps": 9.0}] * 10
    # One expensive fill is not a verdict: the cost check waits for the minimum sample.
    assert pg.scanner_stage1_gate({**state, "trades": [{"slippage_bps": 9.0}]}, 10.0, now)["status"] == "collecting"
    # 60 days elapsed while the rule sat in cash: the gate must not pass without fills.
    assert pg.scanner_stage1_gate({"created_at": old_start, "trades": []}, 10.0, now)["status"] == "waiting_fills"
    assert pg.scanner_stage1_gate({"created_at": old_start, "trades": cheap[:9]}, 10.0, now)["status"] == "waiting_fills"
    assert pg.scanner_stage1_gate({**state, "trades": expensive}, 10.0, now)["status"] == "fail_cost"
    assert pg.scanner_stage1_gate({**state, "trades": cheap}, 10.0, now)["status"] == "collecting"
    assert pg.scanner_stage1_gate({"created_at": old_start, "trades": cheap}, 10.0, now)["status"] == "pass"

    reg = tmp_path / "forward_validation.json"
    reg.write_text(json.dumps({"strategies": {"paa": {"frozen_date": "2026-11-20", "fingerprint": {"sha256": "87e22a6b3559ff"}}}}))
    history = [{"nav": 9995.0}, {"nav": 10010.0}, {"nav": 10050.0}]
    (tmp_path / "quant_paa.json").write_text(json.dumps({"label": "PAA", "initial_capital": 10000.0, "history": history}))
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    (fw,) = pg.frozen_forward_progress(reg)
    assert (fw["fingerprint"], fw["forward_days"], fw["forward_return_pct"]) == ("87e22a6b3559", 2, 0.5)
    assert pg.frozen_forward_progress(tmp_path / "missing.json") == []

    (tmp_path / "signal_walkforward_latest.json").write_text(json.dumps(
        {"universe": "us_etf", "out_of_sample": {"verdict": "FAIL", "directional_samples": 41}}))
    assert pg.walkforward_verdicts(tmp_path)[0] == {
        "universe": "us_etf", "benchmark": None, "verdict": "FAIL", "directional_samples": 41,
        "precision_10d_pct": None, "profit_factor_net": None,
    }
    before["signal_walkforward_latest.json"] = (tmp_path / "signal_walkforward_latest.json").read_bytes()
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir()} == before  # nothing written

    # Freezing strategies or scoring signals has side effects; the poll path must never do it.
    source = (Path(__file__).resolve().parents[1] / "src/services/scanner_proof_gates.py").read_text(encoding="utf-8")
    for forbidden in ("run_forward_validation", "evaluate_signal_outcomes", "freeze(", "requests"):
        assert forbidden not in source


def test_stream_message_parsing_and_rest_fallback() -> None:
    from src.services.live_scanner_feed import BinanceMarketFeed, BinanceQuoteStream

    stream = BinanceQuoteStream(["BTC-USD", "ETH-USD"])
    stream.handle_message(json.dumps({"stream": "btcusdt@bookTicker", "data": {"s": "BTCUSDT", "b": "100.0", "a": "100.2"}}))
    quote = stream.latest("BTC-USD")
    assert quote.source == "websocket" and quote.mid == pytest.approx(100.1)

    class Client:
        def get_book_ticker(self, asset):
            return {"bid": 1600.0, "ask": 1600.5}

    feed = BinanceMarketFeed(client=Client(), stream=stream)  # type: ignore[arg-type]
    quotes = feed.quotes(["BTC-USD", "ETH-USD"])
    assert quotes["BTC-USD"].source == "websocket"
    assert quotes["ETH-USD"].source == "rest"  # no stream quote yet
    stream._quotes["BTC-USD"].ts -= 120  # stale stream quote -> REST
    assert feed.quotes(["BTC-USD"])["BTC-USD"].source == "rest"


def test_binance_public_data_falls_back_to_official_mirror_on_451() -> None:
    from src.brokers.binance.client import BINANCE_PUBLIC_DATA_URL, BinanceClient

    class Resp:
        def __init__(self, status, payload):
            self.status_code, self._payload, self.text = status, payload, json.dumps(payload)

        def json(self):
            return self._payload

    class Session:
        def __init__(self):
            self.urls = []

        def request(self, method, url, **kwargs):
            self.urls.append(url)
            if url.startswith("https://api.binance.com"):
                return Resp(451, {"msg": "restricted location"})
            return Resp(200, {"bidPrice": "10", "askPrice": "10.1", "bidQty": "1", "askQty": "1"})

    session = Session()
    client = BinanceClient(session=session)  # type: ignore[arg-type]
    assert client.get_book_ticker("BTC-USD")["ask"] == 10.1
    assert client.public_data_url == BINANCE_PUBLIC_DATA_URL
    client.get_book_ticker("ETH-USD")
    assert session.urls[-1].startswith(BINANCE_PUBLIC_DATA_URL)  # no second round-trip to the blocked host
    assert len(session.urls) == 3


def test_scanner_api_terminal_scan_and_busy(tmp_path: Path, weights, monkeypatch) -> None:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from api.v1.endpoints import scanner as endpoint

    monkeypatch.setattr(ls, "DEFAULT_STATE_DIR", tmp_path)
    monkeypatch.setattr(ScannerSettings, "from_config", classmethod(lambda cls, config=None: SETTINGS))
    feed = FakeFeed({"BTC-USD": 60_000.0, "ETH-USD": 1_600.0, "SOL-USD": 70.0})
    feed.now = time.time()
    monkeypatch.setattr(endpoint, "_shared_feed", lambda: feed)
    app = FastAPI()
    app.include_router(endpoint.router, prefix="/api/v1/scanner")
    client = TestClient(app)

    empty = client.get("/api/v1/scanner/terminal").json()
    assert empty["ok"] is False and empty["mode"] == "paper"

    weights.update({"BTC-USD": 0.6})
    body = client.post("/api/v1/scanner/scan").json()
    assert body["ok"] is True and body["trade_count"] == 1 and body["transport"] == "rest"
    assert body["rows"][0]["asset"] == "BTC-USD" and body["counts"]["executed"] == 1
    assert body["locks"]["execution"] == "paper"

    snap = client.get("/api/v1/scanner/terminal?events=5").json()
    assert snap["cycles"] == 1 and len(snap["events"]) <= 5

    (tmp_path / ".cycle.lock").write_text("1", encoding="utf-8")
    assert client.post("/api/v1/scanner/scan").status_code == 409
