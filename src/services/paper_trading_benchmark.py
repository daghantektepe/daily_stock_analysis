# -*- coding: utf-8 -*-
"""Benchmarks for the paper trading ledger: index shadow and USD-based return.

In a high-inflation market a positive nominal return can still lose to the
index or to the dollar. For each supported market this module replays the
paper trades twice:

- **Index shadow**: every buy puts the same amount into the benchmark index on
  the same day, every sell takes out the same fraction, open positions are
  marked to the latest index close. ``excess_return_pct`` = strategy - index.
- **USD view**: every cash flow is converted at that day's USD rate, so the
  result is the return a dollar-based investor would have seen.

Returns are on capital deployed (sum of buy amounts). Prices are daily closes
on or before the trade date. Fail-open: missing history yields ``None``
metrics, never an exception.
"""

from __future__ import annotations

import bisect
import json
import logging
import os
import random
import tempfile
import threading
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence

logger = logging.getLogger(__name__)

_ISTANBUL_TZ = timezone(timedelta(hours=3))
DEFAULT_WEEKLY_REPORT_STATE_PATH = Path("data") / "weekly_report_state.json"
_HORIZON_LABELS_TR = {"1d": "1g", "3d": "3g", "5d": "5g", "10d": "10g"}
_ACTION_LABELS_TR = {
    "buy": "al",
    "add": "ekle",
    "hold": "tut",
    "reduce": "azalt",
    "sell": "sat",
    "avoid": "uzak dur",
    "watch": "izle",
    "alert": "uyarı",
}

# market -> benchmark index and USD rate (quote currency per 1 USD).
BENCHMARKS: Dict[str, Dict[str, str]] = {
    "tr": {"index": "XU100.IS", "index_name": "BIST 100", "fx": "TRY=X", "currency": "TRY"},
    "us": {"index": "SPY", "index_name": "S&P 500 (SPY)", "fx": "", "currency": "USD"},
}

HistoryProvider = Callable[[str, date, date], Dict[date, float]]
_HISTORY_TTL_SECONDS = 3600
_history_cache: Dict[tuple, tuple] = {}
_history_lock = threading.Lock()


def yfinance_history(symbol: str, start: date, end: date) -> Dict[date, float]:
    """Daily closes from Yahoo Finance (cached for an hour, ``{}`` on failure)."""
    key = (symbol, start.isoformat(), end.isoformat())
    with _history_lock:
        cached = _history_cache.get(key)
        if cached and time.monotonic() - cached[0] < _HISTORY_TTL_SECONDS:
            return cached[1]
    closes: Dict[date, float] = {}
    try:
        import yfinance as yf

        frame = yf.Ticker(symbol).history(start=start.isoformat(), end=(end + timedelta(days=1)).isoformat(),
                                          interval="1d", auto_adjust=False)
        for index, row in frame.iterrows():
            value = float(row.get("Close"))
            if value > 0:
                closes[index.date()] = value
    except Exception as exc:  # noqa: BLE001 - optional benchmark, fail-open
        logger.info("[paper-benchmark] history failed symbol=%s: %s", symbol, exc)
        return {}
    if closes:
        with _history_lock:
            _history_cache[key] = (time.monotonic(), closes)
    return closes


class _Series:
    """Close on or before a date (handles weekends / holidays)."""

    def __init__(self, closes: Dict[date, float]) -> None:
        self._dates = sorted(closes)
        self._closes = closes

    def at(self, day: date) -> Optional[float]:
        position = bisect.bisect_right(self._dates, day)
        if position == 0:
            return None
        return self._closes[self._dates[position - 1]]


def _parse_day(value: Any) -> Optional[date]:
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def compute_market_benchmark(
    trades: Sequence[Dict[str, Any]],
    *,
    market: str,
    mark_prices: Dict[str, float],
    today: Optional[date] = None,
    history: HistoryProvider = yfinance_history,
) -> Optional[Dict[str, Any]]:
    """Index-shadow and USD returns for one market's paper trades (``None`` if not applicable)."""
    spec = BENCHMARKS.get(market)
    rows = [trade for trade in trades if trade.get("market") == market and _parse_day(trade.get("trade_date"))]
    if spec is None or not rows:
        return None
    today = today or date.today()
    start = min(_parse_day(trade["trade_date"]) for trade in rows) - timedelta(days=10)
    index = _Series(history(spec["index"], start, today))
    fx = _Series(history(spec["fx"], start, today)) if spec.get("fx") else None

    invested = proceeds = 0.0
    index_proceeds = 0.0
    usd_invested = usd_proceeds = 0.0
    index_ok = fx_ok = True
    books: Dict[str, Dict[str, float]] = {}
    for trade in sorted(rows, key=lambda item: (str(item["trade_date"]), item.get("id") or 0)):
        day = _parse_day(trade["trade_date"])
        quantity = float(trade.get("quantity") or 0)
        price = float(trade.get("price") or 0)
        book = books.setdefault(trade["stock_code"], {"quantity": 0.0, "index_units": 0.0})
        index_close = index.at(day)
        fx_rate = 1.0 if spec.get("currency") == "USD" else (fx.at(day) if fx else None)
        index_ok = index_ok and index_close is not None
        fx_ok = fx_ok and fx_rate is not None
        if trade.get("side") == "buy":
            amount = quantity * price
            invested += amount
            book["quantity"] += quantity
            if index_close:
                book["index_units"] += amount / index_close
            if fx_rate:
                usd_invested += amount / fx_rate
            continue
        if book["quantity"] <= 0:
            continue
        sold = min(quantity, book["quantity"])
        fraction = sold / book["quantity"]
        amount = sold * price
        proceeds += amount
        if index_close:
            index_proceeds += book["index_units"] * fraction * index_close
        book["index_units"] *= 1 - fraction
        book["quantity"] -= sold
        if fx_rate:
            usd_proceeds += amount / fx_rate

    if invested <= 0:
        return None
    index_today = index.at(today)
    fx_today = 1.0 if spec.get("currency") == "USD" else (fx.at(today) if fx else None)
    open_value = sum(book["quantity"] * mark_prices.get(code, 0.0) for code, book in books.items())
    strategy_return = (proceeds + open_value - invested) / invested * 100
    result: Dict[str, Any] = {
        "benchmark": spec["index"],
        "benchmark_name": spec["index_name"],
        "currency": spec["currency"],
        "capital_deployed": round(invested, 2),
        "strategy_return_pct": round(strategy_return, 2),
        "benchmark_return_pct": None,
        "excess_return_pct": None,
        "usd_return_pct": None,
        "fx_change_pct": None,
    }
    if index_ok and index_today:
        index_value = sum(book["index_units"] for book in books.values()) * index_today
        benchmark_return = (index_proceeds + index_value - invested) / invested * 100
        result["benchmark_return_pct"] = round(benchmark_return, 2)
        result["excess_return_pct"] = round(strategy_return - benchmark_return, 2)
    if fx_ok and fx_today and usd_invested > 0:
        if spec.get("currency") == "USD":
            result["usd_return_pct"] = round(strategy_return, 2)
            result["fx_change_pct"] = 0.0
        else:
            usd_value = open_value / fx_today
            result["usd_return_pct"] = round((usd_proceeds + usd_value - usd_invested) / usd_invested * 100, 2)
            first_rate = fx.at(min(_parse_day(trade["trade_date"]) for trade in rows)) if fx else None
            if first_rate:
                result["fx_change_pct"] = round((fx_today / first_rate - 1) * 100, 2)
    return result


