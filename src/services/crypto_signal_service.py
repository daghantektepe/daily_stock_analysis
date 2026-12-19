# -*- coding: utf-8 -*-
"""5-pillar quantitative crypto analysis & position-aware AL/SAT/İZLE/TUT engine.

Monitors 100+ top liquid USDT crypto assets with zero paid APIs:
1. Trend & 5-SMA Ensemble (50/100/150/200/250) + EMA20/SMA50/SMA200 + ADX + Squeeze (30 pts)
2. Momentum (7d/30d/90d) + 30d Coin/BTC Relative Strength + RSI guard (20 pts)
3. Derivatives, Whale vs Retail L/S, 4-Quadrant Price×OI Regime, Taker & Spot CMF/MFI (25 pts)
4. On-Chain & Macro Liquidity: DeFiLlama Stablecoin 7d/30d net flow + Chain TVL + BTC.D (15 pts)
5. Sentiment & Volatility Risk: Fear & Greed + ATR(14)% + 3.0×ATR Chandelier Stop (10 pts)

Hard veto gates prevent FOMO top-buying (extreme funding + overbought RSI) and
bear-market altcoin traps (BTC below SMA200 & 5-SMA <= 20%), while held positions
receive position-aware decisions (🟢 EKLE / 🔵 TUT / 🟠 AZALT / 🔴 SAT).
"""

from __future__ import annotations

import json
import logging
import math
import sqlite3
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

from data_provider.crypto_intelligence_fetcher import (
    COIN_TO_DEFILLAMA_CHAIN,
    CORE_CRYPTO_MAJORS,
    CryptoDerivativesSnapshot,
    CryptoIntelligenceFetcher,
    CryptoMacroSnapshot,
    CryptoTickerSnapshot,
    normalize_crypto_base,
)
from src.services.crypto_trend_strategy import TrendConfig, action_code, current_targets

logger = logging.getLogger(__name__)

# Only BTC and ETH have a validated decision rule (5-SMA trend; docs/STRATEGY_RESEARCH_V7_REPORT.md).
# Every other coin is radar: its 5-pillar score ranks it but never becomes AL/SAT.
TREND_RULE_ASSETS = ("BTC", "ETH")
DECISION_NOTE = (
    "ℹ️ Kararlar yalnız BTC ve ETH için 5-SMA trend kuralından gelir: geçmiş testte doğrulandı, "
    "sanal defterde izleniyor. Diğer coin'ler radardır; puanları karar değildir ve isabeti kanıtlanmadı. "
    "Yatırım tavsiyesi değildir."
)
# Midas reports: stock decisions come from hand-weighted scores that never passed the backtest gates.
UNPROVEN_SIGNAL_NOTE = (
    "⚠️ Hisse AL/SAT/TUT kararlarının isabeti geçmiş testle kanıtlanmadı. Kripto kararları yalnız BTC ve ETH "
    "için 5-SMA kuralından gelir; diğer coin'ler radardır. Yatırım tavsiyesi değildir."
)

DEFAULT_CRYPTO_UNIVERSE_SIZE = 100
DEFAULT_DEEP_ENRICH_COUNT = 25
SMA5_WINDOWS = (50, 100, 150, 200, 250)


def _clamp(val: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, val))


def _fmt_price(px: Optional[float]) -> str:
    if px is None or px <= 0:
        return "-"
    if px >= 1000:
        return f"${px:,.0f}"
    if px >= 10:
        return f"${px:,.2f}"
    if px >= 0.1:
        return f"${px:.4f}"
    return f"${px:.6f}"


def _fmt_usd_compact(val: Optional[float]) -> str:
    if val is None or val <= 0:
        return "-"
    if val >= 1e12:
        return f"${val / 1e12:.2f}T"
    if val >= 1e9:
        return f"${val / 1e9:.2f}B"
    if val >= 1e6:
        return f"${val / 1e6:.1f}M"
    return f"${val:,.0f}"


def _fmt_pct(val: Optional[float], *, signed: bool = True) -> str:
    if val is None:
        return "-"
    return f"{val:+.1f}%" if signed else f"{val:.1f}%"


def _signal_emoji(code: str) -> str:
    c = (code or "").upper()
    if c == "AL":
        return "🟢 AL"
    if c == "EKLE":
        return "🟢 EKLE"
    if c == "TUT":
        return "🔵 TUT"
    if c == "AZALT":
        return "🟠 AZALT"
    if c == "SAT":
        return "🔴 SAT"
    if c == "UZAK_DUR":
        return "⚪ UZAK DUR"
    if c == "RADAR":
        return "📡 RADAR"
    return "🟡 İZLE"


@dataclass
class CryptoAssetAnalysis:
    symbol: str  # e.g. BTC
    pair: str  # e.g. BTCUSDT
    price: float
    change_24h_pct: float = 0.0
    quote_volume_24h_usd: float = 0.0
    change_7d_pct: Optional[float] = None
    change_30d_pct: Optional[float] = None
    change_90d_pct: Optional[float] = None
    rs_vs_btc_30d: Optional[float] = None
    # Technical / Trend
    bars_count: int = 0
    sma5_exposure_pct: float = 0.0  # 0..100% across 50/100/150/200/250
    ema20: Optional[float] = None
    sma50: Optional[float] = None
    sma200: Optional[float] = None
    above_sma200: Optional[bool] = None
    rsi_14: Optional[float] = None
    adx_14: Optional[float] = None
    atr_14: Optional[float] = None
    atr_pct: Optional[float] = None
    volume_ratio_20d: Optional[float] = None
    bollinger_squeeze: bool = False
    cmf_20: Optional[float] = None
    mfi_14: Optional[float] = None
    chandelier_stop: Optional[float] = None
    # Derivatives / Whale
    funding_pct: Optional[float] = None  # per 8h in %
    funding_sources: int = 0
    perp_basis_pct: Optional[float] = None
    oi_usd: Optional[float] = None
    oi_change_7d_pct: Optional[float] = None
    oi_regime: str = "Bilinmiyor"
    top_trader_ls_ratio: Optional[float] = None
    retail_ls_ratio: Optional[float] = None
    whale_vs_retail_ratio: Optional[float] = None
    taker_buy_sell_ratio: Optional[float] = None
    # On-chain
    chain_name: Optional[str] = None
    chain_tvl_usd: Optional[float] = None
    # Scoring & Decision
    score_trend: float = 0.0
    score_momentum: float = 0.0
    score_derivatives: float = 0.0
    score_onchain: float = 0.0
    score_sentiment: float = 0.0
    total_score: int = 50
    raw_signal: str = "IZLE"  # AL / IZLE / SAT / UZAK_DUR (position-agnostic)
    decision_code: str = "IZLE"  # AL / EKLE / TUT / AZALT / SAT / IZLE / UZAK_DUR
    decision_label: str = "🟡 İZLE"
    veto_reasons: List[str] = field(default_factory=list)
    anomaly_tags: List[str] = field(default_factory=list)
    rationale: str = ""
    # Held portfolio metadata (optional)
    held_quantity: float = 0.0
    held_avg_cost: Optional[float] = None
    held_pnl_pct: Optional[float] = None
    held_weight_pct: float = 0.0
    deep_derivatives: bool = False
    tier: str = ""  # T1 (Top-15) | T2 (16-50, >=$25M) | T3 (51+, >=$10M)
    mcap_rank: Optional[int] = None
    median_vol_30d_usd: Optional[float] = None
    # 5-SMA rule (BTC/ETH only): % of the coin's capital to keep in the coin (0/20/.../100)
    trend_target_pct: Optional[int] = None
    trend_prev_target_pct: Optional[int] = None
    trend_live_target_pct: Optional[int] = None  # if today's candle closed at the live price


@dataclass
class CryptoScanReport:
    scanned_at: str
    scan_date: str
    universe_count: int
    btc_regime: str  # BULL / NEUTRAL / BEAR
    btc_price: Optional[float]
    btc_sma5_exposure_pct: float
    macro: CryptoMacroSnapshot
    assets: List[CryptoAssetAnalysis] = field(default_factory=list)
    radar_movers: List[Dict[str, Any]] = field(default_factory=list)


