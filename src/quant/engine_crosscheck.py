# -*- coding: utf-8 -*-
"""Re-run the crypto 5-SMA trend rule in vectorbt and compare it with our two engines.

Our numbers come from two home-grown engines: the sleeve engine
(``crypto_trend_strategy.run_backtest``, same model as the paper book and the
live scanner) and the tournament engine (``backtest_weight_matrix``, daily
rebalanced target weights). An engine bug (look-ahead, missing cost) would
inflate both silently, so the same rule is rebuilt in an independent library:

- ``vbt_sleeves``: one all-in/all-out sleeve per (asset, SMA); must match the sleeve engine.
- ``vbt_daily_rebalance``: target weights rebalanced every day, drift trades charged;
  must stay close to the tournament engine, which charges only signal changes.
- ``vbt_sleeves_delay_1d``: same sleeves executed one close later; a sensitivity
  check, not a pass/fail engine comparison.

The frozen equity strategies (paa, meta_a, v3_trp) get the same treatment in
``run_equity_crosscheck``: the tournament engine (source of the backtest and of
the forward-exam expectation) vs vectorbt, and the monthly paper book (what the
forward exam actually trades) replayed in a temporary folder vs vectorbt fed
with the book's own rebalance decisions. Frozen code and the real paper books
are only read, never changed.

vectorbt is a research-only dependency (``requirements-research.txt``).
"""

from __future__ import annotations

import math
from datetime import date
from typing import Any, Dict, Optional, Sequence

import pandas as pd

from src.services.crypto_trend_strategy import DEFAULT_COST_PCT, DEFAULT_SMA_WINDOWS, TrendConfig, run_backtest

DEFAULT_OOS_START = "2022-01-01"
SLEEVE_CAGR_TOLERANCE_PCT = 0.1
REBALANCE_CAGR_TOLERANCE_PCT = 0.5
DAYS_PER_YEAR = 365
ETF_DAYS_PER_YEAR = 252
BOOK_CAGR_TOLERANCE_PCT = 0.1
FORWARD_EXAM_DAYS = 120


def _require_vectorbt():
    try:
        import vectorbt as vbt
    except ImportError as exc:
        raise RuntimeError(
            "vectorbt kurulu değil. Kurulum: pip install -r requirements-research.txt"
        ) from exc
    return vbt


def equity_stats(equity: pd.Series, periods_per_year: int = DAYS_PER_YEAR) -> Dict[str, float]:
    """CAGR, Sharpe (rf=0), max drawdown and total return; 365 bars/year for crypto, 252 for ETFs."""
    equity = equity.dropna()
    if len(equity) < 2 or equity.iloc[0] <= 0:
        raise ValueError("equity curve needs at least two positive points")
    returns = equity.pct_change().dropna()
    years = (len(equity) - 1) / periods_per_year
    growth = float(equity.iloc[-1] / equity.iloc[0])
    vol = float(returns.std()) * math.sqrt(periods_per_year)
    return {
        "total_return_pct": round((growth - 1) * 100, 2),
        "cagr_pct": round((growth ** (1 / years) - 1) * 100, 2),
        "sharpe": round(float(returns.mean()) * periods_per_year / vol, 3) if vol > 0 else float("nan"),
        "max_drawdown_pct": round(float((equity / equity.cummax() - 1).min()) * 100, 2),
    }


def _sleeve_flags(prices: pd.DataFrame, assets: Sequence[str], windows: Sequence[int]) -> pd.DataFrame:
    return pd.DataFrame({
        (a, n): prices[a] > prices[a].rolling(n, min_periods=n).mean() for a in assets for n in windows
    })