def compute_benchmarks(
    trades: Sequence[Dict[str, Any]],
    *,
    mark_prices: Dict[str, float],
    today: Optional[date] = None,
    history: HistoryProvider = yfinance_history,
) -> Dict[str, Dict[str, Any]]:
    """Benchmarks for every supported market present in the ledger."""
    results: Dict[str, Dict[str, Any]] = {}
    for market in sorted({str(trade.get("market") or "") for trade in trades}):
        try:
            summary = compute_market_benchmark(
                trades, market=market, mark_prices=mark_prices, today=today, history=history,
            )
        except Exception as exc:  # noqa: BLE001 - optional benchmark, fail-open
            logger.info("[paper-benchmark] market=%s failed: %s", market, exc)
            summary = None
        if summary:
            results[market] = summary
    return results


def _pct(value: Optional[float]) -> str:
    return "n/a" if value is None else f"{value:+.2f}%"


def evaluate_signal_outcomes(
    *,
    market: Optional[str] = None,
    db_manager: Optional[Any] = None,
    limit: int = 500,
    refill_missing_bars: bool = True,
    bar_filler: Optional[Callable[..., int]] = None,
    history_provider: Optional[HistoryProvider] = None,
) -> Dict[str, Any]:
    """Run pending DecisionSignal outcome evaluations (1/3/5/10d) and summarize hit rates.

    Missing anchor / forward daily closes are fetched from the data providers
    (``refill_missing_bars``); otherwise a stock analysed only once could never
    be scored. Directional outcomes are also compared against the market index
    (``tr`` -> ``XU100.IS``, ``us`` -> ``SPY``) via ``history_provider``.
    Fail-open: returns ``{}`` on any database or evaluation error.
    """
    try:
        from src.services.decision_signal_outcome_service import (
            DECISION_SIGNAL_OUTCOME_ENGINE_VERSION,
            DEFAULT_STATS_STATUSES,
            SUPPORTED_OUTCOME_HORIZONS,
            DecisionSignalOutcomeService,
        )

        service = DecisionSignalOutcomeService(
            db_manager=db_manager,
            refill_missing_bars=refill_missing_bars,
            bar_filler=bar_filler,
        )
        horizons = list(SUPPORTED_OUTCOME_HORIZONS.keys())
        run_result = service.run_outcomes(
            horizons=horizons,
            market=market,
            limit=limit,
        )
        stats_rows = service.repo.list_stats_rows(
            engine_version=DECISION_SIGNAL_OUTCOME_ENGINE_VERSION,
            horizons=horizons,
            statuses=list(DEFAULT_STATS_STATUSES),
        )
        rows = [
            stats_row.outcome
            for stats_row in stats_rows
            if not market or str(stats_row.outcome.market or "").strip().lower() == market.strip().lower()
        ]
        signal_codes = _signal_stock_codes(service, rows)
        rows, duplicates = _dedupe_repeated_signal_outcomes(service, rows, signal_codes=signal_codes)
        overall = service._aggregate(rows)
        by_horizon: Dict[str, Dict[str, Any]] = {}
        for horizon in horizons:
            h_rows = [row for row in rows if row.horizon == horizon]
            if h_rows:
                by_horizon[horizon] = service._aggregate(h_rows)
        by_action: Dict[str, Dict[str, Any]] = {}
        for bucket in service._breakdown(rows, "action"):
            if int(bucket.get("completed") or 0) > 0:
                by_action[str(bucket["value"])] = bucket
        active_history = yfinance_history if history_provider is None else history_provider
        benchmark_comparison = _evaluate_signal_benchmark_comparison(
            service,
            rows,
            signal_codes=signal_codes,
            history=active_history,
        )
        return {
            "evaluated": int(run_result.get("evaluated") or 0),
            "total": int(overall.get("total") or 0),
            "completed": int(overall.get("completed") or 0),
            "unable": int(overall.get("unable") or 0),
            "hit": int(overall.get("hit") or 0),
            "miss": int(overall.get("miss") or 0),
            "neutral": int(overall.get("neutral") or 0),
            "hit_rate_pct": overall.get("hit_rate_pct"),
            "avg_stock_return_pct": overall.get("avg_stock_return_pct"),
            "unable_reasons": dict(overall.get("unable_reasons") or {}),
            "duplicate_checks_merged": duplicates,
            "by_horizon": by_horizon,
            "by_action": by_action,
            "benchmark_comparison": benchmark_comparison,
        }
    except Exception as exc:  # noqa: BLE001 - optional reporting helper, fail-open
        logger.info("[paper-benchmark] signal outcome evaluation failed: %s", exc)
        return {}


# Outcomes waiting for forward closes vs. outcomes that cannot be scored at all.
_WAITING_UNABLE_REASONS = frozenset({"insufficient_forward_bars", "missing_end_close"})
_UNABLE_REASON_LABELS_TR = {
    "insufficient_forward_bars": "ileri kapanış bekleniyor",
    "missing_end_close": "ileri kapanış bekleniyor",
    "missing_anchor_price": "sinyal günü fiyatı yok",
    "invalid_anchor_price": "sinyal günü fiyatı geçersiz",
    "invalid_end_close": "kapanış fiyatı geçersiz",
    "non_directional_action": "yönsüz sinyal (izle)",
    "missing_anchor_date": "sinyal tarihi yok",
    "unsupported_horizon": "desteklenmeyen ufuk",
}
MIN_SIGNAL_SAMPLE = 30


def _signal_outcome_status_line(outcomes: Dict[str, Any]) -> Optional[str]:
    """Explain the checks that have no result yet: waiting for closes vs. not scorable."""
    reasons = {str(k): int(v) for k, v in (outcomes.get("unable_reasons") or {}).items() if int(v or 0) > 0}
    if not reasons:
        return None
    waiting = sum(v for k, v in reasons.items() if k in _WAITING_UNABLE_REASONS)
    blocked: Dict[str, int] = {}
    for key, count in reasons.items():
        if key in _WAITING_UNABLE_REASONS:
            continue
        label = _UNABLE_REASON_LABELS_TR.get(key, key)
        blocked[label] = blocked.get(label, 0) + count
    parts = []
    if waiting:
        parts.append(f"{waiting} ileri kapanış bekliyor")
    if blocked:
        detail = ", ".join(f"{label} {count}" for label, count in sorted(blocked.items(), key=lambda kv: -kv[1]))
        parts.append(f"{sum(blocked.values())} değerlendirilemedi ({detail})")
    return "Sonuçlanmayan kontroller: " + " · ".join(parts)


_WEEKDAYS_TR = ("Pzt", "Sal", "Çar", "Per", "Cum", "Cmt", "Paz")


