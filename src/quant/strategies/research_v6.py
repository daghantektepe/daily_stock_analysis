# -*- coding: utf-8 -*-
"""Strategy Research v6: Tri-Region (US + Europe + USD-Gated Minimal BIST) Safe Core (pre-registered).

Tests whether adding a liquid European equity core (``VGK``, ``EZU``) and an
ultra-minimal, USD-regime-gated Borsa Istanbul fortress sleeve (``THYAO.IS``,
``FROTO.IS``, ``ASELS.IS``, ``BIMAS.IS`` converted to real USD via ``TRY=X`` and
enabled ONLY when ``XU100.IS`` in USD is above ``SMA200`` and beating ``BIL``)
to a defensive US Safe Core (``SPY``, ``USMV``, ``IEF``, ``SHY``, ``GLD``, ``UUP``
+ ``BIL`` cash shield) passes all 5 anti-overfitting gates and improves or
preserves risk-adjusted performance relative to a single-variable US-only
Safe Core control (``include_europe_and_bist=False``).

Pre-registered textbook parameters (fixed before running any v6 backtest):
- Trend filter: ``close > SMA(200)`` AND ``252-day return > BIL`` (in USD).
- BIST macro gate: ``XU100_USD > SMA(200)`` AND ``XU100_USD 252-day return > BIL``;
  otherwise total BIST weight is strictly ``0.0 %``.
- Sizing: diagonal inverse-volatility (``1 / vol_63d``) scaled by breadth, with:
  - single core ETF cap: ``30 %``
  - Europe total cap (``VGK + EZU``): ``25 %``
  - BIST total cap: ``15 %`` (single BIST stock cap: ``5 %``)
  - portfolio covariance volatility target: ``8 %`` annualized (unlevered; excess in ``BIL``)
  - monthly rebalance L1 turnover hysteresis: ``8 %``

Strict isolation invariant:
- MUST NOT import ``src/quant/strategies/library.py`` or mutate ``research_v3.py``
  so frozen PAA / Meta-A / v3_trp SHA-256 fingerprints remain untouched.
"""

from __future__ import annotations

from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

from src.quant.bist_usd import BIST_FX_SYMBOL, BIST_INDEX_SYMBOL, clean_usdtry
from src.quant.strategies.engine import StrategySpec
from src.quant.strategies.research_v3 import ResearchV3Candidate, _v3_month_start_positions

V6_US_CORE_ASSETS: Tuple[str, ...] = ("SPY", "USMV", "IEF", "SHY", "GLD", "UUP")
V6_EUROPE_ASSETS: Tuple[str, ...] = ("VGK", "EZU")
V6_BIST_RAW_TICKERS: Tuple[str, ...] = ("THYAO.IS", "FROTO.IS", "ASELS.IS", "BIMAS.IS")
V6_BIST_USD_MAP: Dict[str, str] = {
    "THYAO.IS": "THYAO_USD",
    "FROTO.IS": "FROTO_USD",
    "ASELS.IS": "ASELS_USD",
    "BIMAS.IS": "BIMAS_USD",
}
V6_BIST_USD_ASSETS: Tuple[str, ...] = tuple(V6_BIST_USD_MAP.values())
V6_BIST_INDEX_USD_COL: str = "XU100_USD"
V6_SAFE_ASSET: str = "BIL"

# Raw Yahoo symbols required to construct the USD-normalized v6 frame
TRI_REGION_V6_RAW_UNIVERSE: Tuple[str, ...] = tuple(
    dict.fromkeys(
        [
            *V6_US_CORE_ASSETS,
            *V6_EUROPE_ASSETS,
            V6_SAFE_ASSET,
            BIST_FX_SYMBOL,
            BIST_INDEX_SYMBOL,
            *V6_BIST_RAW_TICKERS,
        ]
    )
)

