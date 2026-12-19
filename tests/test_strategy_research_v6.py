# -*- coding: utf-8 -*-
"""Offline unit tests for Strategy Research v6: Tri-Region Safe Core vs US-Only Safe Control."""

from __future__ import annotations

import ast
from pathlib import Path

import numpy as np
import pandas as pd

from src.quant.research_v6_lab import (
    _compare_tri_region_vs_control,
    regional_sleeve_diagnostics,
    run_strategy_research_v6,
)
from src.quant.strategies.research_v6 import (
    V6_BIST_RAW_TICKERS,
    V6_BIST_USD_ASSETS,
    V6_EUROPE_ASSETS,
    V6_US_CORE_ASSETS,
    compute_v6_tri_region_safe_weights,
    compute_v6_us_only_safe_control_weights,
    prepare_tri_region_usd_prices,
)


def _synthetic_raw_prices(
    periods: int = 1500,
    seed: int = 7,
    bist_usd_bear_from: int | None = None,
) -> pd.DataFrame:
    """Synthetic multi-currency universe with USDTRY depreciation so TRY -> USD conversion is tested."""
    dates = pd.bdate_range("2007-01-02", periods=periods)
    rng = np.random.default_rng(seed)
    data: dict[str, np.ndarray] = {
        "BIL": 100.0 * np.cumprod(np.full(periods, 1.0 + 0.02 / 252.0)),
    }
    for idx, sym in enumerate((*V6_US_CORE_ASSETS, *V6_EUROPE_ASSETS)):
        drift = 0.00045 + 0.0003 * np.sin(np.linspace(0.0, 8.0, periods) + idx)
        rets = drift + rng.normal(0.0, 0.009, periods)
        data[sym] = 100.0 * np.cumprod(1.0 + rets)

    # Simulate TRY=X depreciating ~18% annualized; BIST nominal TRY prices include FX + real USD drift
    fx_rets = (0.18 / 252.0) + rng.normal(0.0, 0.006, periods)
    usdtry = 1.4 * np.cumprod(1.0 + fx_rets)
    data["TRY=X"] = usdtry

    xu_usd_rets = 0.0005 + rng.normal(0.0, 0.014, periods)
    if bist_usd_bear_from is not None:
        xu_usd_rets[bist_usd_bear_from:] = -0.0025 + rng.normal(
            0.0, 0.014, periods - bist_usd_bear_from
        )
    xu_usd = 100.0 * np.cumprod(1.0 + xu_usd_rets)
    data["XU100.IS"] = xu_usd * usdtry

    for idx, raw_sym in enumerate(V6_BIST_RAW_TICKERS):
        stock_usd_rets = 0.0006 + rng.normal(0.0, 0.015, periods)
        if bist_usd_bear_from is not None:
            stock_usd_rets[bist_usd_bear_from:] = 0.001 + rng.normal(
                0.0, 0.015, periods - bist_usd_bear_from
            )
        stock_usd = (50.0 + idx * 10.0) * np.cumprod(1.0 + stock_usd_rets)
        data[raw_sym] = stock_usd * usdtry

    return pd.DataFrame(data, index=dates)


def test_v6_module_is_isolated_from_frozen_library() -> None:
    src = Path(__file__).resolve().parents[1] / "src" / "quant" / "strategies" / "research_v6.py"
    for node in ast.walk(ast.parse(src.read_text(encoding="utf-8"))):
        if isinstance(node, ast.ImportFrom) and node.module:
            assert "library" not in node.module


def test_frozen_fingerprints_unchanged_after_v6() -> None:
    from src.quant.forward_validation import _book_settings, strategy_fingerprint
    from src.quant.paper_book import build_quant_paper_book

    expected = {"paa": "87e22a6b3559", "meta_a": "37a7ab36a0d9", "v3_trp": "ae4754108564"}
    for key, sha in expected.items():
        book, fn = build_quant_paper_book(
            key,
            book_dir=None,
            initial_capital=10000.0,
            cost_bps=5.0,
            rebalance_mode="monthly",
        )
        assert strategy_fingerprint(fn, _book_settings(book))["sha256"][:12] == sha


def test_prepare_tri_region_usd_prices_strips_lira_depreciation() -> None:
    raw = _synthetic_raw_prices(periods=400)
    usd = prepare_tri_region_usd_prices(raw)
    assert "XU100_USD" in usd.columns
    for col in V6_BIST_USD_ASSETS:
        assert col in usd.columns
    expected_thyao_usd = raw["THYAO.IS"] / raw["TRY=X"]
    assert np.allclose(usd["THYAO_USD"].values, expected_thyao_usd.values, rtol=1e-6)


def test_weights_are_unlevered_fully_allocated_and_respect_regional_caps() -> None:
    raw = _synthetic_raw_prices(periods=1500)
    w = compute_v6_tri_region_safe_weights(raw)
    assert float(w.min().min()) >= 0.0
    active = w.iloc[260:]
    assert np.allclose(active.sum(axis=1), 1.0, atol=1e-6)

    eu_cols = [c for c in V6_EUROPE_ASSETS if c in w.columns]
    tr_cols = [c for c in V6_BIST_USD_ASSETS if c in w.columns]
    assert float(w[eu_cols].sum(axis=1).max()) <= 0.25 + 1e-6
    assert float(w[tr_cols].sum(axis=1).max()) <= 0.15 + 1e-6
    assert float(w[tr_cols].max().max()) <= 0.05 + 1e-6

    ctrl = compute_v6_us_only_safe_control_weights(raw)
    assert not any(c in ctrl.columns for c in (*V6_EUROPE_ASSETS, *V6_BIST_USD_ASSETS))