def describe_signal_outcome_details(
    *,
    market: Optional[str] = None,
    db_manager: Optional[Any] = None,
    limit: int = 50,
) -> List[str]:
    """Read-only per-signal diagnosis: why each directional signal is (not yet) scored.

    Shows the action mix of all signals, then for every directional signal its
    signal day (with weekday, to spot weekend/holiday anchors), whether that day's
    close and how many forward closes are stored, the latest stored close and the
    status of each horizon.
    """
    try:
        from collections import Counter
        from datetime import date as _date

        from src.services.decision_signal_outcome_service import (
            DECISION_SIGNAL_OUTCOME_ENGINE_VERSION,
            DEFAULT_STATS_STATUSES,
            SUPPORTED_OUTCOME_HORIZONS,
            DecisionSignalOutcomeService,
        )

        service = DecisionSignalOutcomeService(db_manager=db_manager)
        signals = service.repo.list_candidate_signals(
            market=market, statuses=list(DEFAULT_STATS_STATUSES), limit=max(1, min(int(limit), 500))
        )
    except Exception as exc:  # noqa: BLE001 - diagnostics only
        return [f"Ayrıntı okunamadı: {exc}"]
    if not signals:
        return ["Kayıtlı sinyal yok."]

    unique_for_mix: Dict[tuple, Any] = {}
    for sig in signals:
        anchor = service._anchor_date(sig)
        mix_key = (
            (str(sig.stock_code), anchor.isoformat(), str(sig.action))
            if anchor is not None
            else ("id", int(getattr(sig, "id", 0) or 0))
        )
        prev = unique_for_mix.get(mix_key)
        if prev is None or int(getattr(sig, "id", 0) or 0) >= int(getattr(prev, "id", 0) or 0):
            unique_for_mix[mix_key] = sig
    merged_mix_count = len(signals) - len(unique_for_mix)
    mix = Counter(_ACTION_LABELS_TR.get(str(sig.action), str(sig.action)) for sig in unique_for_mix.values())
    mix_line = "Sinyal dağılımı: " + ", ".join(f"{label} {count}" for label, count in mix.most_common())
    if merged_mix_count > 0:
        mix_line += f" (aynı gün tekrarlanan {merged_mix_count} kayıt birleştirildi)"
    lines = [mix_line]

    directional_entries: List[tuple] = []
    seen_directional: Dict[tuple, int] = {}
    repeat_counts: Dict[tuple, int] = {}
    for sig in signals:
        direction = service._direction_for_action(sig.action)
        if direction is None:
            continue
        anchor = service._anchor_date(sig)
        if anchor is None:
            directional_entries.append((sig, None, 1))
            continue
        dedupe_key = (str(sig.stock_code), anchor.isoformat(), direction)
        repeat_counts[dedupe_key] = repeat_counts.get(dedupe_key, 0) + 1
        if dedupe_key not in seen_directional:
            seen_directional[dedupe_key] = len(directional_entries)
            directional_entries.append((sig, anchor, 1))
        else:
            idx = seen_directional[dedupe_key]
            prev_sig, prev_anchor, _ = directional_entries[idx]
            winner = sig if int(getattr(sig, "id", 0) or 0) >= int(getattr(prev_sig, "id", 0) or 0) else prev_sig
            directional_entries[idx] = (winner, prev_anchor, repeat_counts[dedupe_key])

    status_tr = {"hit": "isabet", "miss": "ıska", "neutral": "nötr"}
    for sig, anchor, _ in directional_entries:
        if anchor is None:
            lines.append(f"- #{sig.id} {sig.stock_code} {sig.action}: sinyal tarihi yok")
            continue
        direction = service._direction_for_action(sig.action)
        repeats = repeat_counts.get((str(sig.stock_code), anchor.isoformat(), direction), 1)
        has_anchor = service.stock_repo.get_daily_on_date(code=sig.stock_code, target_date=anchor) is not None
        forward = service.stock_repo.get_forward_bars(code=sig.stock_code, analysis_date=anchor, eval_window_days=10)
        latest = service.stock_repo.get_start_daily(code=sig.stock_code, analysis_date=_date.today())
        horizon_parts = []
        for horizon in SUPPORTED_OUTCOME_HORIZONS:
            row = service.repo.get_outcome(
                signal_id=sig.id, horizon=horizon, engine_version=DECISION_SIGNAL_OUTCOME_ENGINE_VERSION
            )
            if row is None:
                horizon_parts.append(f"{horizon} kayıt yok")
            elif row.eval_status == "completed":
                horizon_parts.append(f"{horizon} {status_tr.get(str(row.outcome), row.outcome)}")
            else:
                reason = _UNABLE_REASON_LABELS_TR.get(str(row.unable_reason), str(row.unable_reason))
                horizon_parts.append(f"{horizon} {reason}")
        repeat_suffix = f" (aynı gün ×{repeats} tekrar)" if repeats > 1 else ""
        lines.append(
            f"- #{sig.id} {sig.stock_code} {_ACTION_LABELS_TR.get(str(sig.action), sig.action)} · "
            f"sinyal günü {anchor.isoformat()} ({_WEEKDAYS_TR[anchor.weekday()]}) · "
            f"o günün fiyatı {'var' if has_anchor else 'YOK'} · ileri kapanış {len(forward)}/10 · "
            f"son kayıtlı kapanış {latest.date.isoformat() if latest is not None else 'yok'} · "
            + ", ".join(horizon_parts)
            + repeat_suffix
        )
    return lines


def _signal_stock_codes(service: Any, rows: Sequence[Any]) -> Dict[int, str]:
    ids = sorted({int(row.signal_id) for row in rows if getattr(row, "signal_id", None) is not None})
    if not ids:
        return {}
    codes: Dict[int, str] = {}
    try:
        from src.storage import DecisionSignalRecord

        with service.repo.db.get_session() as session:
            for sig_id, code in session.query(DecisionSignalRecord.id, DecisionSignalRecord.stock_code).filter(
                DecisionSignalRecord.id.in_(ids)
            ):
                codes[int(sig_id)] = str(code)
    except Exception as exc:  # noqa: BLE001 - fail-open
        logger.info("[paper-benchmark] signal stock code lookup skipped: %s", exc)
    return codes


def _dedupe_repeated_signal_outcomes(
    service: Any,
    rows: List[Any],
    *,
    signal_codes: Optional[Dict[int, str]] = None,
) -> tuple:
    """Count one stock / signal day / direction / horizon once.

    Running the analysis several times a day stores several identical signals;
    scoring each would count one price move many times. The latest signal wins.
    """
    codes = signal_codes if signal_codes is not None else _signal_stock_codes(service, rows)
    if not codes:
        return rows, 0
    latest: Dict[tuple, Any] = {}
    for row in rows:
        key = (
            codes.get(int(row.signal_id), f"#{row.signal_id}"),
            row.anchor_date,
            row.direction_expected or row.action,
            row.horizon,
        )
        kept = latest.get(key)
        if kept is None or int(row.signal_id) > int(kept.signal_id):
            latest[key] = row
    deduped = list(latest.values())
    return deduped, len(rows) - len(deduped)


_BUY_ACTIONS = frozenset({"buy", "add"})
_SELL_ACTIONS = frozenset({"reduce", "sell", "avoid"})
_PRIMARY_BENCHMARK_HORIZON = "10d"


def _bootstrap_ci90(
    values: Sequence[float],
    *,
    iterations: int = 1000,
    seed: int = 42,
) -> Optional[List[float]]:
    """Simple percentile bootstrap 90% confidence interval for the mean."""
    n = len(values)
    if n < MIN_SIGNAL_SAMPLE:
        return None
    rng = random.Random(seed)
    vals = list(values)
    means: List[float] = []
    for _ in range(iterations):
        sample = [vals[rng.randrange(n)] for _ in range(n)]
        means.append(sum(sample) / n)
    means.sort()
    low_idx = max(0, int(0.05 * (iterations - 1)))
    high_idx = min(iterations - 1, int(0.95 * (iterations - 1)))
    return [round(means[low_idx], 2), round(means[high_idx], 2)]