# Broker & regional execution equivalence map (Midas / IBKR UCITS / TEFAS)
V6_EXECUTION_EQUIVALENTS: Tuple[Dict[str, str], ...] = (
    {
        "role": "Nakit Kalkanı (ABD Hazine Bonosu)",
        "midas_symbol": "BIL",
        "ibkr_ucits": "XEON.DE / CSH2.PA",
        "tefas_category": "Para Piyasası Fonu (PPF)",
    },
    {
        "role": "Kısa / Orta Vadeli Güvenli Tahvil",
        "midas_symbol": "SHY · IEF",
        "ibkr_ucits": "IBTS.L · IBGM.L",
        "tefas_category": "Kısa Vadeli Borçlanma / Eurobond Fonu",
    },
    {
        "role": "Enflasyon & Kriz Kalkanı (Altın + Dolar)",
        "midas_symbol": "GLD · UUP",
        "ibkr_ucits": "4GLD.DE / SGLD.L",
        "tefas_category": "Altın Fonu",
    },
    {
        "role": "ABD Güvenli Hisse Çekirdeği",
        "midas_symbol": "SPY · USMV",
        "ibkr_ucits": "SXR8.DE / CSPX.L · MVOL.L",
        "tefas_category": "Yabancı / Amerika Hisse Senedi Fonu",
    },
    {
        "role": "Avrupa Güvenli Hisse Çekirdeği",
        "midas_symbol": "VGK · EZU",
        "ibkr_ucits": "EXSA.DE / MEUD.PA · CS51.DE",
        "tefas_category": "Avrupa Yabancı Hisse Fonu (AFA/AFV vb.)",
    },
    {
        "role": "BIST Minimal USD-Kapılı Kale Sepet (≤%15)",
        "midas_symbol": "THYAO.IS · FROTO.IS · ASELS.IS · BIMAS.IS",
        "ibkr_ucits": "TUR (veya yerel BIST hesabı)",
        "tefas_category": "BIST 30 Endeks Fonu (yalnızca XU100/USD pozitifken)",
    },
)


def prepare_tri_region_usd_prices(raw_prices: pd.DataFrame) -> pd.DataFrame:
    """Convert raw multi-currency closes into a strictly causal USD price matrix.

    US and US-listed European ETFs (``SPY``, ``USMV``, ``VGK``, ``EZU``, ``GLD``,
    ``IEF``, ``SHY``, ``UUP``, ``BIL``) are already USD-denominated. TRY-denominated
    Borsa Istanbul closes (``XU100.IS`` and the 4 minimal fortress tickers) are
    divided by causally forward-filled ``clean_usdtry(TRY=X)`` so every daily
    return in ``backtest_weight_matrix`` reflects true hard-currency USD return.
    """
    if raw_prices is None or raw_prices.empty:
        return pd.DataFrame()
    src = raw_prices.sort_index().copy()
    src.columns = [str(c).upper() for c in src.columns]

    # Align onto the US trading calendar (where SPY & BIL trade) so non-US holidays
    # never create artificial zero/missing bars on core ETF columns.
    anchor_cols = [c for c in ("SPY", V6_SAFE_ASSET) if c in src.columns]
    if anchor_cols:
        valid_idx = src[anchor_cols].dropna(how="all").index
        aligned = src.reindex(valid_idx)
    else:
        aligned = src

    out = pd.DataFrame(index=aligned.index)
    usd_direct = [*V6_US_CORE_ASSETS, *V6_EUROPE_ASSETS, V6_SAFE_ASSET]
    for col in usd_direct:
        if col in aligned.columns:
            out[col] = pd.to_numeric(aligned[col], errors="coerce").ffill()

    # If already pre-converted (e.g. synthetic offline unit tests), keep *_USD columns
    for usd_col in (V6_BIST_INDEX_USD_COL, *V6_BIST_USD_ASSETS):
        if usd_col in aligned.columns:
            out[usd_col] = pd.to_numeric(aligned[usd_col], errors="coerce").ffill()

    if BIST_FX_SYMBOL in src.columns:
        fx_clean = clean_usdtry(src[BIST_FX_SYMBOL])
        if not fx_clean.empty:
            fx_ffill = fx_clean.reindex(src.index.union(aligned.index)).sort_index().ffill().reindex(aligned.index)
            if BIST_INDEX_SYMBOL in src.columns and V6_BIST_INDEX_USD_COL not in out.columns:
                xu_try = pd.to_numeric(src[BIST_INDEX_SYMBOL], errors="coerce").reindex(src.index.union(aligned.index)).sort_index().ffill().reindex(aligned.index)
                out[V6_BIST_INDEX_USD_COL] = (xu_try / fx_ffill).replace([np.inf, -np.inf], np.nan)
            for raw_sym, usd_sym in V6_BIST_USD_MAP.items():
                if raw_sym in src.columns and usd_sym not in out.columns:
                    px_try = pd.to_numeric(src[raw_sym], errors="coerce").reindex(src.index.union(aligned.index)).sort_index().ffill().reindex(aligned.index)
                    out[usd_sym] = (px_try / fx_ffill).replace([np.inf, -np.inf], np.nan)

    return out.dropna(how="all")


