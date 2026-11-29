# -*- coding: utf-8 -*-
"""Engine cross-check: our crypto trend engines vs an independent vectorbt rebuild."""

from __future__ import annotations

import builtins
import warnings

import numpy as np
import pandas as pd
import pytest

from src.quant import engine_crosscheck as xc


def _synthetic_prices(days: int = 900, seed: int = 7) -> pd.DataFrame:
    """Two coins with alternating bull/bear regimes so every SMA flips many times."""
    rng = np.random.default_rng(seed)
    idx = pd.date_range("2019-01-01", periods=days, freq="D")
    regime = np.where((np.arange(days) // 120) % 2 == 0, 0.004, -0.003)
    out = {}
    for name, start in (("BTC-USD", 4000.0), ("ETH-USD", 150.0)):
        rets = regime + rng.normal(0, 0.03, days)
        out[name] = start * np.exp(np.cumsum(rets))
    return pd.DataFrame(out, index=idx)


def test_equity_stats_matches_hand_computation() -> None:
    equity = pd.Series([100.0, 110.0, 99.0, 121.0], index=pd.date_range("2024-01-01", periods=4))
    stats = xc.equity_stats(equity)
    assert stats["total_return_pct"] == 21.0
    assert stats["max_drawdown_pct"] == -10.0
    assert stats["cagr_pct"] == round((1.21 ** (365 / 3) - 1) * 100, 2)
    with pytest.raises(ValueError):
        xc.equity_stats(pd.Series([100.0]))


def test_missing_vectorbt_gives_install_hint(monkeypatch) -> None:
    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "vectorbt":
            raise ImportError("no vectorbt")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    with pytest.raises(RuntimeError, match="requirements-research.txt"):
        xc.run_crosscheck(_synthetic_prices())


def test_engines_agree_with_vectorbt_on_synthetic_prices() -> None:
    pytest.importorskip("vectorbt")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", FutureWarning)
        result = xc.run_crosscheck(_synthetic_prices(), start="2019-10-01")
    engines = result["engines"]
    assert engines["sleeve_engine"]["trades"] > 20
    assert result["checks"]["sleeve_match"]["pass"], result["checks"]
    assert result["checks"]["tournament_match"]["pass"], result["checks"]
    # Delaying by one close can push a sleeve's last signal past the final day: at most one order per sleeve.
    assert abs(engines["vbt_sleeves_delay_1d"]["trades"] - engines["vbt_sleeves"]["trades"]) <= 10
    markdown = xc.format_crosscheck_markdown(result)
    assert "GEÇTİ" in markdown and "KALDI" not in markdown


def test_crosscheck_detects_a_broken_engine(monkeypatch) -> None:
    """A cost bug in our sleeve engine must fail the comparison, not be absorbed by the tolerance."""
    pytest.importorskip("vectorbt")
    real = xc.run_backtest

    def zero_cost_backtest(prices, config, **kwargs):
        broken = xc.TrendConfig(assets=config.assets, sma_windows=config.sma_windows, cost_pct=0.0)
        return real(prices, broken, **kwargs)

    monkeypatch.setattr(xc, "run_backtest", zero_cost_backtest)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", FutureWarning)
        result = xc.run_crosscheck(_synthetic_prices(), start="2019-10-01")
    assert not result["checks"]["sleeve_match"]["pass"]
    assert not result["pass"]


def _synthetic_etf_prices(days: int = 1100, seed: int = 11) -> pd.DataFrame:
    from src.quant.data_loader import US_ETF_UNIVERSE

    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2019-01-01", periods=days)
    regime = np.where((np.arange(days) // 150) % 2 == 0, 0.0006, -0.0004)
    return pd.DataFrame(
        {sym: 100.0 * np.exp(np.cumsum(regime * (i % 3) + rng.normal(0, 0.01, days)))
         for i, sym in enumerate(US_ETF_UNIVERSE)},
        index=idx,
    )


def test_equity_crosscheck_matches_engines_and_leaves_real_books_alone(tmp_path, monkeypatch) -> None:
    pytest.importorskip("vectorbt")
    import src.quant.paper_book as paper_book

    # Any write to the default book folder would land here instead of data/strategy_paper.
    monkeypatch.setattr(paper_book, "DEFAULT_BOOK_DIR", tmp_path)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", FutureWarning)
        result = xc.run_equity_crosscheck("paa", _synthetic_etf_prices(), start="2020-06-01")
    assert result["engines"]["paper_book_engine"]["trades"] > 10
    assert result["checks"]["tournament_match"]["pass"], result["checks"]
    assert result["checks"]["book_match"]["pass"], result["checks"]
    assert list(tmp_path.iterdir()) == []
    markdown = xc.format_equity_crosscheck_markdown([result])
    assert "paa" in markdown and "KALDI" not in markdown