def _summarize_benchmark_bucket(samples: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    n = len(samples)
    if n == 0:
        return {
            "n": 0,
            "beat_count": 0,
            "beat_rate_pct": None,
            "beat_rate_ci90_pct": None,
            "avg_excess_pct": None,
            "avg_excess_ci90_pct": None,
            "sample_sufficient": False,
            "usd_n": 0,
            "avg_usd_excess_pct": None,
        }
    beats = [100.0 if item["beat"] else 0.0 for item in samples]
    excesses = [float(item["excess_pct"]) for item in samples]
    usd_excesses = [float(item["usd_excess_pct"]) for item in samples if item.get("usd_excess_pct") is not None]
    beat_count = sum(1 for item in samples if item["beat"])
    beat_rate = round(beat_count / n * 100.0, 2)
    avg_excess = round(sum(excesses) / n, 2)
    return {
        "n": n,
        "beat_count": beat_count,
        "beat_rate_pct": beat_rate,
        "beat_rate_ci90_pct": _bootstrap_ci90(beats),
        "avg_excess_pct": avg_excess,
        "avg_excess_ci90_pct": _bootstrap_ci90(excesses),
        "sample_sufficient": n >= MIN_SIGNAL_SAMPLE,
        "usd_n": len(usd_excesses),
        "avg_usd_excess_pct": round(sum(usd_excesses) / len(usd_excesses), 2) if usd_excesses else None,
    }


def _evaluate_signal_benchmark_comparison(
    service: Any,
    rows: Sequence[Any],
    *,
    signal_codes: Dict[int, str],
    history: HistoryProvider,
) -> Dict[str, Any]:
    """Compare completed directional signal returns to the market index over the exact window."""
    directional = [
        row
        for row in rows
        if getattr(row, "eval_status", None) == "completed"
        and getattr(row, "anchor_date", None) is not None
        and getattr(row, "eval_window_days", None)
        and getattr(row, "stock_return_pct", None) is not None
        and (str(row.action or "") in _BUY_ACTIONS or str(row.action or "") in _SELL_ACTIONS)
    ]
    empty_bucket = _summarize_benchmark_bucket([])
    if not directional:
        return {
            "primary_horizon": _PRIMARY_BENCHMARK_HORIZON,
            "min_sample": MIN_SIGNAL_SAMPLE,
            "groups": {"buy": dict(empty_bucket), "sell": dict(empty_bucket)},
            "combined_10d": dict(empty_bucket),
            "by_horizon": {},
            "no_benchmark_markets": [],
            "no_benchmark_count": 0,
            "missing_index_data_count": 0,
        }

    window_cache: Dict[tuple, Optional[date]] = {}
    market_spans: Dict[str, List[date]] = {}
    no_benchmark_markets_all: List[str] = []
    no_benchmark_count_primary = 0
    prepared: List[Dict[str, Any]] = []

    for row in directional:
        market_key = str(row.market or "").strip().lower()
        horizon = str(row.horizon or "").strip()
        if market_key not in BENCHMARKS:
            label = market_key or "bilinmiyor"
            if horizon == _PRIMARY_BENCHMARK_HORIZON:
                no_benchmark_count_primary += 1
                if label not in no_benchmark_markets_all:
                    no_benchmark_markets_all.append(label)
            continue

        code = signal_codes.get(int(row.signal_id))
        if not code:
            continue
        eval_days = int(row.eval_window_days)
        w_key = (code, row.anchor_date, eval_days)
        if w_key not in window_cache:
            bars = service.stock_repo.get_forward_bars(
                code=code, analysis_date=row.anchor_date, eval_window_days=eval_days
            )
            window_cache[w_key] = bars[eval_days - 1].date if len(bars) >= eval_days else None
        end_date = window_cache[w_key]
        if end_date is None:
            continue
        span = market_spans.setdefault(market_key, [row.anchor_date, end_date])
        if row.anchor_date < span[0]:
            span[0] = row.anchor_date
        if end_date > span[1]:
            span[1] = end_date
        group = "buy" if str(row.action or "") in _BUY_ACTIONS else "sell"
        prepared.append({
            "market": market_key,
            "horizon": horizon,
            "group": group,
            "anchor_date": row.anchor_date,
            "end_date": end_date,
            "stock_return_pct": float(row.stock_return_pct),
        })

    series_by_market: Dict[str, _Series] = {}
    fx_by_market: Dict[str, _Series] = {}
    for market_key, (min_start, max_end) in market_spans.items():
        index_sym = BENCHMARKS[market_key]["index"]
        try:
            closes = history(index_sym, min_start - timedelta(days=10), max_end) or {}
        except Exception as exc:  # noqa: BLE001 - fail-open
            logger.info("[paper-benchmark] signal index fetch failed market=%s: %s", market_key, exc)
            closes = {}
        series_by_market[market_key] = _Series(closes)
        fx_sym = BENCHMARKS[market_key].get("fx") or ""
        if fx_sym:
            try:
                fx_closes = history(fx_sym, min_start - timedelta(days=10), max_end) or {}
            except Exception as exc:  # noqa: BLE001 - dollar excess is optional
                logger.info("[paper-benchmark] signal fx fetch failed market=%s: %s", market_key, exc)
                fx_closes = {}
            fx_by_market[market_key] = _Series(fx_closes)

    samples_by_horizon: Dict[str, Dict[str, List[Dict[str, Any]]]] = {}
    missing_index_primary = 0
    for item in prepared:
        series = series_by_market.get(item["market"])
        start_idx = series.at(item["anchor_date"]) if series else None
        end_idx = series.at(item["end_date"]) if series else None
        if not start_idx or not end_idx or start_idx <= 0 or end_idx <= 0:
            if item["horizon"] == _PRIMARY_BENCHMARK_HORIZON:
                missing_index_primary += 1
            continue
        index_ret = (end_idx - start_idx) / start_idx * 100.0
        excess = item["stock_return_pct"] - index_ret
        beat = excess > 0.0 if item["group"] == "buy" else excess < 0.0
        sample: Dict[str, Any] = {"excess_pct": excess, "beat": beat}
        fx_series = fx_by_market.get(item["market"])
        if fx_series is not None:
            fx_start = fx_series.at(item["anchor_date"])
            fx_end = fx_series.at(item["end_date"])
            if fx_start and fx_end and fx_start > 0:
                from src.services.disclosure_candidates import usd_excess_return_pct

                fx_ret = (fx_end - fx_start) / fx_start * 100.0
                sample["usd_excess_pct"] = usd_excess_return_pct(
                    item["stock_return_pct"], index_ret, fx_ret,
                )
        bucket = samples_by_horizon.setdefault(item["horizon"], {"buy": [], "sell": []})
        bucket[item["group"]].append(sample)

    by_horizon_summary = {
        horizon: {
            "buy": _summarize_benchmark_bucket(groups["buy"]),
            "sell": _summarize_benchmark_bucket(groups["sell"]),
        }
        for horizon, groups in samples_by_horizon.items()
    }
    primary_raw = samples_by_horizon.get(_PRIMARY_BENCHMARK_HORIZON, {"buy": [], "sell": []})
    primary_groups = {
        "buy": _summarize_benchmark_bucket(primary_raw["buy"]),
        "sell": _summarize_benchmark_bucket(primary_raw["sell"]),
    }
    combined_10d = _summarize_benchmark_bucket([*primary_raw["buy"], *primary_raw["sell"]])
    return {
        "primary_horizon": _PRIMARY_BENCHMARK_HORIZON,
        "min_sample": MIN_SIGNAL_SAMPLE,
        "groups": primary_groups,
        "combined_10d": combined_10d,
        "by_horizon": by_horizon_summary,
        "no_benchmark_markets": sorted(no_benchmark_markets_all),
        "no_benchmark_count": no_benchmark_count_primary,
        "missing_index_data_count": missing_index_primary,
    }


def _format_benchmark_group_line(label: str, bucket: Dict[str, Any]) -> str:
    n = int(bucket.get("n") or 0)
    beat_rate = bucket.get("beat_rate_pct")
    avg_excess = bucket.get("avg_excess_pct")
    rate_str = "n/a" if beat_rate is None else f"%{beat_rate:.0f}"
    excess_str = _pct(avg_excess)
    ci90 = bucket.get("beat_rate_ci90_pct")
    if bucket.get("sample_sufficient") and isinstance(ci90, (list, tuple)) and len(ci90) == 2:
        sample_note = f"%90 GA %{ci90[0]:.0f}–%{ci90[1]:.0f}"
    else:
        sample_note = "örnek yetersiz"
    return f"Endekse göre: {label} sinyallerinin {rate_str}'i 10 günde endeksi geçti (n={n}, ort. fark {excess_str}, {sample_note})"


def _format_benchmark_preview_line(label: str, bucket: Dict[str, Any], horizon_label: str) -> str:
    n = int(bucket.get("n") or 0)
    beat_rate = bucket.get("beat_rate_pct")
    avg_excess = bucket.get("avg_excess_pct")
    rate_str = "n/a" if beat_rate is None else f"%{beat_rate:.0f}"
    excess_str = _pct(avg_excess)
    ci90 = bucket.get("beat_rate_ci90_pct")
    if bucket.get("sample_sufficient") and isinstance(ci90, (list, tuple)) and len(ci90) == 2:
        sample_note = f"%90 GA %{ci90[0]:.0f}–%{ci90[1]:.0f}"
    else:
        sample_note = "örnek yetersiz"
    return (
        f"Endekse göre (10g henüz dolmadı · {horizon_label} ön izleme): "
        f"{label} sinyallerinin {rate_str}'i {horizon_label} ufukta endeksi geçti "
        f"(n={n}, ort. fark {excess_str}, {sample_note})"
    )


def _weekly_watch_lines(outcomes: Dict[str, Any]) -> List[str]:
    watch_stats = outcomes.get("weekly_watch") or {}
    out: List[str] = []
    if int(watch_stats.get("total") or 0) > 0 and watch_stats.get("line"):
        out.append(str(watch_stats["line"]))
    if watch_stats.get("alert_line"):
        out.append(str(watch_stats["alert_line"]))
    return out


def _format_signal_outcomes_section(outcomes: Dict[str, Any]) -> List[str]:
    if not isinstance(outcomes, dict) or not outcomes:
        return []
    completed = int(outcomes.get("completed") or 0)
    total = int(outcomes.get("total") or 0)
    status_line = _signal_outcome_status_line(outcomes)
    merged = int(outcomes.get("duplicate_checks_merged") or 0)
    merged_line = (
        f"Aynı gün tekrarlanan sinyaller tek sayıldı ({merged} kontrol birleştirildi)." if merged > 0 else None
    )
    if completed <= 0:
        if total > 0:
            lines = [f"🎯 Sinyal isabeti: {total} kontrolün hiçbiri henüz sonuçlanmadı."]
            if status_line:
                lines.append(status_line)
            if merged_line:
                lines.append(merged_line)
            lines.extend(_weekly_watch_lines(outcomes))
            return lines
        return _weekly_watch_lines(outcomes)
    hit = int(outcomes.get("hit") or 0)
    miss = int(outcomes.get("miss") or 0)
    neutral = int(outcomes.get("neutral") or 0)
    hit_rate = outcomes.get("hit_rate_pct")
    avg_ret = outcomes.get("avg_stock_return_pct")
    rate_str = "n/a" if hit_rate is None else f"%{hit_rate:.0f}"
    lines = [
        f"🎯 Sinyal isabeti (±%2 nötr bant): {completed} değerlendirme | isabet {rate_str} "
        f"({hit} doğru / {miss} yanlış / {neutral} nötr) | ort. getiri {_pct(avg_ret)}"
    ]
    if hit + miss < MIN_SIGNAL_SAMPLE:
        lines.append(
            f"Not: yönlü sonuç sayısı {hit + miss} (< {MIN_SIGNAL_SAMPLE}); isabet oranı henüz istatistiksel olarak anlamlı değil."
        )
    if status_line:
        lines.append(status_line)
    if merged_line:
        lines.append(merged_line)
    horizon_parts: List[str] = []
    for horizon, label in _HORIZON_LABELS_TR.items():
        bucket = (outcomes.get("by_horizon") or {}).get(horizon)
        if not bucket or int(bucket.get("completed") or 0) <= 0:
            continue
        h_rate = bucket.get("hit_rate_pct")
        h_rate_str = "n/a" if h_rate is None else f"%{h_rate:.0f}"
        h_denom = int(bucket.get("hit") or 0) + int(bucket.get("miss") or 0)
        horizon_parts.append(
            f"{label} {h_rate_str} ({bucket.get('hit', 0)}/{h_denom}, ort. {_pct(bucket.get('avg_stock_return_pct'))})"
        )
    if horizon_parts:
        lines.append("Ufuklar: " + " | ".join(horizon_parts))
    action_parts: List[str] = []
    for action, bucket in (outcomes.get("by_action") or {}).items():
        if int(bucket.get("completed") or 0) <= 0:
            continue
        a_rate = bucket.get("hit_rate_pct")
        a_rate_str = "n/a" if a_rate is None else f"%{a_rate:.0f}"
        a_denom = int(bucket.get("hit") or 0) + int(bucket.get("miss") or 0)
        label = _ACTION_LABELS_TR.get(action, action)
        action_parts.append(f"{label} {a_rate_str} ({bucket.get('hit', 0)}/{a_denom})")
    if action_parts:
        lines.append("Yön bazında: " + " | ".join(action_parts))
    bench = outcomes.get("benchmark_comparison") or {}
    groups = bench.get("groups") or {}
    printed_primary_bench = False
    for key, label in (("buy", "al"), ("sell", "azalt/sat")):
        bucket = groups.get(key) or {}
        if int(bucket.get("n") or 0) > 0:
            lines.append(_format_benchmark_group_line(label, bucket))
            printed_primary_bench = True
            if int(bucket.get("usd_n") or 0) > 0:
                lines.append(
                    f"Dolar bazında endeks farkı (10g, {label}, maliyet düşülmedi): "
                    f"ort. {_pct(bucket.get('avg_usd_excess_pct'))} (n={bucket.get('usd_n')}). Bu satır emir değildir."
                )
    if not printed_primary_bench:
        by_h = bench.get("by_horizon") or {}
        for preview_h in ("5d", "3d", "1d"):
            h_groups = by_h.get(preview_h) or {}
            h_label = _HORIZON_LABELS_TR.get(preview_h, preview_h)
            preview_added = False
            for key, label in (("buy", "al"), ("sell", "azalt/sat")):
                bucket = h_groups.get(key) or {}
                if int(bucket.get("n") or 0) > 0:
                    lines.append(_format_benchmark_preview_line(label, bucket, h_label))
                    preview_added = True
            if preview_added:
                break
    no_bench_markets = bench.get("no_benchmark_markets") or []
    no_bench_count = int(bench.get("no_benchmark_count") or 0)
    if no_bench_count > 0:
        markets_str = ", ".join(str(m) for m in no_bench_markets)
        lines.append(f"Endekse göre: {markets_str} pazarı için endeks yok (n={no_bench_count})")
    missing_idx = int(bench.get("missing_index_data_count") or 0)
    if missing_idx > 0:
        lines.append(f"Endekse göre: 10g karşılaştırma için endeks fiyat verisi bulunamadı (n={missing_idx})")
    lines.extend(_weekly_watch_lines(outcomes))
    return lines


def _build_short_horizon_preview_line(bench: Dict[str, Any]) -> Optional[str]:
    by_h = bench.get("by_horizon") or {}
    for preview_h in ("5d", "3d", "1d"):
        h_groups = by_h.get(preview_h) or {}
        buy_b = h_groups.get("buy") or {}
        sell_b = h_groups.get("sell") or {}
        n_prev = int(buy_b.get("n") or 0) + int(sell_b.get("n") or 0)
        if n_prev <= 0:
            continue
        beats_prev = int(buy_b.get("beats") or 0) + int(sell_b.get("beats") or 0)
        rate_prev = round(beats_prev / n_prev * 100.0, 1)
        h_label = _HORIZON_LABELS_TR.get(preview_h, preview_h)
        return (
            f"Erken ön izleme ({h_label}): son {n_prev} yönlü önerinin "
            f"%{rate_prev:.0f}'i endeksi geçti (10 günlük ana ölçüm bekleniyor)."
        )
    return None


def build_signal_accuracy_summary(
    outcomes: Optional[Dict[str, Any]],
    *,
    signal_count: Optional[int] = None,
) -> Dict[str, Any]:
    """Summarize 10d signal-vs-benchmark accuracy in plain Turkish without inventing defaults."""
    outcomes_dict = outcomes if isinstance(outcomes, dict) else {}
    bench = outcomes_dict.get("benchmark_comparison") or {}
    combined = bench.get("combined_10d") or {}
    min_sample = int(bench.get("min_sample") or MIN_SIGNAL_SAMPLE)
    n = int(combined.get("n") or 0)
    total_checks = int(outcomes_dict.get("total") or 0)
    watch_stats = outcomes_dict.get("weekly_watch") or {}
    weekly_watch_line = (
        str(watch_stats["line"])
        if int(watch_stats.get("total") or 0) > 0 and watch_stats.get("line")
        else None
    )

    has_any_signals = (signal_count > 0) if signal_count is not None else (total_checks > 0 or n > 0)
    if not has_any_signals:
        return {
            "data_status": "missing",
            "n": 0,
            "min_sample": min_sample,
            "beat_rate_pct": None,
            "avg_excess_pct": None,
            "beat_rate_ci90_pct": None,
            "proven_vs_benchmark": None,
            "summary_line": "Yapay zekâ önerileri için veri yok.",
            "preview_line": None,
            "weekly_watch_line": None,
        }

    if n < min_sample:
        return {
            "data_status": "insufficient",
            "n": n,
            "min_sample": min_sample,
            "beat_rate_pct": None,
            "avg_excess_pct": None,
            "beat_rate_ci90_pct": None,
            "proven_vs_benchmark": None,
            "summary_line": f"Yapay zekâ önerilerinin başarısı henüz ölçülüyor ({n}/{min_sample})",
            "preview_line": _build_short_horizon_preview_line(bench) if n == 0 else None,
            "weekly_watch_line": weekly_watch_line,
        }

    beat_rate = combined.get("beat_rate_pct")
    avg_excess = combined.get("avg_excess_pct")
    ci90 = combined.get("beat_rate_ci90_pct")
    proven = bool(isinstance(ci90, (list, tuple)) and len(ci90) == 2 and float(ci90[0]) > 50.0)
    rate_str = "n/a" if beat_rate is None else f"%{float(beat_rate):.0f}"
    summary_line = f"Son {n} al/sat önerisinden {rate_str}'i 10 günde endeksten iyi çıktı."
    if not proven:
        summary_line += " (Endeksi geçtiği henüz istatistiksel olarak kanıtlanmadı.)"
    return {
        "data_status": "ok",
        "n": n,
        "min_sample": min_sample,
        "beat_rate_pct": beat_rate,
        "avg_excess_pct": avg_excess,
        "beat_rate_ci90_pct": ci90,
        "proven_vs_benchmark": proven,
        "summary_line": summary_line,
        "preview_line": None,
        "weekly_watch_line": weekly_watch_line,
    }


def _update_watch_history(
    prior_history: Optional[Sequence[Dict[str, Any]]],
    *,
    week: str,
    total: int,
    watch: int,
    watch_pct: Optional[float],
) -> List[Dict[str, Any]]:
    by_week: Dict[str, Dict[str, Any]] = {}
    for entry in prior_history or []:
        w = str(entry.get("week") or "").strip()
        if w:
            by_week[w] = dict(entry)
    by_week[week] = {
        "week": week,
        "total": int(total),
        "watch": int(watch),
        "watch_pct": watch_pct,
    }
    ordered = [by_week[k] for k in sorted(by_week.keys())]
    return ordered[-12:]


def evaluate_weekly_watch_ratio(
    *,
    db_manager: Optional[Any] = None,
    market: Optional[str] = None,
    now: Optional[datetime] = None,
    days: int = 7,
    state_history: Optional[Sequence[Dict[str, Any]]] = None,
    current_week: Optional[str] = None,
) -> Dict[str, Any]:
    """Compute the past-week 'watch' ratio and detect 4 consecutive weeks > 70%."""
    ref_local = (now or datetime.now(timezone.utc)).astimezone(_ISTANBUL_TZ)
    end_utc = ref_local.astimezone(timezone.utc).replace(tzinfo=None)
    start_utc = end_utc - timedelta(days=max(1, int(days)))
    week_key = current_week or f"{ref_local.isocalendar().year}-W{ref_local.isocalendar().week:02d}"

    total = 0
    watch = 0
    duplicates_merged = 0
    try:
        from src.storage import DatabaseManager, DecisionSignalRecord

        manager = db_manager or DatabaseManager.get_instance()
        market_norm = str(market or "").strip().lower()
        with manager.get_session() as session:
            rows = (
                session.query(
                    DecisionSignalRecord.stock_code,
                    DecisionSignalRecord.action,
                    DecisionSignalRecord.market,
                    DecisionSignalRecord.created_at,
                )
                .filter(DecisionSignalRecord.created_at >= start_utc)
                .filter(DecisionSignalRecord.created_at <= end_utc)
                .all()
            )
            seen_keys = set()
            for stock_code, action, row_market, created_at in rows:
                if market_norm and str(row_market or "").strip().lower() != market_norm:
                    continue
                action_norm = str(action or "").strip().lower()
                day_str = (
                    created_at.date().isoformat()
                    if isinstance(created_at, datetime)
                    else str(created_at or "")[:10]
                )
                dedupe_key = (str(stock_code or "").strip().upper(), day_str, action_norm)
                if dedupe_key in seen_keys:
                    duplicates_merged += 1
                    continue
                seen_keys.add(dedupe_key)
                total += 1
                if action_norm == "watch":
                    watch += 1
    except Exception as exc:  # noqa: BLE001 - optional weekly telemetry, fail-open
        logger.info("[paper-benchmark] weekly watch ratio query skipped: %s", exc)
        return {
            "week": week_key,
            "total": 0,
            "watch": 0,
            "duplicates_merged": 0,
            "watch_pct": None,
            "line": None,
            "consecutive_over_70": 0,
            "alert_four_weeks_over_70": False,
            "alert_line": None,
            "history": list(state_history or []),
        }

    watch_pct = round(watch / total * 100.0, 1) if total > 0 else None
    history = _update_watch_history(
        state_history,
        week=week_key,
        total=total,
        watch=watch,
        watch_pct=watch_pct,
    )
    streak = 0
    for entry in reversed(history):
        if int(entry.get("total") or 0) > 0 and float(entry.get("watch_pct") or 0.0) > 70.0:
            streak += 1
        else:
            break
    alert_4w = streak >= 4
    line = (
        f"Bu hafta: {total} sinyal, %{watch_pct:.0f}'si izle"
        if total > 0 and watch_pct is not None
        else "Bu hafta: yeni sinyal yok"
    )
    alert_line = (
        "⚠️ İzle oranı 4 hafta üst üste %70'in üzerinde — prompt değişikliği için onayınız gerekir."
        if alert_4w
        else None
    )
    return {
        "week": week_key,
        "total": total,
        "watch": watch,
        "watch_pct": watch_pct,
        "line": line,
        "consecutive_over_70": streak,
        "alert_four_weeks_over_70": alert_4w,
        "alert_line": alert_line,
        "history": history,
    }


def format_paper_trading_report(
    summary: Dict[str, Any],
    *,
    outcome_stats: Optional[Dict[str, Any]] = None,
    watch_stats: Optional[Dict[str, Any]] = None,
) -> str:
    """Plain-text (Turkish) paper trading summary for notifications / console."""
    lines = ["📒 Sanal işlem özeti"]
    win_rate = summary.get("win_rate_pct")
    sl_count = int(summary.get("stop_loss_count") or 0)
    tp_count = int(summary.get("take_profit_count") or 0)
    extra_stops = f" | ZK/KA: {sl_count}/{tp_count}" if (sl_count or tp_count) else ""
    lines.append(
        f"İşlem: {summary.get('trade_count', 0)} | Açık pozisyon: {summary.get('open_position_count', 0)} | "
        f"Kapanan: {summary.get('closed_trade_count', 0)}{extra_stops} | Kazanma oranı: "
        f"{'n/a' if win_rate is None else f'%{win_rate:.0f}'}"
    )
    for currency, totals in (summary.get("totals_by_currency") or {}).items():
        lines.append(
            f"{currency}: gerçekleşen {totals.get('realized_pnl', 0):,.2f} | gerçekleşmeyen "
            f"{totals.get('unrealized_pnl', 0):,.2f} | piyasa değeri {totals.get('market_value', 0):,.2f}"
        )
    for benchmark in (summary.get("benchmarks") or {}).values():
        lines.append(
            f"Kıyas ({benchmark['benchmark_name']}): strateji {_pct(benchmark['strategy_return_pct'])} | "
            f"endeks {_pct(benchmark['benchmark_return_pct'])} | fark {_pct(benchmark['excess_return_pct'])} | "
            f"dolar bazında {_pct(benchmark['usd_return_pct'])} (USD/TRY {_pct(benchmark['fx_change_pct'])})"
        )
    for position in summary.get("positions") or []:
        stop_val = position.get("stop_loss")
        tp_val = position.get("take_profit")
        atr_pct = position.get("atr_pct")
        risk_parts: List[str] = []
        if stop_val is not None and tp_val is not None:
            risk_parts.append(f"ZK {stop_val:,.2f} / KA {tp_val:,.2f}")
        if atr_pct is not None:
            risk_parts.append(f"ATR %{atr_pct:.1f}")
        risk_suffix = f" ({', '.join(risk_parts)})" if risk_parts else ""
        lines.append(
            f"- {position['stock_code']}: {position['quantity']:g} adet, maliyet {position['avg_cost']:,.2f}, "
            f"son {position['last_close'] if position['last_close'] is not None else 'n/a'}, "
            f"K/Z {_pct(position.get('unrealized_pnl_pct'))}{risk_suffix}"
        )
    effective_outcomes = dict(outcome_stats if outcome_stats is not None else (summary.get("signal_outcomes") or {}))
    if watch_stats and "weekly_watch" not in effective_outcomes:
        effective_outcomes["weekly_watch"] = watch_stats
    lines.extend(_format_signal_outcomes_section(effective_outcomes))
    if not effective_outcomes.get("total") and watch_stats and int(watch_stats.get("total") or 0) > 0:
        if watch_stats.get("line"):
            lines.append(str(watch_stats["line"]))
        if watch_stats.get("alert_line"):
            lines.append(str(watch_stats["alert_line"]))
    lines.append("Not: sanal işlemdir; komisyon, kayma ve vergi dahil değildir.")
    return "\n".join(lines)


def _load_weekly_state(path: Path) -> Dict[str, Any]:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else {}
    except (FileNotFoundError, OSError, ValueError):
        return {}


def _save_weekly_state(path: Path, state: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(state, ensure_ascii=False, indent=0)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=".weekly_report_", suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(payload)
    os.replace(tmp_name, path)


def _crypto_trend_weekly_text() -> str:
    """Crypto trend paper book summary for the weekly report ("" when disabled / not started)."""
    try:
        from src.config import get_config

        config = get_config()
        if not getattr(config, "crypto_trend_enabled", False):
            return ""
        from src.services.crypto_trend_strategy import TrendConfig
        from src.services.strategy_paper_book import StrategyPaperBook, format_book_report

        book = StrategyPaperBook(config=TrendConfig(assets=tuple(config.crypto_trend_assets)),
                                 initial_capital=float(config.crypto_trend_capital))
        summary = book.summary()
        return format_book_report(summary) if summary.get("days") else ""
    except Exception as exc:  # noqa: BLE001 - optional section, fail-open
        logger.info("[weekly-report] crypto trend section skipped: %s", exc)
        return ""


def _live_scanner_weekly_text() -> str:
    """One-line live scanner progress for the weekly report ("" when it has not started)."""
    try:
        from src.services.live_scanner import ScannerSettings, ScannerStore, format_scanner_weekly_line

        state = ScannerStore().load_state()
        if not state:
            return ""
        try:
            fee_bps = ScannerSettings.from_config().fee_bps
        except Exception:  # noqa: BLE001 - a config miss must not drop the rest of the report
            fee_bps = 10.0
        return format_scanner_weekly_line(state, fee_bps=fee_bps)
    except Exception as exc:  # noqa: BLE001 - optional section, fail-open
        logger.info("[weekly-report] live scanner section skipped: %s", exc)
        return ""


def _quant_paper_weekly_text() -> str:
    """PAA & Meta-Portfolio A StrategyPaperBook summary for the weekly report."""
    try:
        from src.config import get_config

        config = get_config()
        if not getattr(config, "quant_paper_enabled", False):
            return ""
        from src.quant.paper_book import get_quant_paper_books_status, resolve_active_quant_paper_strategies

        res = get_quant_paper_books_status(
            strategies=tuple(resolve_active_quant_paper_strategies(getattr(config, "quant_paper_strategies", None))),
            initial_capital=float(getattr(config, "quant_paper_capital", 10000.0)),
            cost_bps=float(getattr(config, "quant_paper_cost_bps", 5.0)),
            rebalance_mode=str(getattr(config, "quant_paper_rebalance_mode", "monthly")),
        )
        active = [b.get("report_text") for b in (res.get("books") or []) if b.get("days") and b.get("report_text")]
        return "\n\n".join(active)
    except Exception as exc:  # noqa: BLE001 - optional section, fail-open
        logger.info("[weekly-report] quant paper section skipped: %s", exc)
        return ""


def _signal_scorecard_weekly_text(db_manager: Optional[Any], market: Optional[str], now: datetime) -> str:
    """Every signal (watch included) against its index, for the weekly report ("" without signals)."""
    try:
        from src.services.signal_scorecard import build_signal_scorecard, format_signal_scorecard

        card = build_signal_scorecard(db_manager=db_manager, market=market, now=now.astimezone(timezone.utc))
        return format_signal_scorecard(card) if card["measured"] else ""
    except Exception as exc:  # noqa: BLE001 - optional weekly section, fail-open
        logger.warning("[weekly-report] signal scorecard section skipped: %s", exc)
        return ""


def maybe_send_weekly_performance_report(
    *,
    notifier: Any = None,
    db_manager: Optional[Any] = None,
    state_path: Optional[Path] = None,
    now: Optional[datetime] = None,
    history: HistoryProvider = yfinance_history,
    market: Optional[str] = None,
    force: bool = False,
    after_hour: int = 18,
) -> bool:
    """Evaluate signal outcomes and, on Friday after close (Istanbul), send the weekly report once.

    Always runs :func:`evaluate_signal_outcomes` so forward outcomes stay fresh
    after daily runs. Sends the notification at most once per ISO week unless
    ``force=True``. Fail-open: never raises.
    """
    outcomes = evaluate_signal_outcomes(market=market, db_manager=db_manager, history_provider=history)
    local_now = (now or datetime.now(timezone.utc)).astimezone(_ISTANBUL_TZ)
    if not force and (local_now.weekday() != 4 or local_now.hour < int(after_hour)):
        return False

    iso = local_now.isocalendar()
    iso_week = f"{iso.year}-W{iso.week:02d}"
    target_state = Path(state_path or DEFAULT_WEEKLY_REPORT_STATE_PATH)
    state = _load_weekly_state(target_state)
    if not force and state.get("last_sent_week") == iso_week:
        return False

    watch_stats = evaluate_weekly_watch_ratio(
        db_manager=db_manager,
        market=market,
        now=local_now,
        state_history=state.get("watch_history"),
        current_week=iso_week,
    )

    try:
        from src.services.paper_trading_service import PaperTradingService
        from src.config import get_config

        cfg = get_config()
        scorecard_text = _signal_scorecard_weekly_text(db_manager, market, local_now)
        if bool(getattr(cfg, "notification_simple_mode", False)):
            from src.services.simple_investor_brief import build_simple_investor_brief
            from src.services.simple_notification import format_simple_morning_summary

            brief = build_simple_investor_brief(
                db_manager=db_manager,
                signal_summary_loader=lambda: build_signal_accuracy_summary(
                    outcomes,
                    signal_count=max(int(outcomes.get("total") or 0), int(watch_stats.get("total") or 0)) or None,
                ),
            )
            text = format_simple_morning_summary(brief, weekly_watch=watch_stats)
            scanner_text = _live_scanner_weekly_text()
            if scanner_text:
                text = f"{text}\n{scanner_text}"
            if scorecard_text:
                text = f"{text}\n\n{scorecard_text}"
            if notifier is None:
                from src.notification import NotificationService

                notifier = NotificationService()
            delivered = bool(notifier.send(text, dedup_key=f"weekly-performance:{iso_week}:simple"))
            if delivered:
                _save_weekly_state(
                    target_state,
                    {
                        "last_sent_week": iso_week,
                        "sent_at": local_now.isoformat(),
                        "mode": "simple",
                        "watch_history": watch_stats.get("history") or [],
                    },
                )
            return delivered

        summary = PaperTradingService(db_manager=db_manager).get_summary(
            include_benchmarks=True,
            benchmark_history=history,
        )
        crypto_text = _crypto_trend_weekly_text()
        quant_text = _quant_paper_weekly_text()
        scanner_text = _live_scanner_weekly_text()
        stock_activity = (
            summary.get("trade_count", 0)
            or int(outcomes.get("total") or 0)
            or int(watch_stats.get("total") or 0)
        )
        if not stock_activity and not crypto_text and not quant_text and not scanner_text:
            return False
        text = (
            format_paper_trading_report(summary, outcome_stats=outcomes, watch_stats=watch_stats)
            if stock_activity
            else ""
        )
        if crypto_text:
            text = f"{text}\n\n{crypto_text}" if text else crypto_text
        if quant_text:
            text = f"{text}\n\n{quant_text}" if text else quant_text
        if scanner_text:
            text = f"{text}\n\n{scanner_text}" if text else scanner_text
        if scorecard_text:
            text = f"{text}\n\n{scorecard_text}" if text else scorecard_text
        if notifier is None:
            from src.notification import NotificationService

            notifier = NotificationService()
        delivered = bool(notifier.send(text, dedup_key=f"weekly-performance:{iso_week}"))
        if delivered:
            _save_weekly_state(
                target_state,
                {
                    "last_sent_week": iso_week,
                    "sent_at": local_now.isoformat(),
                    "watch_history": watch_stats.get("history") or [],
                },
            )
        return delivered
    except Exception as exc:  # noqa: BLE001 - fail-open
        logger.warning("[paper-benchmark] weekly report failed: %s", exc)
        return False


def sync_signal_and_watchlist_bars(
    *,
    db_manager: Optional[Any] = None,
    codes: Optional[Sequence[str]] = None,
    include_watchlist: bool = True,
    include_benchmarks: bool = True,
    lookback_days: int = 20,
    max_workers: int = 4,
    today: Optional[date] = None,
    bar_fetcher: Optional[Callable[..., int]] = None,
) -> Dict[str, Any]:
    """Fetch recent daily OHLCV bars into ``stock_daily`` for pending signals and STOCK_LIST.

    Reuses ``DecisionSignalOutcomeService._fetch_and_store_daily_bars`` without
    invoking LLMs or search scrapers. Fail-open per ticker.
    """
    from concurrent.futures import ThreadPoolExecutor, as_completed
    from src.config import get_config
    from src.services.decision_signal_extractor import get_market_for_stock, normalize_stock_code
    from src.services.decision_signal_outcome_service import (
        DecisionSignalOutcomeService,
        DecisionSignalRepository,
    )

    ref_today = today or datetime.now(_ISTANBUL_TZ).date()
    start_date = ref_today - timedelta(days=max(int(lookback_days), 5))
    service = DecisionSignalOutcomeService(db_manager=db_manager, refill_missing_bars=True, today=ref_today)
    signal_repo = DecisionSignalRepository(db_manager)

    raw_codes: List[str] = []
    if codes is not None:
        raw_codes.extend(codes)
    else:
        signal_records, _ = signal_repo.list(page=1, page_size=500)
        for sig in signal_records:
            if getattr(sig, "stock_code", None):
                raw_codes.append(str(sig.stock_code))
        if include_watchlist:
            try:
                cfg = get_config()
                raw_codes.extend(getattr(cfg, "stock_list", None) or [])
            except Exception as exc:  # noqa: BLE001 - optional config
                logger.warning("[paper-benchmark] config watchlist unavailable during bar sync: %s", exc)

    unique_codes: List[str] = []
    seen_upper: set[str] = set()
    markets_seen: set[str] = set()
    for item in raw_codes:
        norm = normalize_stock_code(str(item or "").strip())
        key = norm.upper()
        if norm and key not in seen_upper:
            seen_upper.add(key)
            unique_codes.append(norm)
            mkt = get_market_for_stock(norm)
            if mkt:
                markets_seen.add(mkt)

    if include_benchmarks:
        if "tr" in markets_seen and "XU100.IS" not in seen_upper:
            unique_codes.append("XU100.IS")
            seen_upper.add("XU100.IS")
        if "us" in markets_seen and "SPY" not in seen_upper:
            unique_codes.append("SPY")
            seen_upper.add("SPY")

    fetcher = bar_fetcher or service._fetch_and_store_daily_bars
    synced = 0
    failed: List[str] = []
    total_rows = 0

    def _sync_one(sym: str) -> int:
        return int(fetcher(code=sym, start_date=start_date, end_date=ref_today) or 0)

    workers = max(1, min(int(max_workers or 1), max(len(unique_codes), 1)))
    if workers == 1:
        for sym in unique_codes:
            try:
                rows_saved = _sync_one(sym)
                if rows_saved > 0:
                    synced += 1
                    total_rows += rows_saved
            except Exception as exc:  # noqa: BLE001
                logger.warning("[paper-benchmark] bar sync failed for %s: %s", sym, exc)
                failed.append(sym)
    else:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = {pool.submit(_sync_one, sym): sym for sym in unique_codes}
            for fut in as_completed(futures):
                sym = futures[fut]
                try:
                    rows_saved = fut.result()
                    if rows_saved > 0:
                        synced += 1
                        total_rows += rows_saved
                except Exception as exc:  # noqa: BLE001
                    logger.warning("[paper-benchmark] bar sync failed for %s: %s", sym, exc)
                    failed.append(sym)

    return {
        "requested": len(unique_codes),
        "synced": synced,
        "rows_saved": total_rows,
        "failed": sorted(failed),
    }


__all__: List[str] = [
    "BENCHMARKS",
    "DEFAULT_WEEKLY_REPORT_STATE_PATH",
    "build_signal_accuracy_summary",
    "compute_benchmarks",
    "compute_market_benchmark",
    "evaluate_signal_outcomes",
    "evaluate_weekly_watch_ratio",
    "format_paper_trading_report",
    "maybe_send_weekly_performance_report",
    "sync_signal_and_watchlist_bars",
    "yfinance_history",
]