def run_crosscheck(
    prices: pd.DataFrame,
    *,
    assets: Sequence[str] = ("BTC-USD", "ETH-USD"),
    windows: Sequence[int] = DEFAULT_SMA_WINDOWS,
    cost_pct: float = DEFAULT_COST_PCT,
    start: str = DEFAULT_OOS_START,
    end: Optional[str] = None,
) -> Dict[str, Any]:
    vbt = _require_vectorbt()
    from src.quant.strategies.engine import StrategySpec, backtest_weight_matrix
    from src.quant.strategies.library import _build_crypto_5sma_ensemble

    frame = prices[list(assets)].sort_index().ffill()
    if end:
        frame = frame[frame.index <= pd.Timestamp(end)]
    fee = cost_pct / 100.0
    start_ts = pd.Timestamp(start)

    sleeve = run_backtest(frame, TrendConfig(assets=tuple(assets), sma_windows=tuple(windows), cost_pct=cost_pct),
                          start=start_ts.date())
    # The sleeve engine starts once every SMA is warm; align vectorbt to the same first day.
    first_day = pd.Timestamp(sleeve["start"])

    spec = StrategySpec(strategy_id="CRYPTO_5SMA_ENSEMBLE", name="crosscheck", universe="crypto",
                        category="Crypto Trend", description="", cost_bps=cost_pct * 100, trading_days_per_year=365)
    tournament = backtest_weight_matrix(frame, _build_crypto_5sma_ensemble(frame), spec, oos_start=start)

    flags = _sleeve_flags(frame, assets, windows)
    sleeve_prices = pd.DataFrame({key: frame[key[0]] for key in flags.columns})
    keep = flags.index >= first_day
    flags, sleeve_prices = flags[keep], sleeve_prices[keep]
    per_sleeve_cash = 10_000.0 / flags.shape[1]

    def _sleeves(signal: pd.DataFrame):
        pf = vbt.Portfolio.from_signals(sleeve_prices, entries=signal, exits=~signal, fees=fee,
                                        init_cash=per_sleeve_cash, freq="1D")
        return pf.value().sum(axis=1), int(pf.orders.count().sum())

    vbt_eq, vbt_orders = _sleeves(flags)
    delay_eq, delay_orders = _sleeves(flags.shift(1, fill_value=False).astype(bool))

    target = _build_crypto_5sma_ensemble(frame)
    target = target[target.index >= start_ts]
    rebalance = vbt.Portfolio.from_orders(frame.loc[target.index, target.columns], size=target, size_type="targetpercent",
                                          fees=fee, init_cash=10_000.0, cash_sharing=True, group_by=True,
                                          call_seq="auto", freq="1D")

    engines = {
        "sleeve_engine": {**equity_stats(sleeve["equity"]), "trades": sleeve["trade_count"]},
        "vbt_sleeves": {**equity_stats(vbt_eq), "trades": vbt_orders},
        "tournament_engine": {
            "cagr_pct": tournament.oos.cagr_pct, "sharpe": tournament.oos.sharpe,
            "max_drawdown_pct": tournament.oos.max_drawdown_pct, "total_return_pct": tournament.oos.total_return_pct,
            "trades": None,
        },
        "vbt_daily_rebalance": {**equity_stats(rebalance.value()), "trades": int(rebalance.orders.count())},
        "vbt_sleeves_delay_1d": {**equity_stats(delay_eq), "trades": delay_orders},
    }
    sleeve_diff = round(abs(engines["sleeve_engine"]["cagr_pct"] - engines["vbt_sleeves"]["cagr_pct"]), 2)
    rebalance_diff = round(abs(engines["tournament_engine"]["cagr_pct"] - engines["vbt_daily_rebalance"]["cagr_pct"]), 2)
    checks = {
        "sleeve_match": {
            "cagr_diff_pct": sleeve_diff, "tolerance_pct": SLEEVE_CAGR_TOLERANCE_PCT,
            "trades_equal": engines["sleeve_engine"]["trades"] == engines["vbt_sleeves"]["trades"],
            "pass": sleeve_diff <= SLEEVE_CAGR_TOLERANCE_PCT
            and engines["sleeve_engine"]["trades"] == engines["vbt_sleeves"]["trades"],
        },
        "tournament_match": {
            "cagr_diff_pct": rebalance_diff, "tolerance_pct": REBALANCE_CAGR_TOLERANCE_PCT,
            "pass": rebalance_diff <= REBALANCE_CAGR_TOLERANCE_PCT,
        },
    }
    delay_cost = round(engines["sleeve_engine"]["cagr_pct"] - engines["vbt_sleeves_delay_1d"]["cagr_pct"], 2)
    return {
        "start": first_day.date().isoformat(),
        "end": sleeve["end"],
        "assets": list(assets),
        "sma_windows": list(windows),
        "cost_pct_per_side": cost_pct,
        "vectorbt_version": vbt.__version__,
        "engines": engines,
        "checks": checks,
        "delay_1d_cagr_cost_pct": delay_cost,
        "pass": all(c["pass"] for c in checks.values()),
        "generated_on": date.today().isoformat(),
    }