def compute_v6_tri_region_safe_weights(
    prices: pd.DataFrame,
    *,
    include_europe_and_bist: bool = True,
    sma_window: int = 200,
    lookback: int = 252,
    vol_window: int = 63,
    target_vol: float = 0.08,
    max_single_weight: float = 0.30,
    max_europe_total_weight: float = 0.25,
    max_bist_total_weight: float = 0.15,
    max_bist_single_weight: float = 0.05,
    hysteresis_l1: float = 0.08,
) -> pd.DataFrame:
    """Monthly trend-filtered, volatility-targeted Tri-Region Safe Core weights.

    Strictly causal (uses closes ``<= t`` at each month-start rebalance). Unused
    risk budget sits in ``BIL``. Never uses leverage or short positions.
    """
    usd_prices = prepare_tri_region_usd_prices(prices)
    us_assets = [a for a in V6_US_CORE_ASSETS if a in usd_prices.columns]
    eu_assets = [a for a in V6_EUROPE_ASSETS if a in usd_prices.columns] if include_europe_and_bist else []
    bist_assets = [a for a in V6_BIST_USD_ASSETS if a in usd_prices.columns] if include_europe_and_bist else []

    risk_assets = list(dict.fromkeys([*us_assets, *eu_assets, *bist_assets]))
    has_safe = V6_SAFE_ASSET in usd_prices.columns
    cols = list(dict.fromkeys([*risk_assets, *([V6_SAFE_ASSET] if has_safe else [])]))
    if not risk_assets or usd_prices.empty:
        return pd.DataFrame(0.0, index=prices.index, columns=cols)

    px = usd_prices[risk_assets]
    sma = px.rolling(int(sma_window), min_periods=int(sma_window)).mean()
    mom = px.pct_change(int(lookback))
    rf_mom = (
        usd_prices[V6_SAFE_ASSET].pct_change(int(lookback))
        if has_safe
        else pd.Series(0.0, index=usd_prices.index)
    )

    has_bist_index = V6_BIST_INDEX_USD_COL in usd_prices.columns
    if has_bist_index:
        bist_idx_px = usd_prices[V6_BIST_INDEX_USD_COL]
        bist_idx_sma = bist_idx_px.rolling(int(sma_window), min_periods=int(sma_window)).mean()
        bist_idx_mom = bist_idx_px.pct_change(int(lookback))
    else:
        bist_idx_px = bist_idx_sma = bist_idx_mom = None

    daily = usd_prices[cols].pct_change()
    ann_vol = (
        daily[risk_assets]
        .rolling(int(vol_window), min_periods=max(20, int(vol_window) // 2))
        .std(ddof=1)
        * np.sqrt(252.0)
    )

    col_idx = {c: i for i, c in enumerate(cols)}
    w_arr = np.full((len(usd_prices), len(cols)), np.nan, dtype=float)
    warmup = max(int(sma_window), int(lookback), int(vol_window))
    prev_w: Optional[np.ndarray] = None
    eu_set = set(eu_assets)
    bist_set = set(bist_assets)

    for pos in _v3_month_start_positions(usd_prices.index):
        row = np.zeros(len(cols), dtype=float)
        if pos < warmup:
            w_arr[pos, :] = row
            continue

        rf_val = float(rf_mom.iloc[pos]) if pd.notna(rf_mom.iloc[pos]) else 0.0

        # Macro USD regime gate for BIST: XU100 in USD must beat SMA200 and 12M BIL
        bist_gate_open = True
        if bist_assets and has_bist_index and bist_idx_px is not None and bist_idx_sma is not None and bist_idx_mom is not None:
            if (
                pd.isna(bist_idx_sma.iloc[pos])
                or pd.isna(bist_idx_mom.iloc[pos])
                or float(bist_idx_px.iloc[pos]) <= float(bist_idx_sma.iloc[pos])
                or float(bist_idx_mom.iloc[pos]) <= rf_val
            ):
                bist_gate_open = False

        eligible = [
            a
            for a in risk_assets
            if pd.notna(sma[a].iloc[pos])
            and pd.notna(mom[a].iloc[pos])
            and pd.notna(ann_vol[a].iloc[pos])
            and (a not in bist_set or bist_gate_open)
        ]
        active = [
            a
            for a in eligible
            if float(px[a].iloc[pos]) > float(sma[a].iloc[pos]) and float(mom[a].iloc[pos]) > rf_val
        ]
        if not active:
            if has_safe:
                row[col_idx[V6_SAFE_ASSET]] = 1.0
            w_arr[pos, :] = row
            prev_w = row
            continue

        raw_scores = {a: 1.0 / max(float(ann_vol[a].iloc[pos]), 0.04) for a in active}
        score_sum = sum(raw_scores.values())
        breadth_scale = len(active) / max(len(eligible), 1)

        sleeves: Dict[str, float] = {}
        for a in active:
            if score_sum <= 0.0:
                continue
            cap = float(max_bist_single_weight) if a in bist_set else float(max_single_weight)
            sleeves[a] = min(cap, (raw_scores[a] / score_sum) * breadth_scale)

        # Enforce regional sleeve caps (Europe <= 25%, BIST <= 15%) before covariance scaling
        eu_total = sum(v for k, v in sleeves.items() if k in eu_set)
        if eu_total > float(max_europe_total_weight) and eu_total > 0.0:
            scale_eu = float(max_europe_total_weight) / eu_total
            for k in list(sleeves):
                if k in eu_set:
                    sleeves[k] *= scale_eu

        bist_total = sum(v for k, v in sleeves.items() if k in bist_set)
        if bist_total > float(max_bist_total_weight) and bist_total > 0.0:
            scale_tr = float(max_bist_total_weight) / bist_total
            for k in list(sleeves):
                if k in bist_set:
                    sleeves[k] *= scale_tr

        if sleeves:
            names = list(sleeves)
            window = daily[names].iloc[max(0, pos - int(vol_window) + 1) : pos + 1].dropna(how="any")
            if len(window) >= max(10, int(vol_window) // 2):
                wv = np.array([sleeves[n] for n in names], dtype=float)
                port_vol = float(np.std(window.values @ wv, ddof=1)) * np.sqrt(252.0)
                if np.isfinite(port_vol) and port_vol > float(target_vol):
                    scale = float(target_vol) / port_vol
                    sleeves = {n: v * scale for n, v in sleeves.items()}
            gross = sum(sleeves.values())
            if gross > 1.0:
                sleeves = {n: v / gross for n, v in sleeves.items()}
                gross = 1.0
            for n, v in sleeves.items():
                row[col_idx[n]] = v
            if has_safe:
                row[col_idx[V6_SAFE_ASSET]] = max(0.0, 1.0 - gross)
        elif has_safe:
            row[col_idx[V6_SAFE_ASSET]] = 1.0

        if (
            prev_w is not None
            and pos != len(usd_prices) - 1
            and float(np.abs(row - prev_w).sum()) < float(hysteresis_l1)
        ):
            row = prev_w.copy()
        w_arr[pos, :] = row
        prev_w = row

    out = pd.DataFrame(w_arr, index=usd_prices.index, columns=cols).ffill().fillna(0.0)
    return out


def compute_v6_us_only_safe_control_weights(prices: pd.DataFrame, **kwargs) -> pd.DataFrame:
    """Single-variable control: identical trend/vol/cap rules with Europe & BIST sleeves switched off."""
    kwargs["include_europe_and_bist"] = False
    return compute_v6_tri_region_safe_weights(prices, **kwargs)


_PLATEAU: Tuple[Dict[str, object], ...] = tuple(
    {"sma_window": sma, "target_vol": vol}
    for sma in (160, 200, 240)
    for vol in (0.065, 0.08, 0.095)
)


def build_v6_research_candidates() -> List[ResearchV3Candidate]:
    """The two pre-registered v6 candidates (Tri-Region Safe Core vs US-Only Safe Control)."""
    return [
        ResearchV3Candidate(
            spec=StrategySpec(
                strategy_id="V6_TRI_REGION_SAFE_CORE",
                name="v6 3-Bölgeli Güvenli Çekirdek (ABD + Avrupa + Minimal USD-Kapılı BIST)",
                universe="tri_region_v6",
                category="Research v6 — Tri-Region Safe Core",
                description=(
                    "ABD Güvenli Çekirdek (SPY, USMV, IEF, SHY, GLD, UUP) + Avrupa (VGK, EZU ≤%25) + "
                    "USD-rejim kapılı Minimal BIST (THYAO, FROTO, ASELS, BIMAS ≤%15, tek hisse ≤%5) + BIL kalkanı (%8 hedef vol)."
                ),
                cost_bps=5.0,
                builder=compute_v6_tri_region_safe_weights,
            ),
            universe_key="tri_region_v6",
            builder=compute_v6_tri_region_safe_weights,
            plateau_grid=_PLATEAU,
        ),
        ResearchV3Candidate(
            spec=StrategySpec(
                strategy_id="V6_US_ONLY_SAFE_CONTROL",
                name="v6 Yalnızca-ABD Güvenli Çekirdek Kontrol (Avrupa ve BIST kapalı)",
                universe="tri_region_v6",
                category="Research v6 — Control",
                description=(
                    "Aynı ABD çekirdeği (SPY, USMV, IEF, SHY, GLD, UUP + BIL), aynı SMA200 + 12A>BIL kuralı "
                    "ve aynı %8 hedef volatilite; yalnızca Avrupa ve BIST dilimleri kapalı kontrol grubu."
                ),
                cost_bps=5.0,
                builder=compute_v6_us_only_safe_control_weights,
            ),
            universe_key="tri_region_v6",
            builder=compute_v6_us_only_safe_control_weights,
            plateau_grid=_PLATEAU,
        ),
    ]