def test_bist_usd_regime_gate_shuts_off_bist_when_xu100_usd_falls() -> None:
    # Individual BIST stocks drift up in USD, but XU100_USD enters a bear market at bar 700
    raw = _synthetic_raw_prices(periods=1400, bist_usd_bear_from=700)
    w = compute_v6_tri_region_safe_weights(raw)
    tr_cols = [c for c in V6_BIST_USD_ASSETS if c in w.columns]
    late_bist_weight = float(w.iloc[1050:][tr_cols].sum(axis=1).max())
    assert late_bist_weight == 0.0


def test_zero_lookahead() -> None:
    raw = _synthetic_raw_prices(periods=1200)
    cut = 900
    shocked = raw.copy()
    shocked.iloc[cut + 1 :] *= 2.5
    base = compute_v6_tri_region_safe_weights(raw.iloc[: cut + 1])
    alt = compute_v6_tri_region_safe_weights(shocked.iloc[: cut + 1])
    pd.testing.assert_frame_equal(base, alt)


def test_lab_runs_offline_and_writes_report(tmp_path: Path) -> None:
    raw = _synthetic_raw_prices(periods=4900, seed=19)
    meta_ref = raw["SPY"].pct_change().fillna(0.0) * 0.35
    payload = run_strategy_research_v6(
        prices=raw,
        meta_a_returns=meta_ref,
        run_plateau=False,
        json_path=tmp_path / "v6.json",
        report_path=tmp_path / "v6.md",
    )
    ids = [c["strategy_id"] for c in payload["candidates"]]
    assert ids == ["V6_TRI_REGION_SAFE_CORE", "V6_US_ONLY_SAFE_CONTROL"]
    assert payload["cumulative_trials_n"] == 34
    assert (tmp_path / "v6.json").is_file()
    md_text = (tmp_path / "v6.md").read_text(encoding="utf-8")
    assert "3-Bölgeli Güvenli Çekirdek" in md_text
    assert "Midas" in md_text and "IBKR" in md_text and "TEFAS" in md_text

    diag = regional_sleeve_diagnostics(compute_v6_tri_region_safe_weights(raw))
    assert diag["available"] is True

    cmp_ = _compare_tri_region_vs_control(
        {
            "verdict": "PROMOTE_TO_FORWARD_PAPER",
            "failed_gates": [],
            "full_2008_plus": {"cagr_pct": 5.2, "max_drawdown_pct": -6.5},
            "cost_stress": {"5bps": {"excess_sharpe": 0.66}, "25bps": {"excess_sharpe": 0.54}},
            "calendar_years": {"yearly": {"2008": {"return_pct": 4.0}, "2022": {"return_pct": 0.5}}},
        },
        {
            "verdict": "PROMOTE_TO_FORWARD_PAPER",
            "failed_gates": [],
            "full_2008_plus": {"cagr_pct": 4.9, "max_drawdown_pct": -6.8},
            "cost_stress": {"5bps": {"excess_sharpe": 0.65}, "25bps": {"excess_sharpe": 0.53}},
            "calendar_years": {"yearly": {"2008": {"return_pct": 3.5}, "2022": {"return_pct": 0.2}}},
        },
    )
    assert cmp_["passes_all_5_gates"] is True
    assert cmp_["tri_region_safe_diversifier"] is True
    assert cmp_["tri_region_strict_sharpe_win"] is False


def test_v6_tri_enrolls_as_4th_paper_book_and_freezes_independently(tmp_path: Path) -> None:
    from datetime import date
    from src.quant.forward_validation import ForwardRegistry, run_forward_validation
    from src.quant.paper_book import resolve_active_quant_paper_strategies, step_quant_paper_books
    from src.quant.strategies.research_v6 import prepare_tri_region_usd_prices

    raw = _synthetic_raw_prices(periods=450)
    usd = prepare_tri_region_usd_prices(raw)
    res = step_quant_paper_books(
        strategies=["v6_tri"],
        prices=usd,
        book_dir=tmp_path,
        today=date(2008, 10, 1),
    )
    assert res["ok"] is True
    assert "v6_tri" in res["strategies"]
    assert (tmp_path / "quant_v6_tri.json").is_file()

    reg = ForwardRegistry(tmp_path / "forward_validation.json")
    assert reg.get("v6_tri") is not None
    assert resolve_active_quant_paper_strategies(["paa", "meta_a"], book_dir=tmp_path) == [
        "paa",
        "meta_a",
        "v6_tri",
    ]
    fwd = run_forward_validation(strategies=["v6_tri"], prices=usd, book_dir=tmp_path, auto_freeze=False)
    assert fwd[0]["status"] != "INVALIDATED"