def _replay_paper_book(key: str, frame: pd.DataFrame, start: pd.Timestamp):
    """Run the real paper-book engine over history in a throwaway folder; returns (book, history frame)."""
    import tempfile
    from pathlib import Path

    from src.quant.paper_book import build_quant_paper_book

    with tempfile.TemporaryDirectory() as tmp:
        book, weight_fn = build_quant_paper_book(key, book_dir=Path(tmp))
        bench = frame[book.benchmark_symbol].dropna()
        frame = frame.loc[bench.index]
        first = frame.index[frame.index >= start][0]
        # A new book starts on the latest close; seed it on ``first`` to replay the whole period.
        book._init_state(first.date(), float(frame.at[first, book.benchmark_symbol]))
        book.step(frame, weight_fn, today=frame.index[-1].date())
    history = pd.DataFrame(book.state["history"])
    history.index = pd.DatetimeIndex(pd.to_datetime(history["date"]).values)
    return book, weight_fn, history


def run_equity_crosscheck(
    key: str,
    prices: pd.DataFrame,
    *,
    start: str = DEFAULT_OOS_START,
    end: Optional[str] = None,
) -> Dict[str, Any]:
    """Tournament engine vs vectorbt and paper book vs vectorbt for one frozen equity strategy."""
    vbt = _require_vectorbt()
    from src.quant.strategies.engine import StrategySpec, backtest_weight_matrix

    frame = prices.sort_index().ffill()
    if end:
        frame = frame[frame.index <= pd.Timestamp(end)]
    start_ts = pd.Timestamp(start)
    book, weight_fn, history = _replay_paper_book(key, frame, start_ts)
    fee = book.cost_bps / 10_000.0

    weights = weight_fn(frame)
    spec = StrategySpec(strategy_id=key, name=key, universe="us_etf", category="crosscheck", description="",
                        cost_bps=book.cost_bps)
    tournament = backtest_weight_matrix(frame, weights, spec, oos_start=start)

    def _rebalance(sizes: pd.DataFrame):
        cols = [c for c in sizes.columns if c in frame.columns]
        px = frame.loc[sizes.index, cols].ffill()
        # call_seq="auto" sells before buying, as both of our engines do; column order would starve buys of cash.
        return vbt.Portfolio.from_orders(px, size=sizes[cols].set_axis(px.index), size_type="targetpercent", fees=fee,
                                         init_cash=book.initial_capital, cash_sharing=True, group_by=True,
                                         call_seq="auto", freq="1D")

    daily = _rebalance(weights[weights.index >= history.index[0]].fillna(0.0))
    symbols = sorted({s for row in history["target_weights"] for s in row} | set(weights.columns))
    decisions = pd.DataFrame(float("nan"), index=history.index, columns=symbols)
    for ts, row in history.iterrows():
        if row["rebalanced"] or ts == history.index[0]:
            decisions.loc[ts] = 0.0
            for sym, w in row["target_weights"].items():
                decisions.at[ts, sym] = w
    replay = _rebalance(decisions)

    oos = tournament.oos
    engines = {
        "tournament_engine": {"cagr_pct": oos.cagr_pct, "sharpe": oos.sharpe, "max_drawdown_pct": oos.max_drawdown_pct,
                              "total_return_pct": oos.total_return_pct, "trades": None},
        "vbt_daily_rebalance": {**equity_stats(daily.value(), ETF_DAYS_PER_YEAR), "trades": int(daily.orders.count())},
        "paper_book_engine": {**equity_stats(history["nav"], ETF_DAYS_PER_YEAR), "trades": len(book.state["trades"])},
        "vbt_book_decisions": {**equity_stats(replay.value(), ETF_DAYS_PER_YEAR), "trades": int(replay.orders.count())},
    }
    t_diff = round(abs(oos.cagr_pct - engines["vbt_daily_rebalance"]["cagr_pct"]), 2)
    b_diff = round(abs(engines["paper_book_engine"]["cagr_pct"] - engines["vbt_book_decisions"]["cagr_pct"]), 2)
    gap = round(engines["paper_book_engine"]["cagr_pct"] - oos.cagr_pct, 2)
    month = pd.Series(weights.index.to_period("M"), index=weights.index)
    recent = weights.index >= history.index[0]
    changed = weights.diff().abs().sum(axis=1) > 1e-6
    intra_month = int((changed & month.eq(month.shift(1)))[recent].sum())
    checks = {
        "tournament_match": {"cagr_diff_pct": t_diff, "tolerance_pct": REBALANCE_CAGR_TOLERANCE_PCT,
                             "pass": t_diff <= REBALANCE_CAGR_TOLERANCE_PCT},
        "book_match": {"cagr_diff_pct": b_diff, "tolerance_pct": BOOK_CAGR_TOLERANCE_PCT,
                       "pass": b_diff <= BOOK_CAGR_TOLERANCE_PCT},
    }
    return {
        "strategy_key": key,
        "label": book.label,
        "start": history.index[0].date().isoformat(),
        "end": history.index[-1].date().isoformat(),
        "cost_bps_per_side": book.cost_bps,
        "rebalance": f"{book.rebalance_mode}, band %{book.rebalance_band_pct}",
        "vectorbt_version": vbt.__version__,
        "engines": engines,
        "checks": checks,
        # Informational: the forward exam compares the monthly book with the tournament engine's distribution.
        "book_vs_tournament_cagr_pct": gap,
        "book_vs_tournament_per_exam_pct": round(gap * FORWARD_EXAM_DAYS / ETF_DAYS_PER_YEAR, 2),
        "intra_month_weight_changes": intra_month,
        "pass": all(c["pass"] for c in checks.values()),
        "generated_on": date.today().isoformat(),
    }


