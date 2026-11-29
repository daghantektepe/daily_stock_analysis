# -*- coding: utf-8 -*-
"""Deterministic multi-market live scanner and 6-stage pipeline engine.

Design principles (zero LLM in the hot loop, zero mock data):
1. SCANNER: Streams 24/7 Binance Spot bookTicker/miniTicker over WebSocket
   (with transparent REST fallback) + scans all watchlist equities/ETFs from
   SQLite ``stock_daily`` in a single bulk SQL query.
2. GATE FILTER: Applies explicit, fail-closed deterministic rules (regime,
   MA5/MA20 alignment, anti-chasing BIAS <= 5%, RSI overheat, spread cap,
   R/R >= 1.5, and AI SignalReliabilityGate veto alignment).
3. ATR SIZER: Sizes positions conservatively (1% equity risk per trade, hard
   15% max position cap, explicit market commission + slippage bps).
4. EXECUTOR: Surfaces real safety-lock status (Alpaca Paper, Binance Testnet,
   auto_execute=false) without ever submitting unauthorized live orders.
5. LOGGER: Aggregates real scanner transitions, SignalReliabilityGate
   downgrades, and ``broker_audit.jsonl`` events.
6. EQUITY & PROOF GATE: Exposes live paper ledger P&L, 8/30 prospective signal
   sample progress, multi-universe OOS walk-forward verdicts, and 120-day
   frozen forward validation status.
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
import time
from collections import deque
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Deque, Dict, List, Mapping, Optional, Sequence, Set, Tuple

import requests
from sqlalchemy import and_, select

from src.brokers.base import read_broker_audit_tail
from src.brokers.binance.client import BINANCE_SPOT_MAINNET_URL
from src.config import Config, get_config
from src.quant.data_loader import DEFAULT_CACHE_DIR
from src.services.decision_signal_service import DecisionSignalService
from src.services.paper_trading_benchmark import evaluate_signal_outcomes
from src.services.paper_trading_service import PaperTradingService
from src.storage import DatabaseManager, StockDaily

logger = logging.getLogger(__name__)

CRYPTO_STREAM_SYMBOLS: Tuple[str, ...] = (
    "BTCUSDT",
    "ETHUSDT",
    "SOLUSDT",
    "BNBUSDT",
    "XRPUSDT",
    "AVAXUSDT",
    "LINKUSDT",
    "DOGEUSDT",
)

BINANCE_WS_COMBINED_BASE = "wss://stream.binance.com:9443/stream?streams="
DEFAULT_REFERENCE_EQUITY_USD = 10_000.0
DEFAULT_RISK_PER_TRADE_PCT = 1.0
MAX_POSITION_ALLOCATION_PCT = 15.0
DEFAULT_MAX_CRYPTO_SPREAD_BPS = 15.0
DEFAULT_MIN_REWARD_RISK = 1.5
KLINES_CACHE_TTL_SECONDS = 300.0


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _safe_float(value: Any) -> Optional[float]:
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    return num if math.isfinite(num) else None


def _round_opt(value: Optional[float], digits: int = 4) -> Optional[float]:
    if value is None or not math.isfinite(value):
        return None
    return round(value, digits)


def infer_symbol_market(code: str) -> Tuple[str, str]:
    """Return (market, currency) for a symbol code."""
    upper = str(code or "").strip().upper()
    if upper.endswith(".IS"):
        return "tr", "TRY"
    if upper.endswith("USDT") or upper.endswith("-USD"):
        return "crypto", "USDT" if upper.endswith("USDT") else "USD"
    if upper.isdigit() and len(upper) == 6:
        return "cn", "CNY"
    return "us", "USD"


def compute_bar_indicators(bars: Sequence[Mapping[str, Any]]) -> Dict[str, Optional[float]]:
    """Compute deterministic MA5/MA20/MA60, RSI14, ATR14, BIAS_MA5, and volume ratio."""
    closes: List[float] = []
    highs: List[float] = []
    lows: List[float] = []
    volumes: List[float] = []

    for row in bars:
        c = _safe_float(row.get("close"))
        if c is None or c <= 0:
            continue
        h = _safe_float(row.get("high")) or c
        l = _safe_float(row.get("low")) or c
        v = _safe_float(row.get("volume")) or 0.0
        closes.append(c)
        highs.append(max(h, c))
        lows.append(min(l, c))
        volumes.append(max(0.0, v))

    n = len(closes)
    if n == 0:
        return {
            "bars_count": 0,
            "close": None,
            "pct_chg": None,
            "ma5": None,
            "ma20": None,
            "ma50": None,
            "ma60": None,
            "bias_ma5_pct": None,
            "rsi14": None,
            "atr14": None,
            "atr_pct": None,
            "volume_ratio": None,
        }

    last_close = closes[-1]
    prev_close = closes[-2] if n >= 2 else None
    pct_chg = ((last_close / prev_close) - 1.0) * 100.0 if (prev_close and prev_close > 0) else 0.0

    ma5 = sum(closes[-5:]) / 5.0 if n >= 5 else None
    ma20 = sum(closes[-20:]) / 20.0 if n >= 20 else None
    ma50 = sum(closes[-50:]) / 50.0 if n >= 50 else None
    ma60 = sum(closes[-60:]) / 60.0 if n >= 60 else None
    bias_ma5_pct = ((last_close - ma5) / ma5) * 100.0 if (ma5 and ma5 > 0) else None

    rsi14: Optional[float] = None
    if n >= 15:
        gains: List[float] = []
        losses: List[float] = []
        for idx in range(n - 14, n):
            diff = closes[idx] - closes[idx - 1]
            gains.append(max(0.0, diff))
            losses.append(max(0.0, -diff))
        avg_gain = sum(gains) / 14.0
        avg_loss = sum(losses) / 14.0
        if avg_loss == 0:
            rsi14 = 100.0 if avg_gain > 0 else 50.0
        else:
            rs = avg_gain / avg_loss
            rsi14 = 100.0 - (100.0 / (1.0 + rs))

    atr14: Optional[float] = None
    if n >= 15:
        trs: List[float] = []
        for idx in range(n - 14, n):
            prev_c = closes[idx - 1]
            tr = max(
                highs[idx] - lows[idx],
                abs(highs[idx] - prev_c),
                abs(lows[idx] - prev_c),
            )
            trs.append(tr)
        atr14 = sum(trs) / 14.0
    atr_pct = (atr14 / last_close) * 100.0 if (atr14 and last_close > 0) else None

    vol_ratio: Optional[float] = None
    if n >= 6 and volumes[-1] > 0:
        prior_avg = sum(volumes[-6:-1]) / 5.0
        if prior_avg > 0:
            vol_ratio = volumes[-1] / prior_avg

    return {
        "bars_count": n,
        "close": last_close,
        "pct_chg": pct_chg,
        "ma5": ma5,
        "ma20": ma20,
        "ma50": ma50,
        "ma60": ma60,
        "bias_ma5_pct": bias_ma5_pct,
        "rsi14": rsi14,
        "atr14": atr14,
        "atr_pct": atr_pct,
        "volume_ratio": vol_ratio,
    }


def compute_conservative_sizing(
    *,
    price: Optional[float],
    atr14: Optional[float],
    market: str,
    equity_base: float = DEFAULT_REFERENCE_EQUITY_USD,
    risk_pct: float = DEFAULT_RISK_PER_TRADE_PCT,
    max_alloc_pct: float = MAX_POSITION_ALLOCATION_PCT,
    explicit_stop: Optional[float] = None,
    explicit_target: Optional[float] = None,
) -> Dict[str, Optional[float]]:
    """Compute conservative ATR stop/target, R/R, and capped position size."""
    one_way_bps = 25.0 if market == "tr" else 10.0
    roundtrip_bps = one_way_bps * 2.0

    if price is None or price <= 0 or atr14 is None or atr14 <= 0:
        return {
            "stop_loss": None,
            "take_profit": None,
            "reward_risk_ratio": None,
            "position_pct": 0.0,
            "notional_amount": 0.0,
            "quantity": 0.0,
            "max_loss_amount": 0.0,
            "one_way_cost_bps": one_way_bps,
            "roundtrip_cost_bps": roundtrip_bps,
        }

    default_stop = price - (2.0 * atr14)
    default_target = price + (3.0 * atr14)

    stop_loss = (
        explicit_stop
        if (explicit_stop is not None and 0 < explicit_stop < price)
        else default_stop
    )
    take_profit = (
        explicit_target
        if (explicit_target is not None and explicit_target > price)
        else default_target
    )

    risk_per_unit = price - stop_loss
    reward_per_unit = take_profit - price
    if risk_per_unit <= 0 or stop_loss <= 0:
        return {
            "stop_loss": _round_opt(stop_loss, 4),
            "take_profit": _round_opt(take_profit, 4),
            "reward_risk_ratio": None,
            "position_pct": 0.0,
            "notional_amount": 0.0,
            "quantity": 0.0,
            "max_loss_amount": 0.0,
            "one_way_cost_bps": one_way_bps,
            "roundtrip_cost_bps": roundtrip_bps,
        }

    # Deduct round-trip transaction cost/slippage from effective reward and add to risk
    cost_per_unit = price * (roundtrip_bps / 10_000.0)
    eff_reward = max(0.0, reward_per_unit - cost_per_unit)
    eff_risk = risk_per_unit + cost_per_unit
    rr_ratio = eff_reward / eff_risk if eff_risk > 0 else 0.0

    risk_budget = equity_base * (max(0.1, risk_pct) / 100.0)
    raw_qty = risk_budget / eff_risk
    raw_notional = raw_qty * price
    capped_notional = min(raw_notional, equity_base * (max_alloc_pct / 100.0))
    final_qty = capped_notional / price
    alloc_pct = (capped_notional / equity_base) * 100.0 if equity_base > 0 else 0.0
    max_loss = final_qty * eff_risk

    qty_digits = 4 if market == "crypto" else 0
    if qty_digits == 0:
        final_qty = float(math.floor(final_qty))
        capped_notional = final_qty * price
        alloc_pct = (capped_notional / equity_base) * 100.0 if equity_base > 0 else 0.0
        max_loss = final_qty * eff_risk

    price_digits = 4 if price < 10 else 2
    return {
        "stop_loss": _round_opt(stop_loss, price_digits),
        "take_profit": _round_opt(take_profit, price_digits),
        "reward_risk_ratio": _round_opt(rr_ratio, 2),
        "position_pct": _round_opt(alloc_pct, 2),
        "notional_amount": _round_opt(capped_notional, 2),
        "quantity": _round_opt(final_qty, qty_digits),
        "max_loss_amount": _round_opt(max_loss, 2),
        "one_way_cost_bps": one_way_bps,
        "roundtrip_cost_bps": roundtrip_bps,
    }


def evaluate_candidate_rules(
    *,
    symbol: str,
    market: str,
    currency: str,
    indicators: Mapping[str, Any],
    regime_ok: bool,
    benchmark_symbol: str,
    spread_bps: Optional[float] = None,
    max_spread_bps: float = DEFAULT_MAX_CRYPTO_SPREAD_BPS,
    min_reward_risk: float = DEFAULT_MIN_REWARD_RISK,
    ai_signal: Optional[Mapping[str, Any]] = None,
    last_bar_date: Optional[str] = None,
    equity_base: float = DEFAULT_REFERENCE_EQUITY_USD,
) -> Dict[str, Any]:
    """Run deterministic Stage 1 (Scanner) -> Stage 2 (Gate Filter) -> Stage 3 (Sizer)."""
    bars_count = int(indicators.get("bars_count") or 0)
    close = _safe_float(indicators.get("close"))
    pct_chg = _safe_float(indicators.get("pct_chg"))
    ma5 = _safe_float(indicators.get("ma5"))
    ma20 = _safe_float(indicators.get("ma20"))
    ma60 = _safe_float(indicators.get("ma60"))
    bias_ma5 = _safe_float(indicators.get("bias_ma5_pct"))
    rsi14 = _safe_float(indicators.get("rsi14"))
    atr14 = _safe_float(indicators.get("atr14"))
    atr_pct = _safe_float(indicators.get("atr_pct"))
    vol_ratio = _safe_float(indicators.get("volume_ratio"))

    # Stage 1: Deterministic Setup Detection
    setup = "none"
    if (
        close is not None
        and ma5 is not None
        and ma20 is not None
        and close > ma20
        and ma5 >= ma20
    ):
        if bias_ma5 is not None and -1.5 <= bias_ma5 <= 3.0 and (rsi14 is None or 42.0 <= rsi14 <= 68.0):
            setup = "trend_pullback"
        elif (pct_chg or 0.0) >= 0.8 and (vol_ratio is None or vol_ratio >= 1.15) and (bias_ma5 or 0.0) <= 5.0:
            setup = "momentum_breakout"
        else:
            setup = "uptrend_extended"
    elif rsi14 is not None and rsi14 < 32.0 and close is not None and ma60 is not None and close > ma60:
        setup = "oversold_watch"

    explicit_stop = _safe_float((ai_signal or {}).get("stop_loss"))
    explicit_target = _safe_float((ai_signal or {}).get("take_profit"))
    sizing = compute_conservative_sizing(
        price=close,
        atr14=atr14,
        market=market,
        equity_base=equity_base,
        explicit_stop=explicit_stop,
        explicit_target=explicit_target,
    )

    # Stage 2: Fail-Closed Gate Filter
    filter_reasons: List[str] = []
    if bars_count < 22 or close is None or atr14 is None or atr14 <= 0:
        filter_reasons.append("insufficient_bars_or_atr")
    if not regime_ok:
        filter_reasons.append(f"regime_risk_off:{benchmark_symbol}")
    if close is not None and ma20 is not None and close <= ma20:
        filter_reasons.append("price_below_ma20")
    elif ma5 is not None and ma20 is not None and ma5 < ma20:
        filter_reasons.append("ma5_below_ma20")
    if setup not in {"trend_pullback", "momentum_breakout"}:
        filter_reasons.append(f"setup_not_actionable:{setup}")
    if bias_ma5 is not None and bias_ma5 > 5.0:
        filter_reasons.append(f"bias_ma5_chasing:{bias_ma5:.2f}%")
    if rsi14 is not None and rsi14 > 72.0:
        filter_reasons.append(f"rsi_overheated:{rsi14:.1f}")
    if spread_bps is not None and spread_bps > max_spread_bps:
        filter_reasons.append(f"spread_exceeds_cap:{spread_bps:.1f}bps")

    rr = _safe_float(sizing.get("reward_risk_ratio"))
    if rr is None or rr < min_reward_risk:
        filter_reasons.append(
            f"net_rr_below_{min_reward_risk:.1f}:{rr:.2f}" if rr is not None else "net_rr_unavailable"
        )
    if (sizing.get("quantity") or 0.0) <= 0:
        filter_reasons.append("zero_sized_quantity")

    ai_action = str((ai_signal or {}).get("action") or "").strip().lower() or None
    ai_downgrade = (ai_signal or {}).get("downgrade_reasons") or []
    if ai_action in {"sell", "reduce", "avoid"}:
        filter_reasons.append(f"ai_signal_opposing:{ai_action}")
    if ai_downgrade:
        filter_reasons.append(f"ai_gate_downgraded:{ai_downgrade[0]}")

    # Deduplicate preserving order
    dedup_reasons = list(dict.fromkeys(filter_reasons))
    verdict = "PASS" if len(dedup_reasons) == 0 else "FILTERED"

    # Deterministic conviction score (0-100) for ranking
    score = 50.0
    if close and ma20 and close > ma20:
        score += 12.0
    if ma5 and ma20 and ma5 >= ma20:
        score += 8.0
    if setup in {"trend_pullback", "momentum_breakout"}:
        score += 12.0
    if regime_ok:
        score += 8.0
    if rr is not None and rr >= min_reward_risk:
        score += min(10.0, (rr - min_reward_risk) * 8.0)
    score -= min(45.0, len(dedup_reasons) * 11.0)
    score = max(5.0, min(99.0, round(score, 1)))

    price_digits = 4 if (close is not None and close < 10) else 2
    return {
        "symbol": symbol,
        "market": market,
        "currency": currency,
        "setup": setup,
        "verdict": verdict,
        "score": score,
        "price": _round_opt(close, price_digits),
        "pct_chg": _round_opt(pct_chg, 2),
        "spread_bps": _round_opt(spread_bps, 2),
        "ma5": _round_opt(ma5, price_digits),
        "ma20": _round_opt(ma20, price_digits),
        "bias_ma5_pct": _round_opt(bias_ma5, 2),
        "rsi14": _round_opt(rsi14, 1),
        "atr14": _round_opt(atr14, price_digits),
        "atr_pct": _round_opt(atr_pct, 2),
        "volume_ratio": _round_opt(vol_ratio, 2),
        "bars_count": bars_count,
        "last_bar_date": last_bar_date,
        "benchmark": benchmark_symbol,
        "regime_ok": regime_ok,
        "filter_reasons": dedup_reasons,
        "sizing": sizing,
        "ai_signal": dict(ai_signal) if ai_signal else None,
    }


@dataclass
class LiveCryptoTick:
    symbol: str
    bid: float
    ask: float
    last_price: float
    spread_bps: float
    change_24h_pct: Optional[float] = None
    quote_volume_24h: Optional[float] = None
    updated_at: str = field(default_factory=_now_iso)
    tick_count: int = 1
    transport: str = "binance_ws"

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class LiveScannerHub:
    """Shared process-level coordinator for live Binance WS streaming and multi-market scans."""

    def __init__(self, symbols: Sequence[str] = CRYPTO_STREAM_SYMBOLS) -> None:
        self.crypto_symbols: Tuple[str, ...] = tuple(dict.fromkeys(s.upper() for s in symbols))
        self._ticks: Dict[str, LiveCryptoTick] = {}
        self._klines_cache: Dict[str, Tuple[float, List[Dict[str, float]]]] = {}
        self._logs: Deque[Dict[str, Any]] = deque(maxlen=80)
        self._clients: Set[asyncio.Queue] = set()
        self._ws_task: Optional[asyncio.Task] = None
        self._transport_status: str = "idle"
        self._transport_error: Optional[str] = None
        self._total_ws_messages: int = 0
        self._session = requests.Session()
        self._log_event("SYSTEM", "info", "HUB", "Deterministik 6 aşamalı canlı tarayıcı hazır (0 LLM gecikmesi).")

    def _log_event(self, stage: str, level: str, symbol: str, message: str) -> None:
        self._logs.appendleft(
            {
                "timestamp": _now_iso(),
                "stage": stage,
                "level": level,
                "symbol": symbol,
                "message": message,
            }
        )

    def _fetch_crypto_klines_cached(self, symbol: str) -> List[Dict[str, float]]:
        now_mono = time.monotonic()
        cached = self._klines_cache.get(symbol)
        if cached and (now_mono - cached[0]) < KLINES_CACHE_TTL_SECONDS:
            return cached[1]
        try:
            resp = self._session.get(
                f"{BINANCE_SPOT_MAINNET_URL}/api/v3/klines",
                params={"symbol": symbol, "interval": "1h", "limit": 65},
                timeout=5.0,
            )
            resp.raise_for_status()
            raw = resp.json()
            bars = [
                {
                    "open": float(k[1]),
                    "high": float(k[2]),
                    "low": float(k[3]),
                    "close": float(k[4]),
                    "volume": float(k[5]),
                }
                for k in raw
                if isinstance(k, list) and len(k) >= 6
            ]
            if bars:
                self._klines_cache[symbol] = (now_mono, bars)
            return bars
        except Exception as exc:  # noqa: BLE001 - fail-open on public klines
            logger.debug("[live-scanner] klines fetch skipped for %s: %s", symbol, exc)
            return cached[1] if cached else []

    def refresh_crypto_rest_quotes(self) -> None:
        """Seed or refresh crypto quotes via public Binance REST (used on cold snapshot or WS fallback)."""
        symbols_json = json.dumps(list(self.crypto_symbols), separators=(",", ":"))
        try:
            bt_resp = self._session.get(
                f"{BINANCE_SPOT_MAINNET_URL}/api/v3/ticker/bookTicker",
                params={"symbols": symbols_json},
                timeout=6.0,
            )
            bt_resp.raise_for_status()
            t24_resp = self._session.get(
                f"{BINANCE_SPOT_MAINNET_URL}/api/v3/ticker/24hr",
                params={"symbols": symbols_json},
                timeout=6.0,
            )
            t24_map: Dict[str, Dict[str, Any]] = {}
            if t24_resp.ok:
                for item in t24_resp.json():
                    if isinstance(item, dict) and item.get("symbol"):
                        t24_map[str(item["symbol"]).upper()] = item

            now_str = _now_iso()
            for item in bt_resp.json():
                if not isinstance(item, dict):
                    continue
                sym = str(item.get("symbol") or "").upper()
                bid = _safe_float(item.get("bidPrice"))
                ask = _safe_float(item.get("askPrice"))
                if not sym or bid is None or ask is None or bid <= 0 or ask < bid:
                    continue
                mid = (bid + ask) / 2.0
                spread_bps = ((ask - bid) / mid) * 10_000.0 if mid > 0 else 0.0
                t24 = t24_map.get(sym) or {}
                last_p = _safe_float(t24.get("lastPrice")) or mid
                chg_pct = _safe_float(t24.get("priceChangePercent"))
                qvol = _safe_float(t24.get("quoteVolume"))
                prev = self._ticks.get(sym)
                self._ticks[sym] = LiveCryptoTick(
                    symbol=sym,
                    bid=bid,
                    ask=ask,
                    last_price=last_p,
                    spread_bps=round(spread_bps, 2),
                    change_24h_pct=_round_opt(chg_pct, 2),
                    quote_volume_24h=_round_opt(qvol, 0),
                    updated_at=now_str,
                    tick_count=(prev.tick_count + 1) if prev else 1,
                    transport="binance_ws" if self._transport_status == "ws_connected" else "binance_rest",
                )
            if self._transport_status != "ws_connected":
                self._transport_status = "rest_active"
                self._transport_error = None
        except Exception as exc:  # noqa: BLE001
            self._transport_error = str(exc)
            if not self._ticks:
                self._transport_status = "offline"
            logger.warning("[live-scanner] Binance REST seed failed: %s", exc)

    def ingest_ws_payload(self, payload: Mapping[str, Any]) -> Optional[str]:
        """Process a single combined-stream Binance WebSocket JSON frame."""
        stream_name = str(payload.get("stream") or "")
        data = payload.get("data")
        if not isinstance(data, Mapping):
            return None
        sym = str(data.get("s") or "").upper()
        if sym not in self.crypto_symbols:
            return None

        prev = self._ticks.get(sym)
        now_str = _now_iso()

        if stream_name.endswith("@bookTicker") or ("b" in data and "a" in data and "c" not in data):
            bid = _safe_float(data.get("b"))
            ask = _safe_float(data.get("a"))
            if bid is None or ask is None or bid <= 0 or ask < bid:
                return None
            mid = (bid + ask) / 2.0
            spread_bps = round(((ask - bid) / mid) * 10_000.0, 2) if mid > 0 else 0.0
            self._ticks[sym] = LiveCryptoTick(
                symbol=sym,
                bid=bid,
                ask=ask,
                last_price=prev.last_price if (prev and prev.last_price > 0) else mid,
                spread_bps=spread_bps,
                change_24h_pct=prev.change_24h_pct if prev else None,
                quote_volume_24h=prev.quote_volume_24h if prev else None,
                updated_at=now_str,
                tick_count=(prev.tick_count + 1) if prev else 1,
                transport="binance_ws",
            )
            self._total_ws_messages += 1
            return sym

        if stream_name.endswith("@miniTicker") or "c" in data:
            close = _safe_float(data.get("c"))
            open_p = _safe_float(data.get("o"))
            qvol = _safe_float(data.get("q"))
            if close is None or close <= 0:
                return None
            chg = ((close / open_p) - 1.0) * 100.0 if (open_p and open_p > 0) else (prev.change_24h_pct if prev else None)
            bid = prev.bid if prev else close
            ask = prev.ask if prev else close
            spread_bps = prev.spread_bps if prev else 0.0
            self._ticks[sym] = LiveCryptoTick(
                symbol=sym,
                bid=bid,
                ask=ask,
                last_price=close,
                spread_bps=spread_bps,
                change_24h_pct=_round_opt(chg, 2),
                quote_volume_24h=_round_opt(qvol, 0),
                updated_at=now_str,
                tick_count=(prev.tick_count + 1) if prev else 1,
                transport="binance_ws",
            )
            self._total_ws_messages += 1
            return sym

        return None

    async def subscribe(self) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue(maxsize=8)
        self._clients.add(queue)
        if self._ws_task is None or self._ws_task.done():
            self._ws_task = asyncio.create_task(self._run_ws_loop())
        return queue

    def unsubscribe(self, queue: asyncio.Queue) -> None:
        self._clients.discard(queue)
        if not self._clients and self._ws_task is not None and not self._ws_task.done():
            self._ws_task.cancel()

    async def _broadcast(self, event: Dict[str, Any]) -> None:
        for q in list(self._clients):
            if q.full():
                try:
                    q.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            try:
                q.put_nowait(event)
            except asyncio.QueueFull:
                pass

    async def _run_ws_loop(self) -> None:
        import websockets

        streams = "/".join(
            [f"{s.lower()}@bookTicker/{s.lower()}@miniTicker" for s in self.crypto_symbols]
        )
        url = f"{BINANCE_WS_COMBINED_BASE}{streams}"
        await asyncio.to_thread(self.refresh_crypto_rest_quotes)

        while self._clients:
            try:
                async with websockets.connect(
                    url,
                    ping_interval=20,
                    ping_timeout=20,
                    close_timeout=3,
                    max_size=524_288,
                ) as ws:
                    self._transport_status = "ws_connected"
                    self._transport_error = None
                    self._log_event(
                        "SCANNER",
                        "info",
                        "BINANCE_WS",
                        f"Canlı WebSocket akışı bağlandı ({len(self.crypto_symbols)} parite, bookTicker+miniTicker).",
                    )
                    last_push = 0.0
                    while self._clients:
                        raw = await asyncio.wait_for(ws.recv(), timeout=15.0)
                        frame = json.loads(raw)
                        if isinstance(frame, dict):
                            self.ingest_ws_payload(frame)
                        now_m = time.monotonic()
                        if now_m - last_push >= 1.0:
                            last_push = now_m
                            await self._broadcast(self.build_ws_tick_frame())
            except asyncio.CancelledError:
                self._transport_status = "idle"
                raise
            except Exception as exc:  # noqa: BLE001
                self._transport_status = "rest_fallback"
                self._transport_error = str(exc)[:160]
                self._log_event(
                    "SCANNER",
                    "warning",
                    "BINANCE_WS",
                    f"WS kesildi, REST yedeğe geçildi: {self._transport_error}",
                )
                await asyncio.to_thread(self.refresh_crypto_rest_quotes)
                await self._broadcast(self.build_ws_tick_frame())
                await asyncio.sleep(3.0)

        self._transport_status = "idle"

    def build_ws_tick_frame(self) -> Dict[str, Any]:
        return {
            "type": "crypto_ticks",
            "timestamp": _now_iso(),
            "transport_status": self._transport_status,
            "transport_error": self._transport_error,
            "total_ws_messages": self._total_ws_messages,
            "ticks": [
                self._ticks[s].to_dict()
                for s in self.crypto_symbols
                if s in self._ticks
            ],
        }

    def _load_bulk_daily_bars(
        self,
        db_manager: DatabaseManager,
        codes: Sequence[str],
        days_back: int = 130,
    ) -> Dict[str, Tuple[List[Dict[str, Any]], Optional[str]]]:
        unique_codes = list(dict.fromkeys([c.strip() for c in codes if c and c.strip()]))
        if not unique_codes:
            return {}
        cutoff = date.today() - timedelta(days=days_back)
        grouped: Dict[str, List[Dict[str, Any]]] = {c: [] for c in unique_codes}
        latest_dates: Dict[str, Optional[str]] = {c: None for c in unique_codes}
        with db_manager.get_session() as session:
            rows = session.execute(
                select(StockDaily)
                .where(and_(StockDaily.code.in_(unique_codes), StockDaily.date >= cutoff))
                .order_by(StockDaily.code, StockDaily.date)
            ).scalars().all()
            for r in rows:
                grouped.setdefault(r.code, []).append(
                    {
                        "open": r.open,
                        "high": r.high,
                        "low": r.low,
                        "close": r.close,
                        "volume": r.volume,
                    }
                )
                latest_dates[r.code] = r.date.isoformat() if r.date else None
        return {code: (grouped.get(code, []), latest_dates.get(code)) for code in unique_codes}

    def _load_active_ai_signals_map(self) -> Tuple[Dict[str, Dict[str, Any]], List[Dict[str, Any]]]:
        sig_map: Dict[str, Dict[str, Any]] = {}
        gate_logs: List[Dict[str, Any]] = []
        try:
            res = DecisionSignalService().list_signals(limit=120, status="active")
            items = res.get("items") if isinstance(res, Mapping) else []
            for item in items or []:
                if not isinstance(item, Mapping):
                    continue
                code = str(item.get("stock_code") or "").strip().upper()
                if not code or code in sig_map:
                    continue
                meta = item.get("metadata") if isinstance(item.get("metadata"), Mapping) else {}
                rel_gate = meta.get("reliability_gate") if isinstance(meta.get("reliability_gate"), Mapping) else {}
                reasons = rel_gate.get("reasons") if isinstance(rel_gate.get("reasons"), list) else []
                sig_map[code] = {
                    "id": item.get("id"),
                    "action": item.get("action"),
                    "original_action": rel_gate.get("original_action") or item.get("action"),
                    "downgrade_reasons": [str(r) for r in reasons],
                    "confidence": item.get("confidence"),
                    "stop_loss": item.get("stop_loss"),
                    "take_profit": item.get("target_price"),
                    "created_at": str(item.get("created_at") or ""),
                }
                if reasons:
                    gate_logs.append(
                        {
                            "timestamp": str(item.get("created_at") or _now_iso()),
                            "stage": "GATE_FILTER",
                            "level": "warning",
                            "symbol": code,
                            "message": (
                                f"AI {rel_gate.get('original_action')} -> {item.get('action')} indirgendi: "
                                + ", ".join(str(r) for r in reasons[:3])
                            ),
                        }
                    )
        except Exception as exc:  # noqa: BLE001
            logger.debug("[live-scanner] active signals lookup skipped: %s", exc)
        return sig_map, gate_logs

    def _load_walkforward_verdicts(self) -> List[Dict[str, Any]]:
        files = (
            ("us_etf", DEFAULT_CACHE_DIR / "signal_walkforward_latest.json"),
            ("us_sectors", DEFAULT_CACHE_DIR / "signal_walkforward_us_sectors.json"),
            ("bist_liquid", DEFAULT_CACHE_DIR / "signal_walkforward_bist_liquid.json"),
        )
        out: List[Dict[str, Any]] = []
        for universe, path in files:
            if not path.is_file():
                continue
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
                oos = raw.get("out_of_sample") or {}
                out.append(
                    {
                        "universe": raw.get("universe") or universe,
                        "benchmark": raw.get("benchmark"),
                        "verdict": oos.get("verdict", "UNKNOWN"),
                        "directional_samples": oos.get("directional_samples", 0),
                        "precision_10d_pct": oos.get("precision_10d_pct"),
                        "profit_factor_net": oos.get("profit_factor_net"),
                        "max_drawdown_pct": oos.get("max_drawdown_pct"),
                    }
                )
            except Exception:  # noqa: BLE001
                continue
        return out

    def _load_forward_validation_summary(self) -> List[Dict[str, Any]]:
        try:
            from src.quant.forward_validation import run_forward_validation

            rows = run_forward_validation(update=False)
            return [
                {
                    "strategy_key": r.get("strategy_key"),
                    "label": r.get("label"),
                    "status": r.get("status"),
                    "frozen_date": r.get("frozen_date"),
                    "fingerprint": r.get("fingerprint"),
                    "forward_days": r.get("forward_days", 0),
                    "min_trading_days": (r.get("gate") or {}).get("min_trading_days", 120),
                    "forward_return_pct": r.get("forward_return_pct"),
                    "max_drawdown_pct": r.get("max_drawdown_pct"),
                }
                for r in (rows or [])
            ]
        except Exception as exc:  # noqa: BLE001
            logger.debug("[live-scanner] forward validation read skipped: %s", exc)
            return []

    def build_snapshot(
        self,
        *,
        config: Optional[Config] = None,
        db_manager: Optional[DatabaseManager] = None,
        refresh_crypto: bool = True,
        max_spread_bps: float = DEFAULT_MAX_CRYPTO_SPREAD_BPS,
        min_reward_risk: float = DEFAULT_MIN_REWARD_RISK,
    ) -> Dict[str, Any]:
        cfg = config or get_config()
        db = db_manager or DatabaseManager.get_instance()

        if refresh_crypto and (not self._ticks or self._transport_status != "ws_connected"):
            self.refresh_crypto_rest_quotes()

        watchlist = list(dict.fromkeys([c.strip() for c in (cfg.stock_list or []) if c and c.strip()]))
        query_codes = list(dict.fromkeys([*watchlist, "SPY", "XU100.IS"]))
        bar_map = self._load_bulk_daily_bars(db, query_codes)
        ai_signals, gate_logs = self._load_active_ai_signals_map()

        # Benchmark regime evaluation (price > MA50 when available, else MA20; fail-open only if benchmark missing? No: fail-closed!)
        spy_ind = compute_bar_indicators(bar_map.get("SPY", ([], None))[0])
        xu100_ind = compute_bar_indicators(bar_map.get("XU100.IS", ([], None))[0])
        btc_bars = self._fetch_crypto_klines_cached("BTCUSDT")
        btc_tick = self._ticks.get("BTCUSDT")
        if btc_tick and btc_bars:
            btc_bars = [*btc_bars[:-1], {**btc_bars[-1], "close": btc_tick.last_price}]
        btc_ind = compute_bar_indicators(btc_bars)

        def _is_regime_healthy(ind: Mapping[str, Any]) -> bool:
            c = _safe_float(ind.get("close"))
            anchor = _safe_float(ind.get("ma50")) or _safe_float(ind.get("ma20"))
            if c is None or anchor is None:
                return False
            return c >= anchor * 0.985  # allow 1.5% buffer around MA50/MA20 before hard risk-off

        us_regime_ok = _is_regime_healthy(spy_ind)
        tr_regime_ok = _is_regime_healthy(xu100_ind)
        crypto_regime_ok = _is_regime_healthy(btc_ind)

        paper_svc = PaperTradingService(db)
        paper_summary = paper_svc.get_summary(include_benchmarks=True)
        signal_outcomes = evaluate_signal_outcomes(db_manager=db)

        candidates: List[Dict[str, Any]] = []

        # 1. Evaluate 24/7 Live Crypto pairs
        for sym in self.crypto_symbols:
            tick = self._ticks.get(sym)
            klines = self._fetch_crypto_klines_cached(sym)
            if tick and klines:
                klines = [
                    *klines[:-1],
                    {
                        **klines[-1],
                        "close": tick.last_price,
                        "high": max(float(klines[-1]["high"]), tick.last_price),
                        "low": min(float(klines[-1]["low"]), tick.last_price),
                    },
                ]
            elif tick and not klines:
                klines = [{"open": tick.last_price, "high": tick.last_price, "low": tick.last_price, "close": tick.last_price, "volume": 0.0}]

            ind = compute_bar_indicators(klines)
            if tick and tick.change_24h_pct is not None:
                ind["pct_chg"] = tick.change_24h_pct
            cand = evaluate_candidate_rules(
                symbol=sym,
                market="crypto",
                currency="USDT",
                indicators=ind,
                regime_ok=crypto_regime_ok,
                benchmark_symbol="BTCUSDT",
                spread_bps=tick.spread_bps if tick else None,
                max_spread_bps=max_spread_bps,
                min_reward_risk=min_reward_risk,
                ai_signal=ai_signals.get(sym),
                last_bar_date=tick.updated_at if tick else None,
                equity_base=DEFAULT_REFERENCE_EQUITY_USD,
            )
            candidates.append(cand)

        # 2. Evaluate Watchlist Equities & ETFs
        for code in watchlist:
            bars, last_date = bar_map.get(code, ([], None))
            market, currency = infer_symbol_market(code)
            if market == "tr":
                bench_sym, reg_ok = "XU100.IS", tr_regime_ok
            elif market == "crypto":
                bench_sym, reg_ok = "BTCUSDT", crypto_regime_ok
            else:
                bench_sym, reg_ok = "SPY", us_regime_ok

            ind = compute_bar_indicators(bars)
            cand = evaluate_candidate_rules(
                symbol=code,
                market=market,
                currency=currency,
                indicators=ind,
                regime_ok=reg_ok,
                benchmark_symbol=bench_sym,
                spread_bps=None,
                max_spread_bps=max_spread_bps,
                min_reward_risk=min_reward_risk,
                ai_signal=ai_signals.get(code.upper()),
                last_bar_date=last_date,
                equity_base=DEFAULT_REFERENCE_EQUITY_USD,
            )
            candidates.append(cand)

        # Sort: PASS first, then by score desc
        candidates.sort(key=lambda item: (0 if item["verdict"] == "PASS" else 1, -float(item["score"])))

        passed = [c for c in candidates if c["verdict"] == "PASS"]
        filtered = [c for c in candidates if c["verdict"] != "PASS"]

        # Aggregate top filter reasons
        reason_counts: Dict[str, int] = {}
        for item in filtered:
            for r in item.get("filter_reasons") or []:
                bucket = r.split(":", 1)[0]
                reason_counts[bucket] = reason_counts.get(bucket, 0) + 1

        audit_entries = read_broker_audit_tail(limit=15)
        audit_logs = [
            {
                "timestamp": str(a.get("timestamp") or _now_iso()),
                "stage": "EXECUTOR_AUDIT",
                "level": "info" if a.get("status") == "ok" else "warning",
                "symbol": str((a.get("details") or {}).get("symbol") or a.get("broker_id") or "BROKER").upper(),
                "message": f"[{a.get('broker_id')}] {a.get('action')} -> {a.get('status')}",
            }
            for a in audit_entries
        ]

        combined_logs = [*list(self._logs)[:20], *gate_logs[:20], *audit_logs[:15]]
        combined_logs.sort(key=lambda x: str(x.get("timestamp") or ""), reverse=True)

        alpaca_paper = bool(getattr(cfg, "alpaca_paper", True))
        alpaca_auto = bool(getattr(cfg, "alpaca_auto_execute", False))
        binance_testnet = bool(getattr(cfg, "binance_testnet", True))
        binance_auto = bool(getattr(cfg, "binance_auto_execute", False))
        rel_gate_on = bool(getattr(cfg, "signal_reliability_gate_enabled", True))

        safety_locks = {
            "alpaca_paper": alpaca_paper,
            "alpaca_auto_execute": alpaca_auto,
            "binance_testnet": binance_testnet,
            "binance_auto_execute": binance_auto,
            "signal_reliability_gate_enabled": rel_gate_on,
            "live_orders_blocked": (alpaca_paper or not alpaca_auto) and (binance_testnet or not binance_auto),
            "max_position_pct_cap": MAX_POSITION_ALLOCATION_PCT,
            "risk_per_trade_pct": DEFAULT_RISK_PER_TRADE_PCT,
            "max_crypto_spread_bps": max_spread_bps,
            "min_reward_risk": min_reward_risk,
        }

        walkforward = self._load_walkforward_verdicts()
        forward_val = self._load_forward_validation_summary()

        return {
            "generated_at": _now_iso(),
            "scanner_meta": {
                "transport_status": self._transport_status,
                "transport_error": self._transport_error,
                "ws_clients": len(self._clients),
                "total_ws_messages": self._total_ws_messages,
                "llm_in_hot_loop": False,
                "regimes": {
                    "us_spy_ok": us_regime_ok,
                    "tr_xu100_ok": tr_regime_ok,
                    "crypto_btc_ok": crypto_regime_ok,
                    "spy_close": _round_opt(_safe_float(spy_ind.get("close")), 2),
                    "xu100_close": _round_opt(_safe_float(xu100_ind.get("close")), 2),
                    "btcusdt_close": _round_opt(_safe_float(btc_ind.get("close")), 2),
                },
            },
            "stage_counts": {
                "scanned_total": len(candidates),
                "crypto_stream_count": len(self.crypto_symbols),
                "watchlist_count": len(watchlist),
                "passed_count": len(passed),
                "filtered_count": len(filtered),
                "sized_ready_count": len(passed),
                "open_paper_positions": len(paper_summary.get("positions") or []),
                "audit_log_count": len(combined_logs),
            },
            "filter_reason_summary": reason_counts,
            "crypto_live": [
                self._ticks[s].to_dict()
                for s in self.crypto_symbols
                if s in self._ticks
            ],
            "candidates": candidates,
            "safety_locks": safety_locks,
            "proof_gates": {
                "paper_summary": {
                    "trade_count": paper_summary.get("trade_count", 0),
                    "open_count": len(paper_summary.get("positions") or []),
                    "closed_count": paper_summary.get("closed_count", 0),
                    "win_rate_pct": paper_summary.get("win_rate_pct"),
                    "totals_by_currency": paper_summary.get("totals_by_currency") or {},
                },
                "prospective_signals": {
                    "directional_completed": (signal_outcomes.get("hit", 0) or 0) + (signal_outcomes.get("miss", 0) or 0),
                    "min_required_samples": 30,
                    "hit_rate_pct": signal_outcomes.get("hit_rate_pct"),
                    "target_precision_pct": 80.0,
                    "weekly_watch_pct": (signal_outcomes.get("weekly_watch") or {}).get("watch_pct"),
                },
                "walkforward_oos": walkforward,
                "frozen_forward_120d": forward_val,
            },
            "recent_logs": combined_logs[:40],
        }


_GLOBAL_SCANNER_HUB: Optional[LiveScannerHub] = None


def get_live_scanner_hub() -> LiveScannerHub:
    global _GLOBAL_SCANNER_HUB
    if _GLOBAL_SCANNER_HUB is None:
        _GLOBAL_SCANNER_HUB = LiveScannerHub()
    return _GLOBAL_SCANNER_HUB
