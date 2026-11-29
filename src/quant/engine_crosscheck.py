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


def _require_vectorbt():
    try:
        import vectorbt as vbt
    except ImportError as exc:
        raise RuntimeError(
            "vectorbt kurulu değil. Kurulum: pip install -r requirements-research.txt"
        ) from exc
    return vbt


def equity_stats(equity: pd.Series) -> Dict[str, float]:
    """CAGR, Sharpe (rf=0, 365 days), max drawdown and total return of an equity curve."""
    equity = equity.dropna()
    if len(equity) < 2 or equity.iloc[0] <= 0:
        raise ValueError("equity curve needs at least two positive points")
    returns = equity.pct_change().dropna()
    years = (len(equity) - 1) / DAYS_PER_YEAR
    growth = float(equity.iloc[-1] / equity.iloc[0])
    vol = float(returns.std()) * math.sqrt(DAYS_PER_YEAR)
    return {
        "total_return_pct": round((growth - 1) * 100, 2),
        "cagr_pct": round((growth ** (1 / years) - 1) * 100, 2),
        "sharpe": round(float(returns.mean()) * DAYS_PER_YEAR / vol, 3) if vol > 0 else float("nan"),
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
                                          fees=fee, init_cash=10_000.0, cash_sharing=True, group_by=True, freq="1D")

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
