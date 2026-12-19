# -*- coding: utf-8 -*-
"""Live rule-based crypto scanner: SCAN -> FILTER -> SIZE -> EXECUTE (paper) -> LOG -> EQUITY.

The scanner is the execution layer for a rule that already passed the tournament
(``crypto_trend_strategy.current_targets``: exposure to a coin is the share of its
50/100/150/200/250-day moving averages that the last *completed* daily close is
above). It does not invent a faster rule; what it adds is:

- live bid/ask prices (Binance WebSocket or REST) instead of daily closes, so the
  paper fills pay the real spread and the 0.1 % exchange fee;
- deterministic risk filters with a written reason for every decision;
- a drawdown kill switch that blocks new buys (exits stay allowed);
- observational rules (1h breakout with volume) that are logged and scored after
  24 hours but NEVER traded until they have evidence.

Execution is paper only. No order is ever sent to Binance or any broker from here;
``BINANCE_AUTO_EXECUTE`` / ``ALPACA_AUTO_EXECUTE`` are neither read nor changed.
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
import time
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Protocol, Sequence, Tuple

import pandas as pd

from src.services.crypto_trend_strategy import DEFAULT_ASSETS, TrendConfig, current_targets
from src.services.scanner_proof_gates import build_proof_gates

logger = logging.getLogger(__name__)

STATE_VERSION = 1
DEFAULT_STATE_DIR = Path("data") / "live_scanner"
DEFAULT_WATCH_ASSETS: Tuple[str, ...] = ("BTC-USD", "ETH-USD", "SOL-USD", "BNB-USD", "XRP-USD")
BENCHMARK_ASSET = "BTC-USD"
MAX_EVENTS_KEPT = 5000
MAX_EQUITY_POINTS = 2000
EQUITY_POINT_SECONDS = 900  # one equity point per 15 minutes
MAX_TRADES_KEPT = 500
MAX_OBSERVATIONS_KEPT = 500
LOCK_STALE_SECONDS = 300

# Rule registry: only "validated" rules may reach the executor.
RULES: Dict[str, Dict[str, str]] = {
    "trend_ensemble_daily": {
        "label": "Trend topluluğu (SMA 50-250, günlük)",
        "evidence": "validated",
        "note": "Turnuva OOS 2022+: CRYPTO_5SMA_ENSEMBLE PASS_SOLID, BTC 200G PASS_ELITE",
    },
    "breakout_1h": {
        "label": "Saatlik kırılım + hacim",
        "evidence": "observational",
        "note": "Kanıtsız: yalnız gözlemlenir, 24 saat sonra sonucu ölçülür, işleme girmez",
    },
}


class ScannerBusyError(RuntimeError):
    """Another scan cycle holds the lock."""


@dataclass(frozen=True)
class ScannerSettings:
    trade_assets: Tuple[str, ...] = tuple(DEFAULT_ASSETS)
    watch_assets: Tuple[str, ...] = DEFAULT_WATCH_ASSETS
    capital_usdt: float = 10_000.0
    fee_bps: float = 10.0
    max_spread_bps: float = 20.0
    min_quote_volume_usdt: float = 50_000_000.0
    min_order_usdt: float = 10.0
    cooldown_hours: float = 6.0
    max_drawdown_pct: float = 25.0
    stale_quote_seconds: float = 180.0
    breakout_lookback: int = 24
    breakout_volume_mult: float = 2.0
    observation_horizon_hours: float = 24.0
    interval_seconds: int = 60

    @property
    def all_assets(self) -> Tuple[str, ...]:
        return tuple(dict.fromkeys([*self.trade_assets, *self.watch_assets]))

    @classmethod
    def from_config(cls, config: Any = None) -> "ScannerSettings":
        if config is None:
            from src.config import get_config

            config = get_config()
        trade = tuple(str(a).upper() for a in (getattr(config, "crypto_trend_assets", None) or DEFAULT_ASSETS))
        watch = tuple(str(a).upper() for a in (getattr(config, "live_scanner_watch_assets", None) or DEFAULT_WATCH_ASSETS))
        return cls(
            trade_assets=trade,
            watch_assets=watch,
            capital_usdt=float(getattr(config, "live_scanner_capital", 10_000.0)),
            fee_bps=float(getattr(config, "live_scanner_fee_bps", 10.0)),
            max_spread_bps=float(getattr(config, "live_scanner_max_spread_bps", 20.0)),
            interval_seconds=int(getattr(config, "live_scanner_interval_seconds", 60)),
        )


@dataclass
class Quote:
    asset: str
    bid: float
    ask: float
    ts: float
    source: str = "rest"

    @property
    def mid(self) -> float:
        return (self.bid + self.ask) / 2.0 if self.bid > 0 and self.ask > 0 else max(self.bid, self.ask)

    @property
    def spread_bps(self) -> float:
        mid = self.mid
        return (self.ask - self.bid) / mid * 10_000.0 if mid > 0 else 0.0


class MarketFeed(Protocol):
    def quotes(self, assets: Sequence[str]) -> Dict[str, Any]: ...  # Quote or Exception per asset
    def stats_24h(self, asset: str) -> Dict[str, Any]: ...
    def daily_closes(self, assets: Sequence[str]) -> pd.DataFrame: ...
    def hourly_bars(self, asset: str, limit: int) -> List[Dict[str, Any]]: ...


# ---------------------------------------------------------------------------
# Persistence
# ---------------------------------------------------------------------------


class ScannerStore:
    """``state.json`` (atomic) + ``events.jsonl`` (append, trimmed) under ``data/live_scanner``."""

    def __init__(self, root: Optional[Path] = None) -> None:
        self.root = Path(root or DEFAULT_STATE_DIR)
        self.state_path = self.root / "state.json"
        self.events_path = self.root / "events.jsonl"
        self.lock_path = self.root / ".cycle.lock"

    def load_state(self) -> Optional[Dict[str, Any]]:
        if not self.state_path.is_file():
            return None
        try:
            data = json.loads(self.state_path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) and data.get("version") == STATE_VERSION else None
        except (OSError, ValueError) as exc:
            logger.warning("[live-scanner] unreadable state, starting fresh: %s", exc)
            return None

    def save_state(self, state: Dict[str, Any]) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=str(self.root), prefix=".state_", suffix=".json")
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(state, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, self.state_path)

    def append_events(self, events: Sequence[Dict[str, Any]]) -> None:
        if not events:
            return
        self.root.mkdir(parents=True, exist_ok=True)
        with self.events_path.open("a", encoding="utf-8") as fh:
            for event in events:
                fh.write(json.dumps(event, ensure_ascii=False) + "\n")
        try:
            lines = self.events_path.read_text(encoding="utf-8").splitlines()
            if len(lines) > int(MAX_EVENTS_KEPT * 1.2):
                self.events_path.write_text("\n".join(lines[-MAX_EVENTS_KEPT:]) + "\n", encoding="utf-8")
        except OSError as exc:
            logger.debug("[live-scanner] event trim skipped: %s", exc)

    def tail_events(self, limit: int = 200) -> List[Dict[str, Any]]:
        if not self.events_path.is_file():
            return []
        try:
            lines = self.events_path.read_text(encoding="utf-8").splitlines()[-max(1, int(limit)):]
        except OSError:
            return []
        out = []
        for line in lines:
            try:
                out.append(json.loads(line))
            except ValueError:
                continue
        return out

    def archive_state(self) -> Optional[Path]:
        if not self.state_path.is_file():
            return None
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        target = self.root / f"state.{stamp}.json"
        os.replace(self.state_path, target)
        if self.events_path.is_file():
            os.replace(self.events_path, self.root / f"events.{stamp}.jsonl")
        return target

    @contextmanager
    def cycle_lock(self) -> Iterator[None]:
        """Cross-process lock so the CLI loop and the web "scan now" never trade twice."""
        self.root.mkdir(parents=True, exist_ok=True)
        for _ in range(2):
            try:
                fd = os.open(str(self.lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                break
            except FileExistsError:
                try:
                    age = time.time() - self.lock_path.stat().st_mtime
                except OSError:
                    age = 0.0
                if age > LOCK_STALE_SECONDS:
                    try:
                        os.remove(self.lock_path)
                    except OSError:
                        pass
                    continue
                raise ScannerBusyError("Başka bir tarama turu çalışıyor.") from None
        else:
            raise ScannerBusyError("Tarama kilidi alınamadı.")
        try:
            os.write(fd, str(os.getpid()).encode("ascii"))
            os.close(fd)
            yield
        finally:
            try:
                os.remove(self.lock_path)
            except OSError:
                pass


# ---------------------------------------------------------------------------
# Pipeline
# ---------------------------------------------------------------------------


def new_state(settings: ScannerSettings, now: float) -> Dict[str, Any]:
    return {
        "version": STATE_VERSION,
        "created_at": _iso(now),
        "mode": "paper",
        "capital_usdt": float(settings.capital_usdt),
        "cash": float(settings.capital_usdt),
        "positions": {},
        "last_prices": {},
        "equity_peak": float(settings.capital_usdt),
        "kill_switch": False,
        "benchmark": {"asset": BENCHMARK_ASSET, "units": None, "start_price": None},
        "equity_curve": [],
        "trades": [],
        "observations": [],
        "cycles": 0,
        "last_cycle": None,
    }


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat(timespec="seconds")


def _equity(state: Dict[str, Any]) -> float:
    total = float(state["cash"])
    for asset, pos in state["positions"].items():
        price = float(state["last_prices"].get(asset) or pos.get("avg_price") or 0.0)
        total += float(pos.get("qty") or 0.0) * price
    return total


def _event(now: float, kind: str, message: str, **data: Any) -> Dict[str, Any]:
    return {"ts": _iso(now), "kind": kind, "message": message, **({"data": data} if data else {})}


def _breakout_signal(bars: List[Dict[str, Any]], lookback: int, volume_mult: float) -> Optional[Dict[str, Any]]:
    """Last completed 1h bar closes above the prior ``lookback`` highs on ``volume_mult``x volume."""
    if len(bars) < lookback + 1:
        return None
    last = bars[-1]
    prior = bars[-(lookback + 1):-1]
    prior_high = max(float(b["high"]) for b in prior)
    avg_volume = sum(float(b["volume"]) for b in prior) / len(prior)
    if float(last["close"]) > prior_high and avg_volume > 0 and float(last["volume"]) > volume_mult * avg_volume:
        return {
            "bar_open_ms": int(last["open_time_ms"]),
            "close": float(last["close"]),
            "prior_high": prior_high,
            "volume_ratio": round(float(last["volume"]) / avg_volume, 2),
        }
    return None


def _resolve_observations(state: Dict[str, Any], quotes: Dict[str, Quote], now: float, horizon_hours: float) -> List[Dict[str, Any]]:
    events = []
    for obs in state["observations"]:
        if obs.get("status") != "open":
            continue
        if now - float(obs["ts_epoch"]) < horizon_hours * 3600.0:
            continue
        quote = quotes.get(obs["asset"])
        if not isinstance(quote, Quote) or quote.mid <= 0:
            continue
        ret = (quote.mid / float(obs["price"]) - 1.0) * 100.0
        obs.update({"status": "resolved", "exit_price": quote.mid, "return_pct": round(ret, 3), "resolved_at": _iso(now)})
        events.append(_event(now, "observation_result", f"{obs['asset']} {RULES[obs['rule']]['label']}: 24 saatte {ret:+.2f}%",
                             rule=obs["rule"], asset=obs["asset"], return_pct=round(ret, 3)))
    return events


def observation_stats(state: Dict[str, Any]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for rule_id, meta in RULES.items():
        if meta["evidence"] != "observational":
            continue
        rows = [o for o in state.get("observations") or [] if o.get("rule") == rule_id]
        resolved = [o for o in rows if o.get("status") == "resolved"]
        rets = [float(o["return_pct"]) for o in resolved]
        out[rule_id] = {
            "label": meta["label"],
            "open": len(rows) - len(resolved),
            "resolved": len(resolved),
            "avg_return_pct": round(sum(rets) / len(rets), 3) if rets else None,
            "positive_share_pct": round(sum(1 for r in rets if r > 0) / len(rets) * 100.0, 1) if rets else None,
            "enough_evidence": len(resolved) >= 30,
        }
    return out


def run_cycle(
    feed: MarketFeed,
    settings: ScannerSettings,
    state: Optional[Dict[str, Any]] = None,
    *,
    now: Optional[float] = None,
) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """Run one SCAN -> FILTER -> SIZE -> EXECUTE(paper) -> LOG -> EQUITY cycle; returns (state, events)."""
    now = float(now if now is not None else time.time())
    state = state or new_state(settings, now)
    events: List[Dict[str, Any]] = []
    assets = settings.all_assets
    previous_rows = {r["asset"]: r for r in ((state.get("last_cycle") or {}).get("rows") or [])}

    # --- SCAN -------------------------------------------------------------------
    raw_quotes = feed.quotes(assets)
    quotes: Dict[str, Quote] = {}
    quote_errors: Dict[str, str] = {}
    for asset in assets:
        item = raw_quotes.get(asset)
        if isinstance(item, Quote) and item.mid > 0:
            quotes[asset] = item
            state["last_prices"][asset] = item.mid
        else:
            quote_errors[asset] = str(item) if item is not None else "fiyat alınamadı"
    try:
        closes = feed.daily_closes(assets)
        targets = current_targets(closes, TrendConfig(assets=tuple(assets)))
        trend_error = None
    except Exception as exc:  # noqa: BLE001 - a data outage must not crash the loop
        targets, trend_error = {}, str(exc)
        events.append(_event(now, "error", f"Günlük kapanışlar alınamadı: {exc}"))

    bench = state["benchmark"]
    if bench.get("units") is None and isinstance(quotes.get(BENCHMARK_ASSET), Quote):
        bench["start_price"] = quotes[BENCHMARK_ASSET].mid
        bench["units"] = float(state["capital_usdt"]) / quotes[BENCHMARK_ASSET].mid

    events.extend(_resolve_observations(state, quotes, now, settings.observation_horizon_hours))

    equity = _equity(state)
    state["equity_peak"] = max(float(state["equity_peak"]), equity)
    drawdown_pct = (equity / float(state["equity_peak"]) - 1.0) * 100.0 if state["equity_peak"] > 0 else 0.0
    kill = drawdown_pct <= -abs(settings.max_drawdown_pct)
    if kill != bool(state["kill_switch"]):
        state["kill_switch"] = kill
        events.append(_event(
            now, "kill_switch",
            f"Kayıp sigortası {'DEVREDE: yeni alım durdu' if kill else 'kapandı'} (düşüş {drawdown_pct:.1f}%)",
            drawdown_pct=round(drawdown_pct, 2),
        ))

    rows: List[Dict[str, Any]] = []
    counts = {"scanned": 0, "passed": 0, "sized": 0, "executed": 0, "observed": 0}
    per_asset_capital = equity / max(len(settings.trade_assets), 1)

    for asset in assets:
        quote = quotes.get(asset)
        target = targets.get(asset) or {}
        row: Dict[str, Any] = {
            "asset": asset,
            "tradable": asset in settings.trade_assets,
            "price": round(quote.mid, 6) if quote else None,
            "spread_bps": round(quote.spread_bps, 2) if quote else None,
            "quote_source": quote.source if quote else None,
            "quote_age_s": round(now - quote.ts, 1) if quote else None,
            "trend_weight": target.get("weight"),
            "trend_date": target.get("date"),
            "above_sma": target.get("above"),
            "position_qty": float((state["positions"].get(asset) or {}).get("qty") or 0.0),
            "filters": [],
            "decision": "skip",
            "reason": "",
        }
        if quote is None:
            row["filters"].append(f"veri yok: {quote_errors.get(asset, 'fiyat alınamadı')}")
            row["reason"] = row["filters"][-1]
            rows.append(row)
            continue
        counts["scanned"] += 1
        age = now - quote.ts
        if age > settings.stale_quote_seconds:
            row["filters"].append(f"bayat fiyat ({age:.0f} sn)")

        # Observational rule (never executed)
        try:
            bars = feed.hourly_bars(asset, settings.breakout_lookback + 1)
            signal = _breakout_signal(bars, settings.breakout_lookback, settings.breakout_volume_mult)
        except Exception as exc:  # noqa: BLE001
            signal = None
            logger.debug("[live-scanner] hourly bars failed for %s: %s", asset, exc)
        if signal and not any(
            o.get("asset") == asset and o.get("rule") == "breakout_1h" and o.get("bar_open_ms") == signal["bar_open_ms"]
            for o in state["observations"]
        ):
            state["observations"].append({
                "id": f"{asset}-{signal['bar_open_ms']}", "asset": asset, "rule": "breakout_1h",
                "bar_open_ms": signal["bar_open_ms"], "price": quote.mid, "ts_epoch": now, "ts": _iso(now),
                "volume_ratio": signal["volume_ratio"], "status": "open",
            })
            counts["observed"] += 1
            events.append(_event(now, "observation", f"{asset} saatlik kırılım (hacim x{signal['volume_ratio']}) — GÖZLEM, işlem yok",
                                 rule="breakout_1h", asset=asset, price=quote.mid))
            row["observation"] = "breakout_1h"

        # --- FILTER -------------------------------------------------------------
        if not row["tradable"]:
            row["filters"].append("doğrulanmamış varlık (yalnız izleme)")
        if quote.spread_bps > settings.max_spread_bps:
            row["filters"].append(f"geniş fiyat farkı {quote.spread_bps:.1f} bps")
        try:
            volume = float(feed.stats_24h(asset).get("quote_volume_usdt") or 0.0)
            row["quote_volume_usdt"] = round(volume)
            if volume < settings.min_quote_volume_usdt:
                row["filters"].append(f"düşük hacim ({volume / 1e6:.0f}M USDT)")
        except Exception as exc:  # noqa: BLE001
            row["filters"].append(f"hacim alınamadı: {exc}")
        if trend_error or target.get("reason") == "insufficient_history" or row["trend_weight"] is None:
            row["filters"].append("trend verisi yok")

        holding = row["position_qty"] > 0
        exit_signal = holding and row["trend_weight"] == 0.0 and quote is not None
        if row["filters"] and not exit_signal:
            row["reason"] = row["filters"][0]
            rows.append(row)
            continue
        if not row["filters"]:
            counts["passed"] += 1

        # --- SIZE ---------------------------------------------------------------
        # Mirrors the backtested sleeves: each moving average is one sleeve that is
        # either in the coin or in cash, and trades only when its own signal flips.
        # So the book trades only when the trend weight changes, by the changed part;
        # price drift between flips is never "rebalanced" away.
        weight = float(row["trend_weight"] or 0.0)
        pos = state["positions"].get(asset) or {}
        applied = float(pos.get("weight_applied") or 0.0) if holding else 0.0
        current_value = row["position_qty"] * quote.mid
        row.update({
            "applied_weight": round(applied, 2),
            "current_value": round(current_value, 2),
            "target_value": round(per_asset_capital * weight, 2) if weight > applied else None,
        })
        last_trade_ts = float(pos.get("last_trade_epoch") or 0.0)
        cooling = now - last_trade_ts < settings.cooldown_hours * 3600.0

        side: Optional[str] = None
        notional = 0.0
        if exit_signal:
            side, notional = "sell", row["position_qty"] * quote.bid
            row["reason"] = "trend bitti: tüm pozisyon kapanıyor"
        elif abs(weight - applied) < 1e-9:
            row["decision"], row["reason"] = "hold", f"sinyal değişmedi (ağırlık {weight:.0%})"
        elif weight > applied and state["kill_switch"]:
            row["decision"], row["reason"] = "blocked", "kayıp sigortası: yeni alım yok"
        elif weight > applied and cooling:
            row["decision"], row["reason"] = "blocked", f"bekleme süresi ({settings.cooldown_hours:g} saat)"
        elif weight > applied:
            side, notional = "buy", min((weight - applied) * per_asset_capital, float(state["cash"]))
            row["reason"] = f"trend ağırlığı {applied:.0%} → {weight:.0%}: alım"
        else:
            # Sell exactly the flipped sleeves' share of the coin (notional at the bid -> exact qty).
            side, notional = "sell", row["position_qty"] * (applied - weight) / applied * quote.bid
            row["reason"] = f"trend ağırlığı {applied:.0%} → {weight:.0%}: azaltma"

        if side and notional >= settings.min_order_usdt:
            counts["sized"] += 1
            trade = _paper_fill(state, asset, side, notional, quote, settings, now, row["reason"])
            if trade:
                if asset in state["positions"]:
                    state["positions"][asset]["weight_applied"] = weight if state["positions"][asset]["qty"] > 0 else 0.0
                counts["executed"] += 1
                row["decision"] = side
                row["position_qty"] = float(state["positions"].get(asset, {}).get("qty") or 0.0)
                events.append(_event(
                    now, "trade",
                    f"SANAL {'ALIŞ' if side == 'buy' else 'SATIŞ'} {asset} {trade['qty']:.6f} @ {trade['price']:,.2f} "
                    f"(komisyon {trade['fee']:.2f} USDT, fiyat farkı {trade['slippage_bps']:.1f} bps) — {row['reason']}",
                    **{k: trade[k] for k in ("asset", "side", "qty", "price", "notional", "fee", "slippage_bps")},
                ))
        elif side:
            row["decision"], row["reason"] = "hold", "emir tutarı çok küçük"
            if asset in state["positions"] and state["positions"][asset].get("qty", 0) > 0:
                state["positions"][asset]["weight_applied"] = weight  # nothing worth trading; accept new weight
        rows.append(row)

    # Decision-change log (keeps events readable: one line per change, not per minute)
    for row in rows:
        prev = previous_rows.get(row["asset"])
        if row["decision"] in ("buy", "sell"):
            continue
        if prev is None or (prev.get("decision"), prev.get("reason")) != (row["decision"], row["reason"]):
            events.append(_event(now, "decision", f"{row['asset']}: {row['decision']} — {row['reason']}",
                                 asset=row["asset"], decision=row["decision"]))

    # --- EQUITY -----------------------------------------------------------------
    equity = _equity(state)
    state["equity_peak"] = max(float(state["equity_peak"]), equity)
    bench_value = None
    if bench.get("units") and isinstance(quotes.get(BENCHMARK_ASSET), Quote):
        bench_value = float(bench["units"]) * quotes[BENCHMARK_ASSET].mid
    curve = state["equity_curve"]
    if not curve or now - float(curve[-1]["ts_epoch"]) >= EQUITY_POINT_SECONDS:
        curve.append({"ts_epoch": now, "ts": _iso(now), "equity": round(equity, 2),
                      "benchmark": round(bench_value, 2) if bench_value else None})
        del curve[:-MAX_EQUITY_POINTS]
    del state["trades"][:-MAX_TRADES_KEPT]
    del state["observations"][:-MAX_OBSERVATIONS_KEPT]

    state["cycles"] = int(state.get("cycles") or 0) + 1
    state["last_cycle"] = {
        "ts": _iso(now),
        "ts_epoch": now,
        "counts": counts,
        "rows": rows,
        "equity": round(equity, 2),
        "benchmark_value": round(bench_value, 2) if bench_value else None,
        "drawdown_pct": round((equity / state["equity_peak"] - 1.0) * 100.0, 2) if state["equity_peak"] else 0.0,
        "kill_switch": bool(state["kill_switch"]),
        "settings": asdict(settings),
    }
    return state, events


def _paper_fill(
    state: Dict[str, Any],
    asset: str,
    side: str,
    notional: float,
    quote: Quote,
    settings: ScannerSettings,
    now: float,
    reason: str,
) -> Optional[Dict[str, Any]]:
    """Simulated fill at the live ask (buy) / bid (sell) plus the exchange fee."""
    fee_rate = settings.fee_bps / 10_000.0
    pos = state["positions"].setdefault(
        asset, {"qty": 0.0, "avg_price": 0.0, "last_trade_epoch": 0.0, "weight_applied": 0.0}
    )
    if side == "buy":
        price = quote.ask
        if notional <= 0 or price <= 0 or notional > float(state["cash"]) + 1e-9:
            return None
        fee = notional * fee_rate
        qty = (notional - fee) / price
        new_qty = pos["qty"] + qty
        pos["avg_price"] = (pos["avg_price"] * pos["qty"] + price * qty) / new_qty if new_qty > 0 else 0.0
        pos["qty"] = new_qty
        state["cash"] = float(state["cash"]) - notional
    else:
        price = quote.bid
        if price <= 0 or pos["qty"] <= 0:
            return None
        qty = min(pos["qty"], notional / price)
        proceeds = qty * price
        fee = proceeds * fee_rate
        pos["qty"] = pos["qty"] - qty
        if pos["qty"] * price < settings.min_order_usdt / 10.0:
            qty += pos["qty"]  # sweep dust
            pos["qty"] = 0.0
        state["cash"] = float(state["cash"]) + proceeds - fee
        notional = proceeds
    pos["last_trade_epoch"] = now
    slippage_bps = abs(price - quote.mid) / quote.mid * 10_000.0 if quote.mid > 0 else 0.0
    trade = {
        "ts": _iso(now), "asset": asset, "side": side, "qty": round(qty, 8), "price": price,
        "mid": quote.mid, "notional": round(notional, 2), "fee": round(fee, 4),
        "slippage_bps": round(slippage_bps, 2), "quote_source": quote.source, "reason": reason,
    }
    state["trades"].append(trade)
    if pos["qty"] <= 0:
        state["positions"].pop(asset, None)
        # keep the cooldown clock even when flat
        state["positions"].setdefault(asset, {"qty": 0.0, "avg_price": 0.0, "last_trade_epoch": now, "weight_applied": 0.0})
    return trade


def format_scanner_weekly_line(
    state: Optional[Dict[str, Any]],
    *,
    fee_bps: float = 10.0,
    now: Optional[datetime] = None,
) -> str:
    """One line for the weekly report: equity vs BTC buy-and-hold, fills, cost, kill switch, observations.

    Returns "" when the scanner has never started. Does not read the network or place orders.
    """
    if not state or not state.get("created_at"):
        return ""
    from src.services.scanner_proof_gates import scanner_stage1_gate

    gate = scanner_stage1_gate(state, fee_bps, now=now)
    last = state.get("last_cycle") or {}
    capital = float(state.get("capital_usdt") or 0.0)
    equity = float(last.get("equity") or capital)
    ret = (equity / capital - 1.0) * 100.0 if capital else 0.0
    bench = last.get("benchmark_value")
    if bench and capital:
        bench_txt = f"BTC al-tut %{(float(bench) / capital - 1.0) * 100.0:+.2f}"
    else:
        bench_txt = "BTC al-tut yok"
    trades = state.get("trades") or []
    fills = [t for t in trades if t.get("slippage_bps") is not None]
    if fills:
        avg_cost = sum(float(t["slippage_bps"]) for t in fills) / len(fills) + float(fee_bps)
        cost_txt = f"ort. maliyet {avg_cost:.1f} bps"
    else:
        cost_txt = "ort. maliyet yok (dolum yok)"
    obs = observation_stats(state)
    if obs:
        obs_txt = ", ".join(f"{rule} {int(row.get('resolved') or 0)}/30" for rule, row in obs.items())
    else:
        obs_txt = "yok"
    kill = "açık" if state.get("kill_switch") else "kapalı"
    return (
        f"Tarayıcı: özsermaye ${equity:,.2f} (%{ret:+.2f}) · {bench_txt} · işlem {len(trades)} · {cost_txt} · "
        f"kayıp sigortası {kill} · gözlem {obs_txt} · "
        f"aşama 1 {gate['days_running']}/60 gün, {gate['fills']}/10 dolum ({gate['status']})"
    )


def terminal_snapshot(state: Optional[Dict[str, Any]], events: List[Dict[str, Any]], settings: ScannerSettings) -> Dict[str, Any]:
    """Read-only view for the web terminal / CLI status."""
    if not state:
        return {
            "ok": False, "mode": "paper", "message": "Tarayıcı henüz çalışmadı. `python scripts/live_scanner.py once` ya da web'deki 'Şimdi tara' ile başlatın.",
            "rules": RULES, "settings": asdict(settings), "events": events, "locks": _locks(),
            "proof_gates": build_proof_gates(None, settings.fee_bps),
        }
    last = state.get("last_cycle") or {}
    trades = state.get("trades") or []
    fills = [t for t in trades if t.get("slippage_bps") is not None]
    equity = float(last.get("equity") or _equity(state))
    capital = float(state["capital_usdt"])
    bench = last.get("benchmark_value")
    last_epoch = float(last.get("ts_epoch") or 0.0)
    return {
        "ok": True,
        "mode": "paper",
        "created_at": state.get("created_at"),
        "cycles": state.get("cycles"),
        "last_cycle_at": last.get("ts"),
        "seconds_since_last_cycle": round(time.time() - last_epoch, 1) if last_epoch else None,
        "counts": last.get("counts") or {},
        "rows": last.get("rows") or [],
        "equity": round(equity, 2),
        "capital": capital,
        "return_pct": round((equity / capital - 1.0) * 100.0, 3) if capital else None,
        "benchmark_return_pct": round((bench / capital - 1.0) * 100.0, 3) if bench and capital else None,
        "drawdown_pct": last.get("drawdown_pct"),
        "kill_switch": bool(state.get("kill_switch")),
        "cash": round(float(state["cash"]), 2),
        "positions": {k: v for k, v in (state.get("positions") or {}).items() if float(v.get("qty") or 0) > 0},
        "trades": trades[-50:],
        "trade_count": len(trades),
        "avg_slippage_bps": round(sum(t["slippage_bps"] for t in fills) / len(fills), 2) if fills else None,
        "fees_paid": round(sum(float(t.get("fee") or 0) for t in trades), 2),
        "equity_curve": state.get("equity_curve") or [],
        "observations": observation_stats(state),
        "rules": RULES,
        "settings": asdict(settings),
        "events": events,
        "locks": _locks(),
        "proof_gates": build_proof_gates(state, settings.fee_bps),
    }


def _locks() -> Dict[str, Any]:
    try:
        from src.config import get_config

        cfg = get_config()
        return {
            "execution": "paper",
            "binance_testnet": bool(getattr(cfg, "binance_testnet", True)),
            "binance_auto_execute": bool(getattr(cfg, "binance_auto_execute", False)),
            "alpaca_paper": bool(getattr(cfg, "alpaca_paper", True)),
            "alpaca_auto_execute": bool(getattr(cfg, "alpaca_auto_execute", False)),
        }
    except Exception:  # noqa: BLE001
        return {"execution": "paper"}


class LiveScanner:
    """Glue: lock -> load state -> cycle -> save -> log."""

    def __init__(self, feed: MarketFeed, settings: ScannerSettings, store: Optional[ScannerStore] = None) -> None:
        self.feed = feed
        self.settings = settings
        self.store = store or ScannerStore()

    def run_once(self, *, now: Optional[float] = None) -> Dict[str, Any]:
        with self.store.cycle_lock():
            state = self.store.load_state()
            state, events = run_cycle(self.feed, self.settings, state, now=now)
            self.store.save_state(state)
            self.store.append_events(events)
        return terminal_snapshot(state, self.store.tail_events(200), self.settings)

    def snapshot(self, event_limit: int = 200) -> Dict[str, Any]:
        return terminal_snapshot(self.store.load_state(), self.store.tail_events(event_limit), self.settings)


__all__ = [
    "LiveScanner",
    "Quote",
    "RULES",
    "ScannerBusyError",
    "ScannerSettings",
    "ScannerStore",
    "new_state",
    "observation_stats",
    "run_cycle",
    "terminal_snapshot",
]