def _compute_technical_metrics(df: pd.DataFrame) -> Dict[str, Any]:
    """Compute 5-SMA ensemble, EMA20/SMA50/SMA200, RSI(14), ADX(14), ATR(14), Squeeze, CMF(20), MFI(14), Chandelier."""
    if df is None or df.empty or len(df) < 15:
        return {}
    close = pd.to_numeric(df["close"], errors="coerce").dropna()
    high = pd.to_numeric(df["high"], errors="coerce").reindex(close.index)
    low = pd.to_numeric(df["low"], errors="coerce").reindex(close.index)
    vol = pd.to_numeric(df["volume"], errors="coerce").reindex(close.index).fillna(0.0)
    n = len(close)
    if n < 15:
        return {}

    curr = float(close.iloc[-1])
    out: Dict[str, Any] = {"bars_count": n, "close": curr}

    # Returns
    if n >= 8 and float(close.iloc[-8]) > 0:
        out["ret_7d"] = round((curr / float(close.iloc[-8]) - 1.0) * 100.0, 2)
    if n >= 31 and float(close.iloc[-31]) > 0:
        out["ret_30d"] = round((curr / float(close.iloc[-31]) - 1.0) * 100.0, 2)
    if n >= 91 and float(close.iloc[-91]) > 0:
        out["ret_90d"] = round((curr / float(close.iloc[-91]) - 1.0) * 100.0, 2)

    # 5-SMA ensemble (50/100/150/200/250); gracefully use available windows for newly listed coins
    avail_windows = [w for w in SMA5_WINDOWS if n >= w]
    if not avail_windows and n >= 20:
        avail_windows = [20]
    if avail_windows:
        above_cnt = sum(1 for w in avail_windows if curr > float(close.rolling(w).mean().iloc[-1]))
        out["sma5_exposure_pct"] = round(above_cnt / len(avail_windows) * 100.0, 1)
    else:
        out["sma5_exposure_pct"] = 0.0

    ema20 = float(close.ewm(span=20, adjust=False).mean().iloc[-1])
    out["ema20"] = round(ema20, 6)
    if n >= 50:
        out["sma50"] = round(float(close.rolling(50).mean().iloc[-1]), 6)
    if n >= 200:
        sma200 = float(close.rolling(200).mean().iloc[-1])
        out["sma200"] = round(sma200, 6)
        out["above_sma200"] = curr > sma200

    # RSI(14) Wilder smoothing
    delta = close.diff()
    gain = delta.clip(lower=0.0)
    loss = (-delta).clip(lower=0.0)
    avg_gain = gain.ewm(alpha=1 / 14.0, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1 / 14.0, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0.0, np.nan)
    rsi_series = 100.0 - (100.0 / (1.0 + rs))
    rsi_val = rsi_series.iloc[-1]
    if pd.notna(rsi_val):
        out["rsi_14"] = round(float(rsi_val), 1)

    # ATR(14) & ADX(14)
    prev_close = close.shift(1)
    tr = pd.concat(
        [
            (high - low).abs(),
            (high - prev_close).abs(),
            (low - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    atr14_series = tr.ewm(alpha=1 / 14.0, adjust=False).mean()
    atr14 = float(atr14_series.iloc[-1]) if pd.notna(atr14_series.iloc[-1]) else None
    if atr14 and atr14 > 0 and curr > 0:
        out["atr_14"] = round(atr14, 6)
        out["atr_pct"] = round(atr14 / curr * 100.0, 2)

    if n >= 28:
        up_move = high.diff()
        down_move = -low.diff()
        plus_dm = up_move.where((up_move > down_move) & (up_move > 0), 0.0)
        minus_dm = down_move.where((down_move > up_move) & (down_move > 0), 0.0)
        tr_smooth = tr.ewm(alpha=1 / 14.0, adjust=False).mean().replace(0.0, np.nan)
        plus_di = 100.0 * plus_dm.ewm(alpha=1 / 14.0, adjust=False).mean() / tr_smooth
        minus_di = 100.0 * minus_dm.ewm(alpha=1 / 14.0, adjust=False).mean() / tr_smooth
        dx = 100.0 * (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0.0, np.nan)
        adx = dx.ewm(alpha=1 / 14.0, adjust=False).mean().iloc[-1]
        if pd.notna(adx):
            out["adx_14"] = round(float(adx), 1)

    # Volume Ratio (today vs 20d avg) + 30d median USD volume
    if n >= 21:
        vol20 = float(vol.iloc[-21:-1].mean())
        if vol20 > 0:
            out["volume_ratio_20d"] = round(float(vol.iloc[-1]) / vol20, 2)
    if "quote_volume" in df.columns:
        qvol_s = pd.to_numeric(df["quote_volume"], errors="coerce").dropna()
        if len(qvol_s) >= 7:
            out["median_vol_30d_usd"] = round(float(qvol_s.tail(30).median()), 2)

    # Bollinger Squeeze (20d bandwidth in bottom 20% of 60d range)
    if n >= 40:
        sma20_s = close.rolling(20).mean()
        std20_s = close.rolling(20).std()
        bw = (4.0 * std20_s) / sma20_s.replace(0.0, np.nan)
        bw_win = bw.dropna().tail(60)
        if len(bw_win) >= 20:
            out["bollinger_squeeze"] = bool(bw_win.iloc[-1] <= bw_win.quantile(0.20))

    # CMF(20)
    if n >= 20:
        hl = (high - low).replace(0.0, np.nan)
        mfm = ((close - low) - (high - close)) / hl
        mfv = mfm.fillna(0.0) * vol
        vsum = float(vol.tail(20).sum())
        if vsum > 0:
            out["cmf_20"] = round(float(mfv.tail(20).sum()) / vsum, 3)

    # MFI(14)
    if n >= 16:
        tp = (high + low + close) / 3.0
        rmf = tp * vol
        tp_diff = tp.diff()
        pos_mf = rmf.where(tp_diff > 0, 0.0).tail(14).sum()
        neg_mf = rmf.where(tp_diff < 0, 0.0).tail(14).sum()
        if neg_mf > 0:
            mfr = pos_mf / neg_mf
            out["mfi_14"] = round(float(100.0 - 100.0 / (1.0 + mfr)), 1)
        elif pos_mf > 0:
            out["mfi_14"] = 100.0

    # Chandelier Trailing Stop (3.0 × ATR14 for crypto volatility)
    hi20 = float(high.tail(20).max())
    if atr14 and atr14 > 0 and hi20 > 0:
        ch = hi20 - 3.0 * atr14
        sma50 = out.get("sma50")
        if sma50 and curr > sma50:
            ch = max(ch, sma50 * 0.965)
        if ch > 0:
            out["chandelier_stop"] = round(ch, 6)

    return out


def _classify_oi_regime(ret_7d: Optional[float], oi_chg_7d: Optional[float]) -> Tuple[str, float]:
    """4-quadrant institutional Price × Open Interest matrix -> (label, delta_score)."""
    if ret_7d is None or oi_chg_7d is None:
        return "Veri Yok", 0.0
    if ret_7d > 1.0 and oi_chg_7d > 3.0:
        return "Yeni Long Girişi (Fiyat↑ OI↑)", 4.5
    if ret_7d > 1.0 and oi_chg_7d < -3.0:
        return "Short Kapama / Squeeze (Fiyat↑ OI↓)", 2.0
    if ret_7d < -1.0 and oi_chg_7d > 3.0:
        return "Agresif Short Baskısı (Fiyat↓ OI↑)", -4.5
    if ret_7d < -1.0 and oi_chg_7d < -3.0:
        return "Long Tasfiyesi / Kapitülasyon (Fiyat↓ OI↓)", -1.5
    return "Dengeli / Yatay OI", 0.5


def score_crypto_asset(
    *,
    ticker: CryptoTickerSnapshot,
    ohlcv_df: Optional[pd.DataFrame],
    btc_ret_30d: Optional[float],
    btc_regime: str,
    derivatives: Optional[CryptoDerivativesSnapshot],
    macro: CryptoMacroSnapshot,
    held_quantity: float = 0.0,
    held_avg_cost: Optional[float] = None,
    held_weight_pct: float = 0.0,
    account_position_count: int = 3,
) -> CryptoAssetAnalysis:
    """Pure deterministic 5-pillar scoring + veto + position-aware decision function."""
    base = normalize_crypto_base(ticker.base)
    tech = _compute_technical_metrics(ohlcv_df) if ohlcv_df is not None else {}

    res = CryptoAssetAnalysis(
        symbol=base,
        pair=ticker.pair,
        price=ticker.price,
        change_24h_pct=ticker.change_24h_pct,
        quote_volume_24h_usd=ticker.quote_volume_24h_usd,
        change_7d_pct=tech.get("ret_7d"),
        change_30d_pct=tech.get("ret_30d"),
        change_90d_pct=tech.get("ret_90d"),
        bars_count=int(tech.get("bars_count") or 0),
        sma5_exposure_pct=float(tech.get("sma5_exposure_pct") or 0.0),
        ema20=tech.get("ema20"),
        sma50=tech.get("sma50"),
        sma200=tech.get("sma200"),
        above_sma200=tech.get("above_sma200"),
        rsi_14=tech.get("rsi_14"),
        adx_14=tech.get("adx_14"),
        atr_14=tech.get("atr_14"),
        atr_pct=tech.get("atr_pct"),
        volume_ratio_20d=tech.get("volume_ratio_20d"),
        bollinger_squeeze=bool(tech.get("bollinger_squeeze")),
        cmf_20=tech.get("cmf_20"),
        mfi_14=tech.get("mfi_14"),
        chandelier_stop=tech.get("chandelier_stop"),
        held_quantity=float(held_quantity or 0.0),
        held_avg_cost=held_avg_cost,
        held_weight_pct=float(held_weight_pct or 0.0),
        mcap_rank=getattr(ticker, "mcap_rank", None),
        median_vol_30d_usd=tech.get("median_vol_30d_usd"),
    )

    if res.change_30d_pct is not None and btc_ret_30d is not None:
        res.rs_vs_btc_30d = round(res.change_30d_pct - btc_ret_30d, 2)
    if res.held_quantity > 0 and res.held_avg_cost and res.held_avg_cost > 0:
        res.held_pnl_pct = round((res.price / res.held_avg_cost - 1.0) * 100.0, 2)

    # Populate derivatives fields
    if derivatives is not None:
        res.deep_derivatives = bool(derivatives.deep_fetched)
        res.funding_pct = derivatives.funding_consensus_pct
        if res.funding_pct is None:
            res.funding_pct = derivatives.funding_binance_pct
        res.funding_sources = sum(
            1
            for f in (derivatives.funding_binance_pct, derivatives.funding_okx_pct, derivatives.funding_bybit_pct)
            if f is not None
        )
        res.perp_basis_pct = derivatives.perp_basis_pct
        res.oi_usd = derivatives.oi_usd
        res.oi_change_7d_pct = derivatives.oi_change_7d_pct
        res.top_trader_ls_ratio = derivatives.top_trader_ls_ratio
        res.retail_ls_ratio = derivatives.retail_ls_ratio
        res.whale_vs_retail_ratio = derivatives.whale_vs_retail_ratio
        res.taker_buy_sell_ratio = derivatives.taker_buy_sell_ratio

    # Chain TVL lookup
    chain_name = COIN_TO_DEFILLAMA_CHAIN.get(base)
    if chain_name:
        res.chain_name = chain_name
        res.chain_tvl_usd = macro.chain_tvl_usd.get(chain_name)

    # ------------------------------------------------------------------
    # PILLAR 1: Trend & 5-SMA Ensemble (0..30)
    # ------------------------------------------------------------------
    p1 = (res.sma5_exposure_pct / 100.0) * 14.0  # 0..14
    if res.ema20 and res.price > res.ema20:
        p1 += 3.0
    if res.sma50 and res.ema20 and res.ema20 > res.sma50:
        p1 += 3.5
    if res.above_sma200 is True:
        p1 += 3.0
    elif res.above_sma200 is False:
        p1 -= 2.5
    if res.adx_14 is not None:
        if res.adx_14 >= 22.0 and res.sma5_exposure_pct >= 60.0:
            p1 += 4.5  # confirmed strong uptrend
        elif res.adx_14 >= 25.0 and res.sma5_exposure_pct <= 20.0:
            p1 -= 3.0  # strong downtrend
        elif res.adx_14 < 18.0:
            p1 -= 3.0  # flat/choppy range penalty (prevents false AL in sideways chop)
    if res.bollinger_squeeze and res.ema20 and res.price >= res.ema20:
        p1 += 2.0
    res.score_trend = round(_clamp(p1, 0.0, 30.0), 1)

    # ------------------------------------------------------------------
    # PILLAR 2: Momentum & Coin/BTC Relative Strength (0..20)
    # ------------------------------------------------------------------
    p2 = 7.5  # neutral base
    if res.change_7d_pct is not None:
        p2 += _clamp(res.change_7d_pct * 0.22, -3.5, 4.0)
    if res.change_30d_pct is not None:
        p2 += _clamp(res.change_30d_pct * 0.14, -4.0, 4.5)
    if res.change_90d_pct is not None:
        p2 += _clamp(res.change_90d_pct * 0.05, -2.0, 2.5)
    if base != "BTC" and res.rs_vs_btc_30d is not None:
        p2 += _clamp(res.rs_vs_btc_30d * 0.15, -3.5, 4.0)
    if res.rsi_14 is not None:
        if res.rsi_14 > 78.0:
            p2 -= 3.0  # overheated chase risk
        elif 50.0 <= res.rsi_14 <= 68.0 and res.sma5_exposure_pct >= 60.0 and (res.change_30d_pct or 0.0) > 3.0:
            p2 += 1.5
        elif res.rsi_14 < 28.0:
            p2 -= 1.0  # falling knife until trend stabilizes
    res.score_momentum = round(_clamp(p2, 0.0, 20.0), 1)

    # ------------------------------------------------------------------
    # PILLAR 3: Derivatives, Whale Positioning & Orderflow (0..25)
    # ------------------------------------------------------------------
    p3 = 11.0  # neutral midpoint
    # Funding rate (3-exchange consensus or Binance bulk)
    if res.funding_pct is not None:
        if res.funding_pct >= 0.08:
            p3 -= 6.0  # extreme leveraged euphoria
        elif res.funding_pct >= 0.05:
            p3 -= 4.0  # crowded longs
        elif 0.0 <= res.funding_pct <= 0.025:
            p3 += 1.5  # healthy carry
        elif res.funding_pct < -0.015:
            # Negative funding: bullish squeeze fuel if price holding/rising, bearish if crashing
            if (res.change_7d_pct or 0.0) >= -2.0:
                p3 += 3.0
            else:
                p3 -= 1.0

    # 4-Quadrant Price × OI Regime
    oi_label, oi_delta = _classify_oi_regime(res.change_7d_pct, res.oi_change_7d_pct)
    res.oi_regime = oi_label
    p3 += oi_delta

    # Whale (Top 20% Trader) vs Retail L/S Divergence
    if res.whale_vs_retail_ratio is not None:
        if res.whale_vs_retail_ratio >= 1.15:
            p3 += 3.5
        elif res.whale_vs_retail_ratio >= 1.05:
            p3 += 1.5
        elif res.whale_vs_retail_ratio <= 0.85:
            p3 -= 3.5
        elif res.whale_vs_retail_ratio <= 0.93:
            p3 -= 1.5

    # Aggressive Taker Buy/Sell Volume Ratio
    if res.taker_buy_sell_ratio is not None:
        if res.taker_buy_sell_ratio >= 1.08:
            p3 += 2.5
        elif res.taker_buy_sell_ratio >= 1.02:
            p3 += 1.0
        elif res.taker_buy_sell_ratio <= 0.92:
            p3 -= 2.5
        elif res.taker_buy_sell_ratio <= 0.97:
            p3 -= 1.0

    # Universal Spot OHLCV Money Flow (CMF20 + MFI14)
    if res.cmf_20 is not None:
        if res.cmf_20 >= 0.10:
            p3 += 2.5
        elif res.cmf_20 >= 0.03:
            p3 += 1.0
        elif res.cmf_20 <= -0.10:
            p3 -= 2.5
        elif res.cmf_20 <= -0.03:
            p3 -= 1.0
    if res.mfi_14 is not None:
        if 55.0 <= res.mfi_14 <= 78.0:
            p3 += 1.0
        elif res.mfi_14 < 30.0:
            p3 -= 1.0
    res.score_derivatives = round(_clamp(p3, 0.0, 25.0), 1)

    # ------------------------------------------------------------------
    # PILLAR 4: On-Chain & Macro Liquidity (0..15)
    # ------------------------------------------------------------------
    p4 = 6.5
    if macro.stablecoin_change_30d_pct is not None:
        p4 += _clamp(macro.stablecoin_change_30d_pct * 0.8, -3.0, 3.0)
    if macro.stablecoin_change_7d_pct is not None:
        p4 += _clamp(macro.stablecoin_change_7d_pct * 1.2, -1.5, 1.5)
    if res.chain_tvl_usd and res.chain_tvl_usd >= 1e9:
        p4 += 1.5  # Deep blue-chip L1/L2 TVL base
    elif res.chain_tvl_usd and res.chain_tvl_usd >= 2e8:
        p4 += 0.8
    if macro.btc_dominance_pct is not None:
        if base == "BTC" and macro.btc_dominance_pct >= 55.0:
            p4 += 1.0
        elif base != "BTC" and macro.btc_dominance_pct >= 62.0 and (res.rs_vs_btc_30d or 0.0) < 0:
            p4 -= 1.5  # BTC dominance crushing lagging alts
    res.score_onchain = round(_clamp(p4, 0.0, 15.0), 1)

    # ------------------------------------------------------------------
    # PILLAR 5: Sentiment & Volatility Risk (0..10)
    # ------------------------------------------------------------------
    p5 = 4.5
    fg = macro.fear_greed_value
    if fg is not None:
        if fg >= 80:
            p5 -= 2.5  # Extreme Greed caution
        elif fg >= 68:
            p5 -= 1.0
        elif fg <= 20:
            # Extreme Fear: contrarian bonus ONLY if trend/flow is stabilizing
            if res.sma5_exposure_pct >= 40.0 or (res.cmf_20 is not None and res.cmf_20 > 0.05):
                p5 += 2.5
            else:
                p5 -= 1.0
        elif 35 <= fg <= 62:
            p5 += 0.5
    if res.atr_pct is not None:
        if res.atr_pct <= 6.0:
            p5 += 1.0
        elif res.atr_pct >= 14.0:
            p5 -= 2.0  # extreme whipsaw volatility
    if res.chandelier_stop and res.price > res.chandelier_stop:
        p5 += 1.0
    elif res.chandelier_stop and res.price < res.chandelier_stop:
        p5 -= 1.5
    res.score_sentiment = round(_clamp(p5, 0.0, 10.0), 1)

    total = int(round(_clamp(res.score_trend + res.score_momentum + res.score_derivatives + res.score_onchain + res.score_sentiment, 0.0, 100.0)))
    # Short-history guard: newly listed coins (<120 daily bars) cannot be validated by the
    # 5-SMA ensemble / 90d momentum, so their score is capped and fresh AL is vetoed below.
    short_history = 0 < res.bars_count < 120
    if short_history:
        total = min(total, 64)
        res.anomaly_tags.append(f"🆕 KISA GEÇMİŞ ({res.bars_count}g)")
    res.total_score = total

    # ------------------------------------------------------------------
    # Anomaly / Notable Move Tags (to spot sudden pumps/dumps/squeezes across 100+ coins)
    # ------------------------------------------------------------------
    if (res.change_24h_pct >= 7.0 or (res.change_7d_pct or 0.0) >= 18.0) and (res.volume_ratio_20d or 0.0) >= 1.6:
        res.anomaly_tags.append("🚀 HACİMLİ KIRILIM")
    if res.funding_pct is not None and res.funding_pct <= -0.02 and res.change_24h_pct > 2.0:
        res.anomaly_tags.append("⚡ SHORT SQUEEZE")
    if res.funding_pct is not None and res.funding_pct >= 0.05 and (res.rsi_14 or 0.0) >= 70.0:
        res.anomaly_tags.append("⚠️ FOMO / AŞIRI KALDIRAÇ")
    if res.change_24h_pct <= -8.0 or (res.change_7d_pct or 0.0) <= -18.0:
        res.anomaly_tags.append("🩸 SERT DÜŞÜŞ")
    if res.whale_vs_retail_ratio is not None and res.whale_vs_retail_ratio >= 1.20:
        res.anomaly_tags.append("🐋 BALİNA AYRIŞMASI+")
    if res.bollinger_squeeze:
        res.anomaly_tags.append("🌀 SIKIŞMA (SQUEEZE)")

    # ------------------------------------------------------------------
    # Hard Veto Gates + Position-Agnostic Raw Signal
    # ------------------------------------------------------------------
    vetoes: List[str] = []
    if total >= 70:
        raw = "AL"
    elif total <= 35:
        raw = "SAT"
    elif total < 45:
        raw = "UZAK_DUR"
    else:
        raw = "IZLE"

    # Veto 0: Thin-liquidity guard (slippage / manipulation risk) — no fresh AL below $15M 24h volume
    if raw == "AL" and base not in CORE_CRYPTO_MAJORS and res.quote_volume_24h_usd < 15_000_000:
        raw = "IZLE"
        vetoes.append(f"Düşük likidite (24s hacim {_fmt_usd_compact(res.quote_volume_24h_usd)} < $15M)")

    # Veto 1: Crowded Leverage FOMO Shield
    if raw == "AL" and res.funding_pct is not None and (
        res.funding_pct >= 0.08 or (res.funding_pct >= 0.05 and (res.rsi_14 or 0.0) >= 70.0)
    ):
        raw = "IZLE"
        rsi_txt = f" + RSI {res.rsi_14:.0f}" if res.rsi_14 is not None else ""
        vetoes.append(f"Funding aşırı kalabalık ({res.funding_pct:+.3f}%/8s{rsi_txt})")

    # Veto 2: BTC Macro Bear Gate for Altcoins
    if raw == "AL" and base != "BTC" and btc_regime == "BEAR":
        exceptional_alt = (
            total >= 78
            and (res.rs_vs_btc_30d or 0.0) >= 20.0
            and (res.cmf_20 or 0.0) >= 0.08
            and res.sma5_exposure_pct >= 80.0
        )
        if not exceptional_alt:
            raw = "IZLE"
            vetoes.append("BTC ayı rejimi (SMA200 altı & 5-SMA<=%20) — altcoin AL freni")

    # Veto 3: Weak Trend / Below Chandelier Stop cannot be fresh AL
    if raw == "AL" and res.chandelier_stop and res.price < res.chandelier_stop:
        raw = "IZLE"
        vetoes.append("Fiyat Chandelier iz süren stop altında")
    if raw == "AL" and res.sma5_exposure_pct < 40.0:
        raw = "IZLE"
        vetoes.append(f"5-SMA trend teyidi yetersiz (%{res.sma5_exposure_pct:.0f})")

    res.raw_signal = raw
    res.veto_reasons = vetoes

    # ------------------------------------------------------------------
    # Position-Aware Decision Matrix (Elde Yok vs Elde Var -> TUT!)
    # ------------------------------------------------------------------
    below_stop = bool(res.chandelier_stop and res.price < res.chandelier_stop)
    if res.held_quantity <= 0:
        res.decision_code = raw
        res.decision_label = _signal_emoji(raw)
        if raw == "AL":
            res.rationale = "Çoklu-SMA trend + akış + türev teyitli giriş kurulumu"
        elif raw == "SAT":
            res.rationale = "Aşağı yönlü baskı ve zayıf akış; yeni girişten kaçın"
        elif raw == "UZAK_DUR":
            res.rationale = "Trend zayıf veya BTC'ye göre geride; uzak dur"
        else:
            res.rationale = "; ".join(vetoes) if vetoes else "Trend/akış tam teyitli değil; geri çekilme veya kırılım izle"
    else:
        w = res.held_weight_pct
        if total < 30 or (below_stop and (raw == "SAT" or res.sma5_exposure_pct <= 20.0)):
            res.decision_code = "SAT"
            res.rationale = "Chandelier stop kırıldı veya skor kritik eşiğin (<30) altında"
        elif total < 45 or below_stop or (res.sma5_exposure_pct <= 20.0 and total < 55):
            res.decision_code = "AZALT"
            res.rationale = "Trend/destek zayıfladı; kademeli kâr al veya risk düşür"
        elif account_position_count >= 3 and w >= 35.0 and total < 68:
            res.decision_code = "AZALT"
            res.rationale = f"Tek coin yoğunlaşması yüksek (%{w:.1f} >= %35); ağırlık dengele"
        elif raw == "AL" and total >= 68:
            if account_position_count >= 3 and w >= 25.0:
                res.decision_code = "TUT"
                res.rationale = f"Sinyal güçlü ama portföy ağırlığı %{w:.1f} (>=%25 sınırı); kârı sür"
            else:
                res.decision_code = "EKLE"
                res.rationale = "Trend + akış + türev teyitli ve ağırlık müsait (kademeli ekleme)"
        else:
            res.decision_code = "TUT"
            res.rationale = "Trend/destek korunuyor; Chandelier stop kırılmadıkça pozisyonu sürdür"
        res.decision_label = _signal_emoji(res.decision_code)

    return res


def trend_rule_targets(
    ohlcv_df: Optional[pd.DataFrame], live_price: Optional[float] = None
) -> Optional[Tuple[float, float, Optional[float]]]:
    """5-SMA target shares at the previous close, the last close and (if given) a close at ``live_price``.

    Calls the paper book's own ``current_targets`` on closed daily bars, so the scanner cannot drift
    from the validated rule.
    """
    if ohlcv_df is None or ohlcv_df.empty:
        return None
    closes = pd.DataFrame({"c": ohlcv_df["close"].astype(float).to_numpy()}, index=pd.to_datetime(ohlcv_df["date"]))
    cfg = TrendConfig(assets=("c",))
    prev, now = current_targets(closes.iloc[:-1], cfg)["c"], current_targets(closes, cfg)["c"]
    if "date" not in prev:  # shorter history than the longest average
        return None
    live = None
    if live_price and live_price > 0:
        tomorrow = pd.DataFrame({"c": [float(live_price)]}, index=[closes.index[-1] + pd.Timedelta(days=1)])
        live = current_targets(pd.concat([closes, tomorrow]), cfg)["c"]["weight"]
    return prev["weight"], now["weight"], live


def rule_code(prev_weight: float, weight: float, held: bool) -> str:
    """The 5-SMA label; for a coin you hold, AL reads EKLE and a cash target (İZLE) reads SAT."""
    code = action_code(prev_weight, weight)
    return {"AL": "EKLE", "IZLE": "SAT"}.get(code, code) if held else code


def apply_decision_layer(a: CryptoAssetAnalysis, ohlcv_df: Optional[pd.DataFrame]) -> CryptoAssetAnalysis:
    """Decisions come only from the validated 5-SMA rule (BTC, ETH); every other coin becomes RADAR.

    The 5-pillar engine's own view stays in raw_signal / total_score for ranking and later calibration.
    """
    targets = trend_rule_targets(ohlcv_df, a.price) if a.symbol in TREND_RULE_ASSETS else None
    if targets is None:
        a.decision_code = "RADAR"
    else:
        prev, now, live = targets
        a.trend_prev_target_pct, a.trend_target_pct = round(prev * 100), round(now * 100)
        a.trend_live_target_pct = None if live is None else round(live * 100)
        a.decision_code = rule_code(prev, now, a.held_quantity > 0)
    a.decision_label = _signal_emoji(a.decision_code)
    return a


def _radar_line(a: CryptoAssetAnalysis) -> str:
    rs = f" RS30g:{_fmt_pct(a.rs_vs_btc_30d)}" if a.rs_vs_btc_30d is not None else ""
    fr = f" FR:{a.funding_pct:+.3f}%" if a.funding_pct is not None else ""
    tags = f" {' '.join(a.anomaly_tags[:2])}" if a.anomaly_tags else ""
    return (
        f"{a.symbol} — {a.total_score}p | {_fmt_price(a.price)} (24s:{_fmt_pct(a.change_24h_pct)}) | "
        f"5SMA:%{a.sma5_exposure_pct:.0f}{rs}{fr}{tags}"
    )


class CryptoSignalService:
    """Orchestrates 100+ crypto scanning, SQLite persistence, and Telegram formatting."""

    def __init__(
        self,
        *,
        db_path: Optional[str] = None,
        fetcher: Optional[CryptoIntelligenceFetcher] = None,
        midas_service: Any = None,
    ) -> None:
        if db_path:
            self.db_path = Path(db_path)
        else:
            try:
                from src.config import get_config

                cfg = get_config()
                self.db_path = Path(getattr(cfg, "database_path", None) or "data/stock_analysis.db")
            except Exception:
                self.db_path = Path("data/stock_analysis.db")
        self.fetcher = fetcher or CryptoIntelligenceFetcher()
        self._midas_service = midas_service
        self._ensure_schema()

    def _connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path), timeout=15)
        conn.row_factory = sqlite3.Row
        return conn

    def _ensure_schema(self) -> None:
        conn = self._connect()
        try:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS crypto_analysis_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    scan_date TEXT NOT NULL,
                    scanned_at TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    pair TEXT NOT NULL,
                    price REAL NOT NULL,
                    change_24h_pct REAL,
                    change_7d_pct REAL,
                    change_30d_pct REAL,
                    rs_vs_btc_30d REAL,
                    quote_volume_24h_usd REAL,
                    score INTEGER NOT NULL,
                    raw_signal TEXT NOT NULL,
                    decision_code TEXT NOT NULL,
                    sma5_exposure_pct REAL,
                    funding_pct REAL,
                    oi_regime TEXT,
                    whale_vs_retail REAL,
                    chandelier_stop REAL,
                    anomaly_tags TEXT,
                    btc_regime TEXT,
                    payload_json TEXT
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_crypto_hist_date_sym ON crypto_analysis_history(scan_date, symbol)"
            )
            conn.commit()
        finally:
            conn.close()

    def _get_held_crypto_map(self) -> Tuple[Dict[str, Dict[str, Any]], int]:
        """Return ({'BTC': {qty, avg_cost, weight_pct}}, position_count) from MidasPortfolioService."""
        try:
            svc = self._midas_service
            if svc is None:
                from src.services.midas_portfolio_service import MidasPortfolioService

                svc = MidasPortfolioService(db_path=str(self.db_path))
                self._midas_service = svc
            positions = [p for p in svc.get_held_positions() if p.market == "CRYPTO"]
            out: Dict[str, Dict[str, Any]] = {}
            for p in positions:
                base = normalize_crypto_base(p.symbol)
                out[base] = {
                    "quantity": p.quantity,
                    "avg_cost": p.avg_cost,
                    "weight_pct": p.weight_pct,
                }
            return out, len(out)
        except Exception as exc:
            logger.debug("[CryptoSignal] held crypto lookup skipped: %s", exc)
            return {}, 0

    @staticmethod
    def _determine_btc_regime(btc_df: Optional[pd.DataFrame]) -> Tuple[str, Optional[float], float, Optional[float]]:
        if btc_df is None or btc_df.empty:
            return "NEUTRAL", None, 50.0, None
        tech = _compute_technical_metrics(btc_df)
        px = tech.get("close")
        exp = float(tech.get("sma5_exposure_pct") or 0.0)
        above200 = tech.get("above_sma200")
        ret30 = tech.get("ret_30d")
        if above200 is True and exp >= 60.0:
            regime = "BULL"
        elif above200 is False and exp <= 20.0:
            regime = "BEAR"
        else:
            regime = "NEUTRAL"
        return regime, px, exp, ret30

    def scan_universe(
        self,
        *,
        limit: int = DEFAULT_CRYPTO_UNIVERSE_SIZE,
        deep_enrich_top: int = DEFAULT_DEEP_ENRICH_COUNT,
        save_to_db: bool = True,
        force_refresh: bool = False,
    ) -> CryptoScanReport:
        """Run full 2-stage scan over 100+ liquid USDT cryptos + all held positions."""
        now_utc = datetime.now(timezone.utc)
        scanned_at = now_utc.strftime("%Y-%m-%d %H:%M UTC")
        scan_date = now_utc.strftime("%Y-%m-%d")

        held_map, held_count = self._get_held_crypto_map()
        universe = self.fetcher.fetch_top_liquid_universe(limit=max(limit, 100), force_refresh=force_refresh)
        ticker_by_base: Dict[str, CryptoTickerSnapshot] = {t.base: t for t in universe}

        # Guarantee all held crypto symbols are included in the scan!
        for h_base in held_map:
            if h_base not in ticker_by_base:
                st = self.fetcher.fetch_single_ticker(h_base)
                if st:
                    ticker_by_base[h_base] = st
                    universe.append(st)

        # Stage 1: Bulk funding (1 call for all ~300 futures pairs) + Macro context + Batch 265d OHLCV
        bulk_funding = self.fetcher.fetch_bulk_binance_funding(force_refresh=force_refresh)
        macro = self.fetcher.fetch_macro_context(force_refresh=force_refresh)
        bases_to_fetch = [t.base for t in universe]
        if "BTC" not in bases_to_fetch:
            bases_to_fetch.insert(0, "BTC")
        ohlcv_map = self.fetcher.fetch_daily_ohlcv_batch(bases_to_fetch, limit=265, max_workers=8, force_refresh=force_refresh)

        btc_regime, btc_price, btc_exp, btc_ret_30d = self._determine_btc_regime(ohlcv_map.get("BTC"))

        # Tiered liquidity filter (institutional index standard, calibrated for Binance-spot share):
        #   T1: mcap_rank <= 15 (no volume floor)
        #   T2: 16..50 (30d median Binance spot volume >= $3M)
        #   T3: 51+ (30d median Binance spot volume >= $1M)
        # Held positions and CORE_CRYPTO_MAJORS are always preserved.
        has_mcap_ranks = any(getattr(t, "mcap_rank", None) is not None for t in universe)
        filtered_universe: List[CryptoTickerSnapshot] = []
        tier_by_base: Dict[str, str] = {}
        target_cap = max(limit, 100)
        for t in universe:
            is_protected = (t.base in held_map) or (t.base in CORE_CRYPTO_MAJORS)
            if not has_mcap_ranks:
                filtered_universe.append(t)
                continue
            rank = getattr(t, "mcap_rank", None)
            df_t = ohlcv_map.get(t.base)
            med_vol = None
            if df_t is not None and not df_t.empty and "quote_volume" in df_t.columns:
                qvs = pd.to_numeric(df_t["quote_volume"], errors="coerce").dropna()
                if len(qvs) >= 7:
                    med_vol = float(qvs.tail(30).median())
            if med_vol is None:
                med_vol = t.quote_volume_24h_usd

            if rank is not None and rank <= 15:
                tier_by_base[t.base] = "T1"
                filtered_universe.append(t)
            elif rank is not None and rank <= 50:
                if is_protected or med_vol >= 3_000_000:
                    tier_by_base[t.base] = "T2"
                    filtered_universe.append(t)
            else:
                if is_protected or med_vol >= 1_000_000:
                    tier_by_base[t.base] = "T3"
                    filtered_universe.append(t)

        # Keep up to target_cap (plus any held coins)
        if len(filtered_universe) > target_cap:
            kept = [t for t in filtered_universe[:target_cap]]
            kept_set = {t.base for t in kept}
            for t in filtered_universe[target_cap:]:
                if t.base in held_map and t.base not in kept_set:
                    kept.append(t)
                    kept_set.add(t.base)
            filtered_universe = kept

        # Preliminary Stage-1 scoring across ALL filtered universe coins
        prelim: List[CryptoAssetAnalysis] = []
        for t in filtered_universe:
            bf = bulk_funding.get(t.base)
            light_deriv = (
                CryptoDerivativesSnapshot(
                    base=t.base,
                    pair=t.pair,
                    funding_binance_pct=bf.get("funding_pct"),
                    funding_consensus_pct=bf.get("funding_pct"),
                    perp_basis_pct=bf.get("basis_pct"),
                    deep_fetched=False,
                )
                if bf
                else None
            )
            h_info = held_map.get(t.base) or {}
            a = score_crypto_asset(
                ticker=t,
                ohlcv_df=ohlcv_map.get(t.base),
                btc_ret_30d=btc_ret_30d,
                btc_regime=btc_regime,
                derivatives=light_deriv,
                macro=macro,
                held_quantity=float(h_info.get("quantity") or 0.0),
                held_avg_cost=h_info.get("avg_cost"),
                held_weight_pct=float(h_info.get("weight_pct") or 0.0),
                account_position_count=max(held_count, 1),
            )
            a.tier = tier_by_base.get(t.base, "")
            prelim.append(a)

        # Stage 2: Deep 3-Exchange Derivatives + Whale/Retail L/S + OI + Taker Flow on:
        #   - Core majors + all held coins + top high-scoring candidates + sharpest 24h movers
        deep_targets: List[str] = []
        seen_deep = set()

        def _add_deep(sym: str) -> None:
            if sym in ticker_by_base and sym not in seen_deep:
                seen_deep.add(sym)
                deep_targets.append(sym)

        for sym in CORE_CRYPTO_MAJORS:
            _add_deep(sym)
        for sym in held_map:
            _add_deep(sym)
        for a in sorted(prelim, key=lambda x: x.total_score, reverse=True):
            if len(deep_targets) >= deep_enrich_top:
                break
            _add_deep(a.symbol)
        # Also include top 5 sharpest 24h movers (interesting pumps/dumps!)
        for a in sorted(prelim, key=lambda x: abs(x.change_24h_pct), reverse=True)[:5]:
            _add_deep(a.symbol)

        deep_map = self.fetcher.fetch_deep_derivatives_batch(deep_targets, bulk_funding=bulk_funding, max_workers=6)

        final_assets: List[CryptoAssetAnalysis] = []
        for a in prelim:
            if a.symbol in deep_map:
                t = ticker_by_base[a.symbol]
                h_info = held_map.get(a.symbol) or {}
                enriched = score_crypto_asset(
                    ticker=t,
                    ohlcv_df=ohlcv_map.get(a.symbol),
                    btc_ret_30d=btc_ret_30d,
                    btc_regime=btc_regime,
                    derivatives=deep_map[a.symbol],
                    macro=macro,
                    held_quantity=float(h_info.get("quantity") or 0.0),
                    held_avg_cost=h_info.get("avg_cost"),
                    held_weight_pct=float(h_info.get("weight_pct") or 0.0),
                    account_position_count=max(held_count, 1),
                )
                enriched.tier = a.tier
                final_assets.append(enriched)
            else:
                final_assets.append(a)

        for a in final_assets:
            apply_decision_layer(a, ohlcv_map.get(a.symbol))
        final_assets.sort(key=lambda x: (-x.total_score, -x.quote_volume_24h_usd))
        radar_movers = list(getattr(self.fetcher, "radar_movers", None) or [])
        report = CryptoScanReport(
            scanned_at=scanned_at,
            scan_date=scan_date,
            universe_count=len(final_assets),
            btc_regime=btc_regime,
            btc_price=btc_price,
            btc_sma5_exposure_pct=btc_exp,
            macro=macro,
            assets=final_assets,
            radar_movers=radar_movers,
        )
        if save_to_db and final_assets:
            self._save_scan_report(report)
        return report

    def analyze_single_coin(self, raw_symbol: str) -> Tuple[Optional[CryptoAssetAnalysis], Optional[CryptoMacroSnapshot], str]:
        """On-demand deep analysis for ANY Binance USDT crypto symbol."""
        base = normalize_crypto_base(raw_symbol)
        if not base:
            return None, None, "NEUTRAL"
        ticker = self.fetcher.fetch_single_ticker(base)
        if ticker is None:
            return None, None, "NEUTRAL"

        macro = self.fetcher.fetch_macro_context()
        ohlcv = self.fetcher.fetch_daily_ohlcv(base, limit=265)
        btc_df = ohlcv if base == "BTC" else self.fetcher.fetch_daily_ohlcv("BTC", limit=265)
        btc_regime, _, _, btc_ret_30d = self._determine_btc_regime(btc_df)
        deriv = self.fetcher.fetch_deep_derivatives(base)

        held_map, held_count = self._get_held_crypto_map()
        h_info = held_map.get(base) or {}
        analysis = score_crypto_asset(
            ticker=ticker,
            ohlcv_df=ohlcv,
            btc_ret_30d=btc_ret_30d,
            btc_regime=btc_regime,
            derivatives=deriv,
            macro=macro,
            held_quantity=float(h_info.get("quantity") or 0.0),
            held_avg_cost=h_info.get("avg_cost"),
            held_weight_pct=float(h_info.get("weight_pct") or 0.0),
            account_position_count=max(held_count, 1),
        )
        return apply_decision_layer(analysis, ohlcv), macro, btc_regime

    def _save_scan_report(self, report: CryptoScanReport) -> None:
        conn = self._connect()
        try:
            # Replace same-day snapshot for clean daily history
            conn.execute("DELETE FROM crypto_analysis_history WHERE scan_date = ?", (report.scan_date,))
            rows = []
            for a in report.assets:
                payload = asdict(a)
                payload["macro"] = asdict(report.macro)
                payload["btc_sma5_exposure_pct"] = report.btc_sma5_exposure_pct
                payload["btc_price"] = report.btc_price
                payload["radar_movers"] = report.radar_movers
                rows.append(
                    (
                        report.scan_date,
                        report.scanned_at,
                        a.symbol,
                        a.pair,
                        a.price,
                        a.change_24h_pct,
                        a.change_7d_pct,
                        a.change_30d_pct,
                        a.rs_vs_btc_30d,
                        a.quote_volume_24h_usd,
                        a.total_score,
                        a.raw_signal,
                        a.decision_code,
                        a.sma5_exposure_pct,
                        a.funding_pct,
                        a.oi_regime,
                        a.whale_vs_retail_ratio,
                        a.chandelier_stop,
                        json.dumps(a.anomaly_tags, ensure_ascii=False),
                        report.btc_regime,
                        json.dumps(payload, ensure_ascii=False),
                    )
                )
            conn.executemany(
                """
                INSERT INTO crypto_analysis_history (
                    scan_date, scanned_at, symbol, pair, price,
                    change_24h_pct, change_7d_pct, change_30d_pct, rs_vs_btc_30d,
                    quote_volume_24h_usd, score, raw_signal, decision_code,
                    sma5_exposure_pct, funding_pct, oi_regime, whale_vs_retail,
                    chandelier_stop, anomaly_tags, btc_regime, payload_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                rows,
            )
            conn.commit()
        finally:
            conn.close()

    def load_saved_scan(self, scan_date: Optional[str] = None) -> Optional[CryptoScanReport]:
        """Load latest (or specific date) 100+ coin scan from SQLite for instant Telegram lookup."""
        conn = self._connect()
        try:
            if scan_date:
                target_date = scan_date
            else:
                r = conn.execute("SELECT MAX(scan_date) FROM crypto_analysis_history").fetchone()
                if not r or not r[0]:
                    return None
                target_date = str(r[0])

            rows = conn.execute(
                "SELECT * FROM crypto_analysis_history WHERE scan_date = ? ORDER BY score DESC, quote_volume_24h_usd DESC",
                (target_date,),
            ).fetchall()
            if not rows:
                return None

            assets: List[CryptoAssetAnalysis] = []
            macro_obj: Optional[CryptoMacroSnapshot] = None
            btc_exp = 0.0
            btc_px = None
            radar_movers: List[Dict[str, Any]] = []
            btc_regime = str(rows[0]["btc_regime"] or "NEUTRAL")
            scanned_at = str(rows[0]["scanned_at"] or target_date)

            for row in rows:
                payload = json.loads(row["payload_json"]) if row["payload_json"] else {}
                if not radar_movers and isinstance(payload.get("radar_movers"), list):
                    radar_movers = payload["radar_movers"]
                if macro_obj is None and isinstance(payload.get("macro"), dict):
                    m = payload["macro"]
                    macro_obj = CryptoMacroSnapshot(
                        fetched_at=str(m.get("fetched_at") or scanned_at),
                        fear_greed_value=m.get("fear_greed_value"),
                        fear_greed_label=str(m.get("fear_greed_label") or "N/A"),
                        fear_greed_7d_delta=m.get("fear_greed_7d_delta"),
                        btc_dominance_pct=m.get("btc_dominance_pct"),
                        eth_dominance_pct=m.get("eth_dominance_pct"),
                        total_mcap_change_24h_pct=m.get("total_mcap_change_24h_pct"),
                        stablecoin_total_usd=m.get("stablecoin_total_usd"),
                        stablecoin_change_7d_pct=m.get("stablecoin_change_7d_pct"),
                        stablecoin_change_30d_pct=m.get("stablecoin_change_30d_pct"),
                        total_defi_tvl_usd=m.get("total_defi_tvl_usd"),
                        chain_tvl_usd=m.get("chain_tvl_usd") or {},
                        btc_mempool_fast_fee=m.get("btc_mempool_fast_fee"),
                        sources_ok=m.get("sources_ok") or [],
                    )
                    btc_exp = float(payload.get("btc_sma5_exposure_pct") or 0.0)
                    btc_px = payload.get("btc_price")

                a = CryptoAssetAnalysis(
                    symbol=str(row["symbol"]),
                    pair=str(row["pair"]),
                    price=float(row["price"]),
                    change_24h_pct=float(row["change_24h_pct"] or 0.0),
                    quote_volume_24h_usd=float(row["quote_volume_24h_usd"] or 0.0),
                    change_7d_pct=row["change_7d_pct"],
                    change_30d_pct=row["change_30d_pct"],
                    rs_vs_btc_30d=row["rs_vs_btc_30d"],
                    sma5_exposure_pct=float(row["sma5_exposure_pct"] or 0.0),
                    funding_pct=row["funding_pct"],
                    oi_regime=str(row["oi_regime"] or "Veri Yok"),
                    whale_vs_retail_ratio=row["whale_vs_retail"],
                    chandelier_stop=row["chandelier_stop"],
                    total_score=int(row["score"]),
                    raw_signal=str(row["raw_signal"]),
                    decision_code=str(row["decision_code"]),
                    decision_label=_signal_emoji(str(row["decision_code"])),
                    anomaly_tags=json.loads(row["anomaly_tags"]) if row["anomaly_tags"] else [],
                    rationale=str(payload.get("rationale") or ""),
                    veto_reasons=list(payload.get("veto_reasons") or []),
                    held_quantity=float(payload.get("held_quantity") or 0.0),
                    held_avg_cost=payload.get("held_avg_cost"),
                    held_pnl_pct=payload.get("held_pnl_pct"),
                    held_weight_pct=float(payload.get("held_weight_pct") or 0.0),
                    deep_derivatives=bool(payload.get("deep_derivatives")),
                    tier=str(payload.get("tier") or ""),
                    mcap_rank=payload.get("mcap_rank"),
                    median_vol_30d_usd=payload.get("median_vol_30d_usd"),
                    trend_target_pct=payload.get("trend_target_pct"),
                    trend_prev_target_pct=payload.get("trend_prev_target_pct"),
                    trend_live_target_pct=payload.get("trend_live_target_pct"),
                )
                assets.append(a)

            return CryptoScanReport(
                scanned_at=scanned_at,
                scan_date=target_date,
                universe_count=len(assets),
                btc_regime=btc_regime,
                btc_price=btc_px,
                btc_sma5_exposure_pct=btc_exp,
                macro=macro_obj or CryptoMacroSnapshot(fetched_at=scanned_at),
                assets=assets,
                radar_movers=radar_movers,
            )
        finally:
            conn.close()

    # ------------------------------------------------------------------
    # Telegram Turkish Report Formatters
    # ------------------------------------------------------------------
    @staticmethod
    def format_macro_header(report: CryptoScanReport) -> List[str]:
        m = report.macro
        regime_tr = {"BULL": "🟢 BOĞA", "BEAR": "🔴 AYI", "NEUTRAL": "🟡 NÖTR"}.get(report.btc_regime, report.btc_regime)
        lines = [
            f"🪙 Kripto Piyasa Radarı ({report.universe_count} Coin Tarandı · {report.scanned_at})",
            f"• BTC Rejimi: {regime_tr} | BTC günlük kapanış: {_fmt_price(report.btc_price)} | 5-SMA: %{report.btc_sma5_exposure_pct:.0f}",
        ]
        fg_str = f"{m.fear_greed_value}/100 ({m.fear_greed_label})" if m.fear_greed_value is not None else "N/A"
        btcd_str = f"%{m.btc_dominance_pct:.1f}" if m.btc_dominance_pct is not None else "N/A"
        stbl_str = (
            f"{_fmt_usd_compact(m.stablecoin_total_usd)} (7g:{_fmt_pct(m.stablecoin_change_7d_pct)} / 30g:{_fmt_pct(m.stablecoin_change_30d_pct)})"
            if m.stablecoin_total_usd
            else "N/A"
        )
        lines.append(f"• Fear & Greed: {fg_str} | BTC.D: {btcd_str}")
        lines.append(f"• Stablecoin Likiditesi: {stbl_str}")
        return lines

    @staticmethod
    def format_decision_lines(report: CryptoScanReport) -> List[str]:
        by_sym = {a.symbol: a for a in report.assets}
        lines = ["", "🧭 Karar — 5-SMA trend kuralı (hedef: o coin'e ayırdığınız paranın coin'de duracak kısmı):"]
        for sym in TREND_RULE_ASSETS:
            a = by_sym.get(sym)
            if a is None or a.trend_target_pct is None:
                lines.append(f"• {sym}: bu taramada 5-SMA kararı yok")
                continue
            live = ""
            if a.trend_live_target_pct is not None and a.trend_live_target_pct != a.trend_target_pct:
                live = f" | bugün bu fiyatla kapanırsa %{a.trend_live_target_pct}"
            lines.append(
                f"• {sym}: {a.decision_label} — hedef %{a.trend_target_pct} (önceki gün %{a.trend_prev_target_pct})"
                f" | {_fmt_price(a.price)}{live}"
            )
        return lines

    def format_overview_report(self, report: CryptoScanReport) -> str:
        lines = self.format_macro_header(report)
        trending = sum(1 for a in report.assets if a.sma5_exposure_pct >= 60)
        lines.append(f"• Radar genişliği: {len(report.assets)} coin'in {trending}'i yükseliş trendinde (5-SMA ≥ %60)")
        lines += self.format_decision_lines(report)

        held = [a for a in report.assets if a.held_quantity > 0]
        if held:
            lines.append("\n💼 Kripto Portföyünüz:")
            for a in held:
                pnl = f" ({a.held_pnl_pct:+.1f}%)" if a.held_pnl_pct is not None else ""
                extra = (
                    f" — hedef %{a.trend_target_pct}"
                    if a.trend_target_pct is not None
                    else f" ({a.total_score}p) | Stop: {_fmt_price(a.chandelier_stop)}"
                )
                lines.append(f"• {a.symbol} — {a.decision_label}{extra} | {_fmt_price(a.price)}{pnl}")

        radar = [a for a in report.assets if a.symbol not in TREND_RULE_ASSETS]
        by_sym = {a.symbol: a for a in radar}
        majors = [by_sym[s] for s in CORE_CRYPTO_MAJORS if s in by_sym]
        if majors:
            lines.append("\n📡 Radar — Büyük Coin'ler (5 sütun skoru, karar değil):")
            lines += [f"• {_radar_line(a)}" for a in majors]
        lines.append("\n📡 Radar — En Yüksek Skorlu 8 Coin (karar değil):")
        lines += [f"{i}. {f'[{a.tier}] ' if a.tier else ''}{_radar_line(a)}" for i, a in enumerate(radar[:8], 1)]

        # Notable Movers / Anomalies inside scored universe
        movers_up = sorted(report.assets, key=lambda x: x.change_24h_pct, reverse=True)[:4]
        movers_dn = sorted(report.assets, key=lambda x: x.change_24h_pct)[:4]
        lines.append("\n⚡ Sıra Dışı Hareketler (24s — Evren İçi):")
        up_txt = ", ".join(f"{a.symbol} {_fmt_pct(a.change_24h_pct)} ({a.total_score}p)" for a in movers_up)
        dn_txt = ", ".join(f"{a.symbol} {_fmt_pct(a.change_24h_pct)} ({a.total_score}p)" for a in movers_dn)
        lines.append(f"• Yükselenler: {up_txt}")
        lines.append(f"• Düşenler: {dn_txt}")

        if report.radar_movers:
            rad_txt = ", ".join(
                f"{m['symbol']} {_fmt_pct(m.get('change_24h_pct'))} ({_fmt_usd_compact(m.get('quote_volume_24h_usd'))})"
                for m in report.radar_movers[:5]
            )
            lines.append(f"\n📡 Evren Dışı Hareket Radarı (Puanlanmaz): {rad_txt}")

        lines.append("\n💡 Detay: /kripto BTC | Radar listesi: /kripto sinyaller | Canlı Tarama: /kripto tara")
        lines.append(DECISION_NOTE)
        return "\n".join(lines)

    def format_signals_report(self, report: CryptoScanReport) -> str:
        lines = self.format_macro_header(report)
        lines += self.format_decision_lines(report)
        radar = [a for a in report.assets if a.symbol not in TREND_RULE_ASSETS]
        lines.append("\n📡 Radar — 5 Sütun Skoru En Yüksek 15 Coin (karar değil):")
        lines += [f"• {_radar_line(a)} | Stop:{_fmt_price(a.chandelier_stop)}" for a in radar[:15]]
        anomalies = [a for a in radar if a.anomaly_tags][:8]
        if anomalies:
            lines.append("\n🔍 Anomali / Kırılım / Squeeze Radarı:")
            lines += [
                f"• {a.symbol} ({a.total_score}p) — {', '.join(a.anomaly_tags[:2])} | 24s:{_fmt_pct(a.change_24h_pct)}"
                for a in anomalies
            ]
        lines.append("\n" + DECISION_NOTE)
        return "\n".join(lines)

    @staticmethod
    def format_single_coin_report(
        a: CryptoAssetAnalysis,
        macro: Optional[CryptoMacroSnapshot],
        btc_regime: str,
    ) -> str:
        lines = [
            f"🪙 {a.symbol} ({a.pair}) — {a.decision_label} | Radar skoru: {a.total_score}/100",
            f"• Fiyat: {_fmt_price(a.price)} | 24s: {_fmt_pct(a.change_24h_pct)} | 7g: {_fmt_pct(a.change_7d_pct)} | 30g: {_fmt_pct(a.change_30d_pct)} | 90g: {_fmt_pct(a.change_90d_pct)}",
            f"• 24s Hacim: {_fmt_usd_compact(a.quote_volume_24h_usd)} | Hacim Oranı (20g): {a.volume_ratio_20d or '-'}x",
            (
                f"🧭 Karar (5-SMA trend kuralı): hedef %{a.trend_target_pct} (önceki gün %{a.trend_prev_target_pct})"
                + (
                    f" | bugün bu fiyatla kapanırsa %{a.trend_live_target_pct}"
                    if a.trend_live_target_pct not in (None, a.trend_target_pct)
                    else ""
                )
                if a.trend_target_pct is not None
                else "🧭 Karar: bu coin için doğrulanmış kural yok; aşağıdakiler yalnızca radar bilgisidir."
            ),
            "",
            "📊 5-Sütun Puan Dağılımı:",
            f"• 1) Trend & 5-SMA: {a.score_trend:.1f}/30 (5-SMA: %{a.sma5_exposure_pct:.0f} | SMA200: {'Üstünde ✅' if a.above_sma200 else ('Altında ❌' if a.above_sma200 is False else 'N/A')} | ADX: {a.adx_14 or '-'})",
            f"• 2) Momentum & RS: {a.score_momentum:.1f}/20 (Coin/BTC 30g RS: {_fmt_pct(a.rs_vs_btc_30d)} | RSI14: {a.rsi_14 or '-'})",
            f"• 3) Türev & Balina: {a.score_derivatives:.1f}/25 (CMF20: {a.cmf_20 if a.cmf_20 is not None else '-'} | MFI14: {a.mfi_14 or '-'})",
            f"• 4) On-Chain/Makro: {a.score_onchain:.1f}/15"
            + (f" ({a.chain_name} TVL: {_fmt_usd_compact(a.chain_tvl_usd)})" if a.chain_name and a.chain_tvl_usd else ""),
            f"• 5) Duygu & Risk: {a.score_sentiment:.1f}/10 (ATR14: %{a.atr_pct or '-'} | Chandelier Stop: {_fmt_price(a.chandelier_stop)})",
            "",
            "🐋 Türev & Akıllı Para (3-Borsa):",
            f"• Funding Konsensüsü ({a.funding_sources} borsa): {f'{a.funding_pct:+.4f}%/8s' if a.funding_pct is not None else 'Vadeli yok'} | Basis: {f'{a.perp_basis_pct:+.3f}%' if a.perp_basis_pct is not None else '-'}",
            f"• Open Interest: {_fmt_usd_compact(a.oi_usd)} (7g: {_fmt_pct(a.oi_change_7d_pct)}) → {a.oi_regime}",
            f"• Balina(Top20) L/S: {a.top_trader_ls_ratio or '-'} | Bireysel L/S: {a.retail_ls_ratio or '-'} | Ayrışma: {a.whale_vs_retail_ratio or '-'}x",
            f"• Agresif Taker Alım/Satım: {a.taker_buy_sell_ratio or '-'}",
        ]
        if macro:
            lines.append(
                f"• Makro: BTC Rejim={btc_regime} | F&G={macro.fear_greed_value or '-'}/100 | BTC.D={f'%{macro.btc_dominance_pct:.1f}' if macro.btc_dominance_pct else '-'} | Stablecoin 30g={_fmt_pct(macro.stablecoin_change_30d_pct)}"
            )
        if a.held_quantity > 0:
            lines.append(
                f"\n💼 Portföyünüzde: {a.held_quantity:g} {a.symbol} | Ort. Maliyet: {_fmt_price(a.held_avg_cost)} | K/Z: {_fmt_pct(a.held_pnl_pct)} | Ağırlık: %{a.held_weight_pct:.1f}"
            )
        if a.anomaly_tags:
            lines.append(f"🏷️ Etiketler: {' · '.join(a.anomaly_tags)}")
        if a.veto_reasons:
            lines.append(f"🛡️ Aktif Veto: {'; '.join(a.veto_reasons)}")
        lines.append(f"📡 Radar yorumu (5 sütun): {a.rationale}")
        lines.append(DECISION_NOTE)
        return "\n".join(lines)


def intraday_changes(record: CryptoScanReport, current: CryptoScanReport) -> List[Tuple[str, str]]:
    """What changed since the closing scan, as (alert key, Telegram line).

    BTC/ETH: the 5-SMA target today's candle would give if it closed at the live price, when it
    differs from the target of record. Other coins you hold: the live price under the radar's
    trailing stop (risk information, not a decision). Radar coins never raise a buy alert.
    """
    before = {a.symbol: a for a in record.assets}
    out: List[Tuple[str, str]] = []
    for a in current.assets:
        prev = before.get(a.symbol)
        if a.symbol in TREND_RULE_ASSETS:
            target = prev.trend_target_pct if prev and prev.trend_target_pct is not None else a.trend_target_pct
            live = a.trend_live_target_pct
            if target is not None and live is not None and live != target:
                code = rule_code(target / 100, live / 100, a.held_quantity > 0)
                out.append(
                    (
                        f"TREND:{a.symbol}:{live}",
                        f"• {a.symbol}: hedef %{target} → %{live} ({_signal_emoji(code)}) | {_fmt_price(a.price)}",
                    )
                )
        elif (
            a.held_quantity > 0
            and a.chandelier_stop
            and a.price < a.chandelier_stop
            and not (prev and prev.chandelier_stop and prev.price < prev.chandelier_stop)
        ):
            out.append(
                (f"STOP:{a.symbol}", f"• {a.symbol}: {_fmt_price(a.price)} < stop {_fmt_price(a.chandelier_stop)}")
            )
    return out


def format_intraday_alert(changes: List[Tuple[str, str]], scanned_at: str) -> str:
    trend = [line for key, line in changes if key.startswith("TREND:")]
    stops = [line for key, line in changes if key.startswith("STOP:")]
    lines = [f"⏱ Gün içi kripto kontrolü ({scanned_at})"]
    if trend:
        lines += ["\n🧭 Gün bu fiyatla kapanırsa 5-SMA hedefi değişir:", *trend]
    if stops:
        lines += ["\n⚠️ Elinizdeki coin'lerde fiyat stop'un altında (radar, karar değil):", *stops]
    lines.append(
        "\nGün içi fiyatla hesaplandı; karar 00:00 UTC (TR 03:00) kapanışında kesinleşir. Günün kararları: /kripto"
    )
    lines.append(DECISION_NOTE)
    return "\n".join(lines)