_EQUITY_LABELS = {
    "tournament_engine": "Turnuva motoru (geçmiş test + ileri sınav beklentisi)",
    "vbt_daily_rebalance": "vectorbt · aynı ağırlıklar, günlük dengeleme",
    "paper_book_engine": "Sanal defter motoru (aylık, %1 bant)",
    "vbt_book_decisions": "vectorbt · defterin dengeleme kararları",
}


def format_equity_crosscheck_markdown(results: Sequence[Dict[str, Any]]) -> str:
    lines = ["# Motor sağlaması: dondurulmuş hisse stratejileri", ""]
    for res in results:
        lines += [
            f"## {res['strategy_key']} — {res['label']} ({res['start']} → {res['end']})",
            "",
            f"Maliyet {res['cost_bps_per_side']} bps/yön · defter {res['rebalance']} · vectorbt {res['vectorbt_version']}",
            "",
            "| Motor | CAGR % | Sharpe | En büyük düşüş % | Toplam % | İşlem |",
            "| :--- | ---: | ---: | ---: | ---: | ---: |",
        ]
        for key, label in _EQUITY_LABELS.items():
            row = res["engines"][key]
            trades = "—" if row.get("trades") is None else str(row["trades"])
            lines.append(f"| {label} | {row['cagr_pct']} | {row['sharpe']} | {row['max_drawdown_pct']} | "
                         f"{row['total_return_pct']} | {trades} |")
        tm, bm = res["checks"]["tournament_match"], res["checks"]["book_match"]
        lines += [
            "",
            f"- Turnuva motoru ↔ vectorbt: CAGR farkı {tm['cagr_diff_pct']} puan (sınır {tm['tolerance_pct']})"
            f" → {'GEÇTİ' if tm['pass'] else 'KALDI'}",
            f"- Sanal defter ↔ vectorbt (aynı kararlar): CAGR farkı {bm['cagr_diff_pct']} puan (sınır {bm['tolerance_pct']})"
            f" → {'GEÇTİ' if bm['pass'] else 'KALDI'}",
            f"- Model farkı (bilgi): defter turnuva motorundan yılda {res['book_vs_tournament_cagr_pct']} puan farklı;"
            f" 120 günlük sınavda yaklaşık {res['book_vs_tournament_per_exam_pct']} puan."
            f" Ay içi ağırlık değişikliği: {res['intra_month_weight_changes']} (defter bunları ay başına kadar uygulamaz).",
            "",
        ]
    return "\n".join(lines)


_LABELS = {
    "sleeve_engine": "Dilim motoru (sanal defter / tarayıcı)",
    "vbt_sleeves": "vectorbt · aynı dilimler",
    "tournament_engine": "Turnuva motoru",
    "vbt_daily_rebalance": "vectorbt · günlük dengeleme (kayma maliyeti dahil)",
    "vbt_sleeves_delay_1d": "vectorbt · dilimler, 1 gün gecikmeli işlem",
}


def format_crosscheck_markdown(result: Dict[str, Any]) -> str:
    lines = [
        f"# Motor sağlaması: kripto 5-SMA trend ({result['start']} → {result['end']})",
        "",
        f"Varlıklar {', '.join(result['assets'])} · SMA {result['sma_windows']} · maliyet %{result['cost_pct_per_side']}/yön"
        f" · vectorbt {result['vectorbt_version']}",
        "",
        "| Motor | CAGR % | Sharpe | En büyük düşüş % | Toplam % | İşlem |",
        "| :--- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for key, label in _LABELS.items():
        row = result["engines"][key]
        trades = "—" if row.get("trades") is None else str(row["trades"])
        lines.append(f"| {label} | {row['cagr_pct']} | {row['sharpe']} | {row['max_drawdown_pct']} | "
                     f"{row['total_return_pct']} | {trades} |")
    sm, tm = result["checks"]["sleeve_match"], result["checks"]["tournament_match"]
    lines += [
        "",
        f"- Dilim motoru ↔ vectorbt: CAGR farkı {sm['cagr_diff_pct']} puan (sınır {sm['tolerance_pct']}),"
        f" işlem sayısı {'aynı' if sm['trades_equal'] else 'FARKLI'} → {'GEÇTİ' if sm['pass'] else 'KALDI'}",
        f"- Turnuva motoru ↔ vectorbt günlük dengeleme: CAGR farkı {tm['cagr_diff_pct']} puan"
        f" (sınır {tm['tolerance_pct']}) → {'GEÇTİ' if tm['pass'] else 'KALDI'}",
    ]
    cost = result["delay_1d_cagr_cost_pct"]
    direction = "düşüyor" if cost >= 0 else "yükseliyor"
    lines.append(f"- Duyarlılık: işlem 1 gün gecikirse CAGR {abs(cost)} puan {direction}"
                 " (yön dönemden döneme değişir; tek dönemden kural çıkarılmaz).")
    return "\n".join(lines) + "\n"
