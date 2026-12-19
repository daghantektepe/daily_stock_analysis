# -*- coding: utf-8 -*-
"""Strategy Research v7 lab: crypto signal methods, the coin universe and the TUT question.

PRE-REGISTRATION — frozen on 2026-12-19, before the first run. Changing any constant
below after seeing results is a new trial: extend ``V7_TRIAL_IDS`` (DSR count).

Data
  Binance spot USDT pairs, daily UTC bars, delisted pairs (status BREAK) included, so the
  universe is not survivorship-filtered. A series is split where trading stopped for more
  than 7 days or the close jumped more than x5 in a day (relisting / redenomination); the
  pieces count as separate listings. Weights are decided and traded at the daily close and
  earn the next day's return. Uninvested cash earns BIL (T-bills); the CAGR with idle USDT
  (0%) is reported too. Costs: 10 bps per side (Binance spot taker), stressed at 25 and
  50 bps. Evaluation 2019-01-01 → latest bar; eras 2019–21, 2022, 2023–24, 2025–26.

Universe (Zarattini, Pagani & Barbon 2025)
  Monthly: on Binance for ≥ 365 days, 30-day median quote volume ≥ $2M, stablecoins / fiat /
  wrapped / leveraged tokens excluded, ranked by 30-day median quote volume, top N
  (N = 10, 20), equal weights across the coins chosen.

Signals (parameters come from the cited source or the live rule; nothing is fitted)
  MA5       live rule: share of SMA(50, 100, 150, 200, 250) the close is above.
  DON9      Donchian ensemble, lookbacks 5…360 days: enter on a close above the prior L-day
            high; trailing stop = max(previous stop, channel midpoint); exit on a close
            below it. Between the two levels a position is kept (TUT) or not opened (İZLE).
  DON9_2S   its twin without that zone: long whenever the close is above the midpoint.
  SMA200_h  enter above SMA200·(1+h), exit below SMA200·(1−h); h = 0 is the 2-state twin.
  RSI2      Connors mean reversion (a high hit-rate contrast): buy RSI(2) < 10 above SMA200,
            sell when the close is above SMA(5).
  LIVE      the live 5-pillar engine (``score_crypto_asset``) replayed daily on the inputs
            that have free history (OHLCV); derivatives, on-chain and sentiment stay at the
            engine's neutral defaults. Not held: buy on AL. Held: SAT exits, AZALT halves,
            EKLE restores the full weight, TUT keeps.
  LIVE_2S   its twin without TUT: long only while the raw signal is AL.
  _VT       exposure × min(1, 25% / 90-day realised vol). Spot only, no leverage.
  BTCGATE   altcoins are held only while BTC's own DON9 exposure is ≥ 50%.
  Trades happen when the signal or the coin set changes; otherwise only when a weight has
  drifted more than 20% from its target.

Hypotheses and decision rules
  H1 method    BE_DON9_VT (BTC+ETH) passes all five gates.
  H2 TUT       in ≥ 4 of the 6 pairs the 3-state rule beats its 2-state twin by ≥ +0.05
               excess Sharpe at 25 bps, and no pair trails by more than 0.05 at 10 bps.
  H3 universe  Top-10 / Top-20 DON9_VT beat BE_DON9_VT by ≥ +0.05 at 25 bps and pass.
  H4 hit rate  per-trade hit rate, payoff and expectancy are reported (no gate).
  H5 live      (a) month-start AL labels beat SAT + UZAK_DUR on 30-day forward return in
               excess of the universe mean, Fama–MacBeth t ≥ 2 (weak) or ≥ 3 (strong,
               Harvey–Liu–Zhu 2016); (b) T20_LIVE_TUT is gated like the rest; its weights
               are hand-set, so G4 cannot be tested and it cannot be promoted.

Gates
  G1 eras     excess CAGR over BIL > 0 in ≥ 3 of 4 eras.
  G2 costs    excess Sharpe ≥ 0.35 at 10 bps and ≥ 0.20 at 25 bps.
  G3 crisis   max drawdown ≥ −40% and 2022 return above same-universe buy & hold.
  G4 plateau  ≥ 75% of parameter neighbours keep excess Sharpe ≥ 0.35 at 10 bps.
  G5 value    excess Sharpe at 25 bps ≥ live MA5 on BTC+ETH + 0.05.
"""

from __future__ import annotations

import json
import logging
import math
import pickle
import time
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd
import requests

from data_provider.crypto_intelligence_fetcher import _EXCLUDED_BASE_ASSETS
from src.quant.data_loader import DEFAULT_CACHE_DIR, load_universe_closes
from src.quant.stats import compute_cross_sectional_sr_variance, compute_performance_metrics

logger = logging.getLogger(__name__)

BINANCE_DATA_URL = "https://data-api.binance.vision"
DEFAULT_V7_PRICE_CACHE = DEFAULT_CACHE_DIR / "crypto_v7_daily.pkl"
DEFAULT_RESEARCH_V7_JSON = DEFAULT_CACHE_DIR / "research_v7_latest.json"
DEFAULT_RESEARCH_V7_REPORT = Path("docs") / "STRATEGY_RESEARCH_V7_REPORT.md"

FETCH_START_MS = 1_483_228_800_000  # 2017-01-01 UTC
EVAL_START = "2019-01-01"
ERAS: Tuple[Tuple[str, str, str], ...] = (
    ("2019–2021", "2019-01-01", "2021-12-31"),
    ("2022", "2022-01-01", "2022-12-31"),
    ("2023–2024", "2023-01-01", "2024-12-31"),
    ("2025–2026", "2025-01-01", "2026-12-31"),
)
DAYS_PER_YEAR = 365
COSTS = (0.0010, 0.0025, 0.0050)

MA5_WINDOWS = (50, 100, 150, 200, 250)
DONCHIAN_LOOKBACKS = (5, 10, 20, 30, 60, 90, 150, 250, 360)
VOL_TARGET = 0.25
VOL_LOOKBACK = 90
REBALANCE_BAND = 0.20
BTC_GATE_MIN_EXPOSURE = 0.5
WHIPSAW_MAX_DAYS = 7
LIVE_BARS = 265  # the live scanner fetches 265 daily bars
FORWARD_DAYS = 30

UNIVERSE_MIN_AGE_DAYS = 365
UNIVERSE_MIN_MEDIAN_QV = 2_000_000.0
UNIVERSE_QV_WINDOW = 30
CANDIDATE_MONTHLY_RANK = 60
SEGMENT_MAX_GAP_DAYS = 7
SEGMENT_MAX_JUMP = 5.0

# Historical stablecoins / fiat / wrapped tokens the live scanner's list does not name.
EXCLUDED_BASES = frozenset(
    set(_EXCLUDED_BASE_ASSETS) | {"PAX", "USDS", "USDSB", "UST", "BETH", "BKRW", "BIDR", "IDRT", "BVND"}
)

PRIOR_TRIALS = 34  # 25 tournament + 3 v3 + 2 v4 + 2 v5 + 2 v6
V7_TRIAL_IDS = (
    "BE_DON9_VT",
    "BE_DON9_2S_VT",
    "BE_SMA200_H0",
    "BE_SMA200_H1",
    "BE_SMA200_H25",
    "BE_SMA200_H5",
    "BE_RSI2",
    "T10_DON9_VT",
    "T20_DON9_VT",
    "T20_DON9_2S_VT",
    "T20_DON9_VT_BTCGATE",
    "T20_LIVE_TUT",
    "T20_LIVE_2S",
)
N_TRIALS = PRIOR_TRIALS + len(V7_TRIAL_IDS)

MIN_SHARPE_EDGE = 0.05
GATE_MIN_EXSH_10 = 0.35
GATE_MIN_EXSH_25 = 0.20
GATE_MAX_DRAWDOWN = -40.0
GATE_PLATEAU_SHARE = 0.75
FM_T_WEAK, FM_T_STRONG = 2.0, 3.0

TUT_PAIRS: Tuple[Tuple[str, str], ...] = (
    ("BE_DON9_VT", "BE_DON9_2S_VT"),
    ("T20_DON9_VT", "T20_DON9_2S_VT"),
    ("BE_SMA200_H1", "BE_SMA200_H0"),
    ("BE_SMA200_H25", "BE_SMA200_H0"),
    ("BE_SMA200_H5", "BE_SMA200_H0"),
    ("T20_LIVE_TUT", "T20_LIVE_2S"),
)
TUT_MIN_WINS = 4
UNIVERSE_CHALLENGERS = ("T10_DON9_VT", "T20_DON9_VT", "T20_DON9_VT_BTCGATE")


@dataclass(frozen=True)
class StrategySpec:
    strategy_id: str
    label: str
    universe: str  # BTC+ETH | TOP10 | TOP20
    signal: str  # BH | MA5 | DON9 | DON9_2S | SMA | RSI2 | LIVE | LIVE_2S
    vol_target: Optional[float] = None
    band: float = 0.0
    sma_window: int = 200
    lookback_scale: float = 1.0
    btc_gate: bool = False
    rsi_entry: float = 10.0
    rsi_exit_sma: int = 5
    is_benchmark: bool = False
    is_control: bool = False


SPECS: Tuple[StrategySpec, ...] = (
    StrategySpec("BE_BH", "Al-tut BTC+ETH (50/50)", "BTC+ETH", "BH", is_benchmark=True),
    StrategySpec("T20_BH", "Al-tut Top-20 (eşit ağırlık, aylık)", "TOP20", "BH", is_benchmark=True),
    StrategySpec("BE_MA5", "Canlı kural: 5-SMA (BTC+ETH)", "BTC+ETH", "MA5", is_control=True),
    StrategySpec("BE_DON9_VT", "Donchian-9 + vol hedefi (BTC+ETH)", "BTC+ETH", "DON9", vol_target=VOL_TARGET),
    StrategySpec("BE_DON9_2S_VT", "Donchian-9 TUT'suz ikiz (BTC+ETH)", "BTC+ETH", "DON9_2S", vol_target=VOL_TARGET),
    StrategySpec("BE_SMA200_H0", "SMA200 bant %0 (TUT'suz)", "BTC+ETH", "SMA", band=0.0),
    StrategySpec("BE_SMA200_H1", "SMA200 bant %1", "BTC+ETH", "SMA", band=0.01),
    StrategySpec("BE_SMA200_H25", "SMA200 bant %2,5", "BTC+ETH", "SMA", band=0.025),
    StrategySpec("BE_SMA200_H5", "SMA200 bant %5", "BTC+ETH", "SMA", band=0.05),
    StrategySpec("BE_RSI2", "RSI(2) ortalamaya dönüş (BTC+ETH)", "BTC+ETH", "RSI2"),
    StrategySpec("T10_DON9_VT", "Donchian-9 + vol hedefi (Top-10)", "TOP10", "DON9", vol_target=VOL_TARGET),
    StrategySpec("T20_DON9_VT", "Donchian-9 + vol hedefi (Top-20)", "TOP20", "DON9", vol_target=VOL_TARGET),
    StrategySpec("T20_DON9_2S_VT", "Donchian-9 TUT'suz ikiz (Top-20)", "TOP20", "DON9_2S", vol_target=VOL_TARGET),
    StrategySpec(
        "T20_DON9_VT_BTCGATE", "Donchian-9 + vol hedefi + BTC kapısı (Top-20)", "TOP20", "DON9",
        vol_target=VOL_TARGET, btc_gate=True,
    ),
    StrategySpec("T20_LIVE_TUT", "Canlı 5 sütunlu motor, TUT'lu (Top-20)", "TOP20", "LIVE"),
    StrategySpec("T20_LIVE_2S", "Canlı motor TUT'suz ikiz: yalnız AL iken (Top-20)", "TOP20", "LIVE_2S"),
)


# ----------------------------------------------------------------------------
# Data: Binance public market data (unsigned GETs only)
# ----------------------------------------------------------------------------
def _get_json(path: str, params: Dict[str, Any]) -> Any:
    for attempt in range(6):
        try:
            resp = requests.get(BINANCE_DATA_URL + path, params=params, timeout=30)
        except requests.RequestException:
            if attempt == 5:
                raise
            time.sleep(2**attempt)
            continue
        if resp.status_code in (418, 429) or resp.status_code >= 500:
            time.sleep(float(resp.headers.get("Retry-After") or 2**attempt))
            continue
        resp.raise_for_status()
        return resp.json()
    raise RuntimeError(f"Binance isteği tekrar tekrar başarısız: {path} {params}")


def list_usdt_pairs() -> Dict[str, Dict[str, str]]:
    """Every USDT spot pair Binance still describes, delisted ones (BREAK) included."""
    symbols = [s for s in _get_json("/api/v3/exchangeInfo", {}).get("symbols", []) if s.get("quoteAsset") == "USDT"]
    bases = {str(s.get("baseAsset") or "").upper() for s in symbols}

    def leveraged(base: str) -> bool:  # BTCUP, ETHBEAR… but not SYRUP or JUP
        return any(base.endswith(suf) and base[: -len(suf)] in bases for suf in ("UP", "DOWN", "BULL", "BEAR"))

    out: Dict[str, Dict[str, str]] = {}
    for sym in symbols:
        base = str(sym.get("baseAsset") or "").upper()
        if base and base not in EXCLUDED_BASES and not leveraged(base):
            out[base] = {"symbol": sym["symbol"], "status": str(sym.get("status") or "")}
    return out


def _klines(symbol: str, interval: str, start_ms: int = FETCH_START_MS) -> List[list]:
    rows: List[list] = []
    while True:
        batch = _get_json(
            "/api/v3/klines", {"symbol": symbol, "interval": interval, "startTime": start_ms, "limit": 1000}
        )
        if not batch:
            break
        rows.extend(batch)
        if len(batch) < 1000:
            break
        start_ms = int(batch[-1][0]) + 1
    return rows


def _klines_frame(rows: Sequence[list]) -> pd.DataFrame:
    now_ms = time.time() * 1000.0
    closed = [r for r in rows if float(r[6]) < now_ms]  # drop the bar still forming
    cols = ["open", "high", "low", "close", "volume", "quote_volume"]
    if not closed:
        return pd.DataFrame(columns=cols, dtype=float)
    raw = pd.DataFrame([[r[0], r[1], r[2], r[3], r[4], r[5], r[7]] for r in closed], columns=["t", *cols])
    frame = raw[cols].apply(pd.to_numeric, errors="coerce")
    frame.index = pd.DatetimeIndex(pd.to_datetime(raw["t"].astype("int64"), unit="ms")).normalize()
    frame = frame[~frame.index.duplicated(keep="last")].sort_index()
    return frame[frame["close"] > 0]


def split_listing_segments(
    df: pd.DataFrame,
    *,
    max_gap_days: int = SEGMENT_MAX_GAP_DAYS,
    max_jump: float = SEGMENT_MAX_JUMP,
    min_bars: int = 30,
) -> List[pd.DataFrame]:
    """Split a price series where trading stopped or the asset was relisted/redenominated."""
    if df.empty:
        return []
    gaps = df.index.to_series().diff().dt.days.fillna(1).to_numpy() > max_gap_days
    close = df["close"].to_numpy(dtype=float)
    jumps = np.r_[False, close[1:] / close[:-1] > max_jump]
    seg_id = np.cumsum(gaps | jumps)
    return [seg for _, seg in df.groupby(seg_id) if len(seg) >= min_bars]


def load_crypto_v7_prices(
    *, force_refresh: bool = False, cache_path: Path = DEFAULT_V7_PRICE_CACHE
) -> Tuple[Dict[str, pd.DataFrame], Dict[str, Any]]:
    """Daily OHLCV for every pair that ever ranked in the monthly top 60 by quote volume.

    The newest listing of a base keeps its name (``LUNA``); older ones become ``LUNA#1``…
    """
    if cache_path.exists() and not force_refresh:
        with cache_path.open("rb") as fh:
            payload = pickle.load(fh)
        return payload["assets"], payload["meta"]

    pairs = list_usdt_pairs()
    logger.info("[v7] %d USDT çifti (kaldırılmışlar dahil) aylık hacim için taranıyor", len(pairs))
    monthly: Dict[str, pd.Series] = {}
    for i, (base, rec) in enumerate(pairs.items(), 1):
        frame = _klines_frame(_klines(rec["symbol"], "1M"))
        if not frame.empty:
            monthly[base] = frame["quote_volume"]
        if i % 100 == 0:
            logger.info("[v7] aylık tarama %d/%d", i, len(pairs))
    ranks = pd.DataFrame(monthly).rank(axis=1, ascending=False)
    candidates = sorted(set(ranks.columns[(ranks <= CANDIDATE_MONTHLY_RANK).any()]) | {"BTC", "ETH"})
    logger.info("[v7] %d aday için günlük veri indiriliyor", len(candidates))

    assets: Dict[str, pd.DataFrame] = {}
    for i, base in enumerate(candidates, 1):
        segs = split_listing_segments(_klines_frame(_klines(pairs[base]["symbol"], "1d")))
        names = [f"{base}#{k + 1}" for k in range(len(segs) - 1)] + [base]
        assets.update(zip(names, segs))
        if i % 25 == 0:
            logger.info("[v7] günlük veri %d/%d", i, len(candidates))

    meta = {
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "pairs_scanned": len(pairs),
        "pairs_not_trading": sum(1 for rec in pairs.values() if rec["status"] != "TRADING"),
        "candidates": candidates,
        "status": {base: pairs[base]["status"] for base in candidates},
    }
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    with cache_path.open("wb") as fh:
        pickle.dump({"assets": assets, "meta": meta}, fh)
    return assets, meta


def build_panels(assets: Dict[str, pd.DataFrame]) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """Daily close / quote-volume panels; NaN outside an asset's life, short outages filled."""
    closes = pd.DataFrame({k: v["close"] for k, v in assets.items()}).sort_index()
    qv = pd.DataFrame({k: v["quote_volume"] for k, v in assets.items()}).sort_index()
    full = pd.date_range(closes.index.min(), closes.index.max(), freq="D")
    closes, qv = closes.reindex(full), qv.reindex(full)
    for col in closes.columns:
        first, last = closes[col].first_valid_index(), closes[col].last_valid_index()
        closes.loc[first:last, col] = closes.loc[first:last, col].ffill()
    return closes, qv


def bil_daily_returns(index: pd.DatetimeIndex, *, force_refresh: bool = False) -> pd.Series:
    bil = load_universe_closes("us_etf", ["BIL"], start_date="2017-01-01", force_refresh=force_refresh)["BIL"].dropna()
    full = pd.date_range(min(index.min(), bil.index.min()), max(index.max(), bil.index.max()), freq="D")
    daily = bil.reindex(full).ffill()
    return (daily / daily.shift(1) - 1.0).fillna(0.0).reindex(index).fillna(0.0)


# ----------------------------------------------------------------------------
# Universe
# ----------------------------------------------------------------------------
def select_monthly_universe(
    closes: pd.DataFrame,
    qv: pd.DataFrame,
    n: int,
    *,
    start: str = EVAL_START,
    min_age_days: int = UNIVERSE_MIN_AGE_DAYS,
    min_median_qv: float = UNIVERSE_MIN_MEDIAN_QV,
    window: int = UNIVERSE_QV_WINDOW,
) -> pd.DataFrame:
    """Equal weights for the top-n coins by 30-day median quote volume, chosen each month
    with data up to the previous day; weights go to 0 once a coin stops trading."""
    first_seen = closes.apply(lambda s: s.first_valid_index())
    weights = pd.DataFrame(0.0, index=closes.index, columns=closes.columns)
    months = pd.date_range(pd.Timestamp(start).to_period("M").to_timestamp(), closes.index.max(), freq="MS")
    for m in months:
        med = qv.loc[m - pd.Timedelta(days=window) : m - pd.Timedelta(days=1)].median()
        alive = closes.loc[m - pd.Timedelta(days=3) : m - pd.Timedelta(days=1)].notna().any()
        old_enough = first_seen <= m - pd.Timedelta(days=min_age_days)
        eligible = med[alive & old_enough & (med >= min_median_qv)]
        chosen = list(eligible.sort_values(ascending=False).index[:n])
        if chosen:
            weights.loc[m : m + pd.offsets.MonthEnd(0), chosen] = 1.0 / len(chosen)
    return weights.where(closes.notna(), 0.0)


# ----------------------------------------------------------------------------
# Signals (decided on the close of day t with data up to t)
# ----------------------------------------------------------------------------
def donchian_position(close: pd.Series, lookback: int, *, three_state: bool = True) -> pd.Series:
    prior = close.shift(1)
    hi = prior.rolling(lookback, min_periods=lookback).max().to_numpy()
    lo = prior.rolling(lookback, min_periods=lookback).min().to_numpy()
    mid = (hi + lo) / 2.0
    c = close.to_numpy(dtype=float)
    pos = np.zeros(len(c))
    in_pos, stop = False, math.nan
    for t in range(len(c)):
        if math.isnan(c[t]) or math.isnan(mid[t]):
            in_pos, stop = False, math.nan
            continue
        if not three_state:
            pos[t] = 1.0 if c[t] > mid[t] else 0.0
            continue
        if in_pos:
            stop = max(stop, mid[t])
            if c[t] < stop:
                in_pos = False
        elif c[t] > hi[t]:
            in_pos, stop = True, mid[t]
        pos[t] = 1.0 if in_pos else 0.0
    return pd.Series(pos, index=close.index)


def sma_band_position(close: pd.Series, window: int = 200, band: float = 0.0) -> pd.Series:
    sma = close.rolling(window, min_periods=window).mean().to_numpy()
    c = close.to_numpy(dtype=float)
    pos = np.zeros(len(c))
    in_pos = False
    for t in range(len(c)):
        if math.isnan(c[t]) or math.isnan(sma[t]):
            in_pos = False
            continue
        if in_pos and c[t] < sma[t] * (1.0 - band):
            in_pos = False
        elif not in_pos and c[t] > sma[t] * (1.0 + band):
            in_pos = True
        pos[t] = 1.0 if in_pos else 0.0
    return pd.Series(pos, index=close.index)


def rsi(close: pd.Series, n: int = 2) -> pd.Series:
    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1.0 / n, adjust=False, min_periods=n).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1.0 / n, adjust=False, min_periods=n).mean()
    return 100.0 - 100.0 / (1.0 + gain / loss.replace(0.0, np.nan))


def rsi2_position(close: pd.Series, *, entry: float = 10.0, exit_sma: int = 5, trend_sma: int = 200) -> pd.Series:
    r = rsi(close, 2).to_numpy()
    trend = close.rolling(trend_sma, min_periods=trend_sma).mean().to_numpy()
    exit_ma = close.rolling(exit_sma, min_periods=exit_sma).mean().to_numpy()
    c = close.to_numpy(dtype=float)
    pos = np.zeros(len(c))
    in_pos = False
    for t in range(len(c)):
        if in_pos and c[t] > exit_ma[t]:
            in_pos = False
        elif not in_pos and r[t] < entry and c[t] > trend[t]:  # NaN compares False
            in_pos = True
        pos[t] = 1.0 if in_pos else 0.0
    return pd.Series(pos, index=close.index)


def vol_scale(close: pd.Series, target: float = VOL_TARGET, lookback: int = VOL_LOOKBACK) -> pd.Series:
    sigma = np.log(close).diff().rolling(lookback, min_periods=lookback // 2).std() * math.sqrt(DAYS_PER_YEAR)
    return (target / sigma).clip(upper=1.0).fillna(0.0)


def binary_members(spec: StrategySpec, close: pd.Series) -> Dict[str, pd.Series]:
    """The 0/1 position series a spec averages (one per ensemble member)."""
    if spec.signal in ("DON9", "DON9_2S"):
        looks = sorted({max(2, int(round(lb * spec.lookback_scale))) for lb in DONCHIAN_LOOKBACKS})
        return {f"L{lb}": donchian_position(close, lb, three_state=spec.signal == "DON9") for lb in looks}
    if spec.signal == "SMA":
        return {"SMA": sma_band_position(close, spec.sma_window, spec.band)}
    if spec.signal == "RSI2":
        return {"RSI2": rsi2_position(close, entry=spec.rsi_entry, exit_sma=spec.rsi_exit_sma)}
    if spec.signal == "MA5":
        return {f"SMA{w}": (close > close.rolling(w, min_periods=w).mean()).astype(float) for w in MA5_WINDOWS}
    return {"BH": close.notna().astype(float)}


def action_label(prev_exposure: float, exposure: float) -> str:
    """Proposed engine wording: the same no-trade zone reads TUT when held, İZLE when not."""
    from src.services.crypto_trend_strategy import action_code

    code = action_code(prev_exposure, exposure)
    return "İZLE" if code == "IZLE" else code


# ----------------------------------------------------------------------------
# Live 5-pillar engine replay (price-only inputs)
# ----------------------------------------------------------------------------
def live_engine_panel(
    assets: Dict[str, pd.DataFrame], weights: pd.DataFrame, days: pd.DatetimeIndex
) -> pd.DataFrame:
    """Raw signal, held-position decision and score of ``score_crypto_asset`` for every coin
    in the universe on every day, using only the last ``LIVE_BARS`` daily bars."""
    from data_provider.crypto_intelligence_fetcher import CryptoMacroSnapshot, CryptoTickerSnapshot
    from src.services.crypto_signal_service import CryptoSignalService, score_crypto_asset

    macro = CryptoMacroSnapshot(fetched_at="v7-replay")
    btc = assets["BTC"]
    rows: List[Tuple[pd.Timestamp, str, str, str, int]] = []
    for i, day in enumerate(days):
        members = weights.columns[weights.loc[day].to_numpy() > 0]
        if len(members) == 0:
            continue
        regime, _, _, btc_ret30 = CryptoSignalService._determine_btc_regime(btc.loc[:day].tail(LIVE_BARS))
        for asset in members:
            df = assets[asset].loc[:day].tail(LIVE_BARS)
            if len(df) < 15 or df.index[-1] != day:
                continue  # no bar today: the state carries over
            last, prev = float(df["close"].iloc[-1]), float(df["close"].iloc[-2])
            base = asset.split("#")[0]
            ticker = CryptoTickerSnapshot(
                base=base,
                pair=f"{base}USDT",
                price=last,
                change_24h_pct=(last / prev - 1.0) * 100.0,
                quote_volume_24h_usd=float(df["quote_volume"].iloc[-1]),
            )
            res = score_crypto_asset(
                ticker=ticker, ohlcv_df=df, btc_ret_30d=btc_ret30, btc_regime=regime,
                derivatives=None, macro=macro, held_quantity=1.0,
            )
            rows.append((day, asset, res.raw_signal, res.decision_code, int(res.total_score)))
        if i % 365 == 0:
            logger.info("[v7] canlı motor yeniden oynatma %s", day.date())
    return pd.DataFrame(rows, columns=["day", "asset", "raw", "held", "score"])


def live_engine_states(panel: pd.DataFrame, weights: pd.DataFrame, *, with_tut: bool) -> pd.DataFrame:
    """Position (0, 0.5, 1) a user following the engine would hold after each close."""
    states = pd.DataFrame(0.0, index=weights.index, columns=weights.columns)
    for asset, grp in panel.groupby("asset"):
        g = grp.set_index("day").reindex(weights.index)
        raw, held = g["raw"].to_numpy(), g["held"].to_numpy()
        in_universe = weights[asset].to_numpy() > 0
        s, out = 0.0, np.zeros(len(weights))
        for t in range(len(weights)):
            if not in_universe[t]:
                s = 0.0
            elif isinstance(raw[t], str):
                if not with_tut or s == 0.0:
                    s = 1.0 if raw[t] == "AL" else 0.0
                elif held[t] == "SAT":
                    s = 0.0
                elif held[t] == "AZALT":
                    s = min(s, 0.5)
                elif held[t] == "EKLE":
                    s = 1.0
            out[t] = s
        states[asset] = out
    return states


# ----------------------------------------------------------------------------
# Portfolio simulation
# ----------------------------------------------------------------------------
def simulate(
    target: pd.DataFrame,
    state: pd.DataFrame,
    closes: pd.DataFrame,
    rf: pd.Series,
    *,
    band: float = REBALANCE_BAND,
    delay: int = 0,
) -> Tuple[pd.Series, pd.Series, pd.Series, pd.Series]:
    """Daily return, turnover, exposure and cash share.

    Day *t* earns the weights held after the close of *t−1* (cash earns ``rf``); trading
    happens at the close of *t*. A weight trades to target when its state changes,
    otherwise only when it has drifted more than ``band`` (relative) from target.
    """
    idx = target.index
    px = closes.reindex(index=idx, columns=target.columns)
    rets = (px / px.shift(1) - 1.0).fillna(0.0).to_numpy()
    cash_rf = rf.reindex(idx).fillna(0.0).to_numpy()
    tgt = target.fillna(0.0).to_numpy()
    st = state.fillna(0.0).to_numpy()
    if delay:
        tgt = np.vstack([np.zeros((delay, tgt.shape[1])), tgt[:-delay]])
        st = np.vstack([np.zeros((delay, st.shape[1])), st[:-delay]])
    forced = np.vstack([np.ones((1, st.shape[1]), dtype=bool), np.diff(st, axis=0) != 0])
    w = np.zeros(tgt.shape[1])
    n = len(idx)
    gross, turn, expo, cash = np.zeros(n), np.zeros(n), np.zeros(n), np.zeros(n)
    for t in range(n):
        cash[t] = 1.0 - w.sum()
        port = float(w @ rets[t]) + cash[t] * cash_rf[t]
        gross[t] = port
        if port > -1.0:
            w = w * (1.0 + rets[t]) / (1.0 + port)
        drifted = np.abs(tgt[t] - w) > band * np.maximum(tgt[t], 1e-12)
        new_w = np.where(forced[t] | drifted, tgt[t], w)
        turn[t] = float(np.abs(new_w - w).sum())
        w = new_w
        expo[t] = float(w.sum())
    return pd.Series(gross, idx), pd.Series(turn, idx), pd.Series(expo, idx), pd.Series(cash, idx)


def equity_curve(returns: pd.Series, turnover: pd.Series, cost: float) -> pd.Series:
    return ((1.0 + returns) * (1.0 - cost * turnover)).cumprod()


@dataclass
class Backtest:
    spec: StrategySpec
    gross: pd.Series
    turnover: pd.Series
    exposure: pd.Series
    cash: pd.Series
    weights: pd.DataFrame
    members: Dict[str, Dict[str, pd.Series]]


class V7Lab:
    """Price panels plus caches, so plateau neighbours and twins stay cheap."""

    def __init__(self, assets: Dict[str, pd.DataFrame], closes: pd.DataFrame, qv: pd.DataFrame, rf: pd.Series):
        self.assets, self.closes, self.qv = assets, closes, qv
        self.eval_index = closes.index[closes.index >= pd.Timestamp(EVAL_START)]
        self.rf = rf.reindex(self.eval_index).fillna(0.0)
        self.live_panel: Optional[pd.DataFrame] = None
        self._weights: Dict[str, pd.DataFrame] = {}
        self._members: Dict[Tuple[Any, ...], Dict[str, pd.Series]] = {}
        self._vol: Dict[Tuple[str, float], pd.Series] = {}
        self._live: Dict[bool, pd.DataFrame] = {}

    def weights(self, universe: str) -> pd.DataFrame:
        if universe not in self._weights:
            if universe == "BTC+ETH":
                frame = pd.DataFrame(0.0, index=self.closes.index, columns=self.closes.columns)
                frame[["BTC", "ETH"]] = 0.5
                frame = frame.where(self.closes.notna(), 0.0)
            else:
                frame = select_monthly_universe(self.closes, self.qv, int(universe.replace("TOP", "")))
            self._weights[universe] = frame
        return self._weights[universe]

    def members(self, spec: StrategySpec, asset: str) -> Dict[str, pd.Series]:
        key = (spec.signal, spec.band, spec.sma_window, spec.lookback_scale, spec.rsi_entry, spec.rsi_exit_sma, asset)
        if key not in self._members:
            self._members[key] = binary_members(spec, self.closes[asset].dropna())
        return self._members[key]

    def exposure_of(self, spec: StrategySpec, asset: str) -> pd.Series:
        m = self.members(spec, asset)
        return (sum(m.values()) / len(m)).reindex(self.eval_index).fillna(0.0)

    def vol(self, asset: str, target: float) -> pd.Series:
        if (asset, target) not in self._vol:
            scale = vol_scale(self.closes[asset].dropna(), target)
            self._vol[(asset, target)] = scale.reindex(self.eval_index).fillna(0.0)
        return self._vol[(asset, target)]

    def live_states(self, with_tut: bool) -> pd.DataFrame:
        if with_tut not in self._live:
            if self.live_panel is None:
                raise RuntimeError("live_panel hesaplanmadan LIVE stratejisi çalıştırılamaz")
            weights = self.weights("TOP20").loc[self.eval_index]
            self._live[with_tut] = live_engine_states(self.live_panel, weights, with_tut=with_tut)
        return self._live[with_tut]

    def run(self, spec: StrategySpec, *, delay: int = 0) -> Backtest:
        weights = self.weights(spec.universe).loc[self.eval_index]
        assets = [a for a in weights.columns if (weights[a] > 0).any()]
        state = pd.DataFrame(0.0, index=self.eval_index, columns=assets)
        expo = state.copy()
        members: Dict[str, Dict[str, pd.Series]] = {}
        gate = None
        if spec.btc_gate:
            gate = (self.exposure_of(replace(spec, signal="DON9"), "BTC") >= BTC_GATE_MIN_EXPOSURE).astype(float)
        live = self.live_states(spec.signal == "LIVE") if spec.signal.startswith("LIVE") else None
        for asset in assets:
            if live is not None:
                s = live[asset]
                members[asset] = {"LIVE": s}
            else:
                members[asset] = self.members(spec, asset)
                s = self.exposure_of(spec, asset)
            if gate is not None and asset != "BTC":
                s = s * gate
            state[asset] = s
            expo[asset] = s * self.vol(asset, spec.vol_target) if spec.vol_target else s
        gross, turn, exposure, cash = simulate(
            weights[assets] * expo, weights[assets] * state, self.closes, self.rf, delay=delay
        )
        return Backtest(spec, gross, turn, exposure, cash, weights[assets], members)


# ----------------------------------------------------------------------------
# Evaluation
# ----------------------------------------------------------------------------
_METRIC_KEYS = (
    "cagr_pct", "rf_cagr_pct", "excess_cagr_pct", "vol_pct", "sharpe", "excess_sharpe",
    "max_drawdown_pct", "calmar", "dsr_pct",
)


def _metrics(equity: pd.Series, rf: pd.Series, sr_var: Optional[float] = None) -> Dict[str, float]:
    m = compute_performance_metrics(
        equity, trading_days_per_year=DAYS_PER_YEAR, rf_returns=rf, n_trials=N_TRIALS, sr_variance=sr_var
    )
    return {k: getattr(m, k) for k in _METRIC_KEYS}


def trade_stats(bt: Backtest, closes: pd.DataFrame, cost: float) -> Dict[str, Any]:
    """Round trips of every member series while the coin is in the universe (before the
    vol scaling and the BTC gate), net of ``cost`` per side."""
    rets: List[float] = []
    holds: List[int] = []
    for asset, members in bt.members.items():
        px = closes[asset].reindex(bt.weights.index).ffill().to_numpy()
        in_universe = bt.weights[asset].to_numpy() > 0
        for series in members.values():
            live = (series.reindex(bt.weights.index).fillna(0.0).to_numpy() > 0) & in_universe
            entry = None
            for t in range(len(live)):
                if entry is None and live[t]:
                    entry = t
                elif entry is not None and not live[t]:
                    rets.append(px[t] / px[entry] - 1.0 - 2.0 * cost)
                    holds.append(t - entry)
                    entry = None
            if entry is not None:
                rets.append(px[-1] / px[entry] - 1.0 - 2.0 * cost)
                holds.append(len(live) - 1 - entry)
    if not rets:
        return {"n": 0}
    arr, hold = np.array(rets), np.array(holds)
    wins, losses = arr[arr > 0], arr[arr <= 0]
    return {
        "n": int(len(arr)),
        "hit_rate_pct": round(float((arr > 0).mean()) * 100.0, 1),
        "avg_win_pct": round(float(wins.mean()) * 100.0, 2) if len(wins) else 0.0,
        "avg_loss_pct": round(float(losses.mean()) * 100.0, 2) if len(losses) else 0.0,
        "payoff": round(float(wins.mean() / -losses.mean()), 2) if len(wins) and len(losses) and losses.mean() < 0 else None,
        "expectancy_pct": round(float(arr.mean()) * 100.0, 2),
        "median_hold_days": int(np.median(hold)),
        "whipsaw_pct": round(float(((hold <= WHIPSAW_MAX_DAYS) & (arr <= 0)).mean()) * 100.0, 1),
    }


def summarize(bt: Backtest, lab: V7Lab, sr_var: Optional[float]) -> Dict[str, Any]:
    rf = lab.rf
    out: Dict[str, Any] = {"strategy_id": bt.spec.strategy_id, "label": bt.spec.label}
    for cost in COSTS:
        out[f"bps{int(round(cost * 1e4))}"] = _metrics(equity_curve(bt.gross, bt.turnover, cost), rf, sr_var)
    eq = equity_curve(bt.gross, bt.turnover, COSTS[0])
    idle = equity_curve(bt.gross - bt.cash * rf, bt.turnover, COSTS[0])
    out["cagr_idle_usdt_pct"] = _metrics(idle, rf)["cagr_pct"]
    out["eras"] = {}
    for name, lo, hi in ERAS:
        piece = eq.loc[lo:hi]
        if len(piece) > 30:
            out["eras"][name] = _metrics(piece / piece.iloc[0], rf)
    y2022 = eq.loc["2021-12-31":"2022-12-31"]
    out["return_2022_pct"] = round((float(y2022.iloc[-1] / y2022.iloc[0]) - 1.0) * 100.0, 2) if len(y2022) > 1 else None
    out["annual_turnover"] = round(float(bt.turnover.mean()) * DAYS_PER_YEAR, 2)
    out["avg_exposure_pct"] = round(float(bt.exposure.mean()) * 100.0, 1)
    out["trades"] = trade_stats(bt, lab.closes, COSTS[0])
    return out


def evaluate_gates(
    summary: Dict[str, Any],
    *,
    benchmark_2022: Optional[float],
    control_exsh25: float,
    neighbours: Sequence[float],
) -> Dict[str, Any]:
    era_pos = sum(1 for m in summary["eras"].values() if m["excess_cagr_pct"] > 0)
    ex10, ex25 = summary["bps10"]["excess_sharpe"], summary["bps25"]["excess_sharpe"]
    mdd = summary["bps10"]["max_drawdown_pct"]
    r22 = summary.get("return_2022_pct")
    plateau_ok = [x >= GATE_MIN_EXSH_10 for x in neighbours]
    gates = {
        "G1_eras": {"pass": era_pos >= 3, "detail": f"{era_pos}/{len(summary['eras'])} dönemde BIL üstü"},
        "G2_costs": {
            "pass": ex10 >= GATE_MIN_EXSH_10 and ex25 >= GATE_MIN_EXSH_25,
            "detail": f"10 bps {ex10:+.2f} (≥{GATE_MIN_EXSH_10}), 25 bps {ex25:+.2f} (≥{GATE_MIN_EXSH_25})",
        },
        "G3_crisis": {
            "pass": mdd >= GATE_MAX_DRAWDOWN and r22 is not None and benchmark_2022 is not None and r22 > benchmark_2022,
            "detail": f"MaxDD {mdd:.1f}% (≥{GATE_MAX_DRAWDOWN:.0f}%), 2022 {r22}% vs al-tut {benchmark_2022}%",
        },
        "G4_plateau": {
            "pass": bool(plateau_ok) and sum(plateau_ok) / len(plateau_ok) >= GATE_PLATEAU_SHARE,
            "detail": f"{sum(plateau_ok)}/{len(plateau_ok)} komşu ≥{GATE_MIN_EXSH_10}" if plateau_ok
            else "test edilemez (elle seçilmiş ağırlıklar, komşu parametre yok)",
        },
        "G5_value": {
            "pass": ex25 >= control_exsh25 + MIN_SHARPE_EDGE,
            "detail": f"25 bps {ex25:+.2f} vs canlı 5-SMA {control_exsh25:+.2f} (+{MIN_SHARPE_EDGE} gerekli)",
        },
    }
    passed = sum(1 for g in gates.values() if g["pass"])
    return {"gates": gates, "passed": passed, "verdict": "PROMOTE_TO_FORWARD_PAPER" if passed == 5 else "REJECTED"}


def plateau_specs(spec: StrategySpec) -> List[StrategySpec]:
    if spec.signal in ("DON9", "DON9_2S"):
        return [
            replace(spec, lookback_scale=s, vol_target=v)
            for s in (0.75, 1.0, 1.25)
            for v in ((0.20, 0.25, 0.30) if spec.vol_target else (None,))
        ]
    if spec.signal == "SMA":
        bands = sorted({spec.band * f for f in (0.5, 1.0, 1.5)})
        return [replace(spec, sma_window=w, band=b) for w in (160, 200, 240) for b in bands]
    if spec.signal == "RSI2":
        return [replace(spec, rsi_entry=e, rsi_exit_sma=x) for e in (5.0, 10.0, 15.0) for x in (3, 5, 7)]
    return []


def _t_stat(arr: np.ndarray) -> Optional[float]:
    if len(arr) < 6 or float(arr.std(ddof=1)) <= 0:
        return None
    return round(float(arr.mean() / (arr.std(ddof=1) / math.sqrt(len(arr)))), 2)


def live_label_test(lab: V7Lab) -> Dict[str, Any]:
    """H5a: do month-start engine labels rank the next 30 days? Fama–MacBeth across months."""
    panel = lab.live_panel
    if panel is None or panel.empty:
        return {"n": 0}
    last_day = lab.closes.index.max()
    starts = panel.groupby(panel["day"].dt.to_period("M"))["day"].min()
    frame = panel[panel["day"].isin(starts.to_numpy())].copy()
    frame = frame[frame["day"] + pd.Timedelta(days=FORWARD_DAYS) <= last_day]
    don_spec = StrategySpec("DON9", "DON9", "TOP20", "DON9")
    fwd, don = [], []
    for day, asset in zip(frame["day"], frame["asset"]):
        path = lab.closes[asset].loc[day : day + pd.Timedelta(days=FORWARD_DAYS)].dropna()
        fwd.append(float(path.iloc[-1] / path.iloc[0] - 1.0))
        don.append(float(lab.exposure_of(don_spec, asset).get(day, 0.0)))
    frame["fwd"], frame["don9"] = fwd, don
    frame["excess"] = frame["fwd"] - frame.groupby("day")["fwd"].transform("mean")

    buckets = {}
    for label in ("AL", "IZLE", "UZAK_DUR", "SAT"):
        sub = frame[frame["raw"] == label]
        monthly = sub.groupby("day")["excess"].mean().to_numpy()
        buckets[label] = {
            "n": int(len(sub)),
            "months": int(len(monthly)),
            "mean_excess_30d_pct": round(float(monthly.mean()) * 100.0, 2) if len(monthly) else None,
            "t_stat": _t_stat(monthly),
            "up_share_pct": round(float((sub["fwd"] > 0).mean()) * 100.0, 1) if len(sub) else None,
        }

    def spread(hi_mask: pd.Series, lo_mask: pd.Series) -> Dict[str, Any]:
        diffs = []
        for _, grp in frame.groupby("day"):
            hi, lo = grp[hi_mask.loc[grp.index]]["excess"], grp[lo_mask.loc[grp.index]]["excess"]
            if len(hi) and len(lo):
                diffs.append(float(hi.mean() - lo.mean()))
        arr = np.array(diffs)
        t = _t_stat(arr)
        return {
            "months": int(len(arr)),
            "mean_spread_30d_pct": round(float(arr.mean()) * 100.0, 2) if len(arr) else None,
            "t_stat": t,
            "verdict": "GÜÇLÜ" if t is not None and t >= FM_T_STRONG else "ZAYIF" if t is not None and t >= FM_T_WEAK else "KANITLANMADI",
        }

    return {
        "n": int(len(frame)),
        "months": int(frame["day"].nunique()),
        "buckets": buckets,
        "al_minus_weak": spread(frame["raw"] == "AL", frame["raw"].isin(["SAT", "UZAK_DUR"])),
        "don9_hi_minus_lo": spread(frame["don9"] >= 0.5, frame["don9"] < 0.5),
        "daily_raw_share_pct": panel["raw"].value_counts(normalize=True).mul(100).round(1).to_dict(),
        "daily_held_decision_share_pct": panel["held"].value_counts(normalize=True).mul(100).round(1).to_dict(),
    }


def current_universe_snapshot(lab: V7Lab) -> List[Dict[str, Any]]:
    weights = lab.weights("TOP20")
    last_day = lab.eval_index.max()
    don_spec = StrategySpec("DON9", "DON9", "TOP20", "DON9")
    panel = lab.live_panel
    today_live = panel[panel["day"] == last_day].set_index("asset")["raw"] if panel is not None else pd.Series(dtype=str)
    out = []
    for asset in weights.columns[weights.loc[last_day].to_numpy() > 0]:
        exposure = lab.exposure_of(don_spec, asset)
        prev, now = float(exposure.iloc[-2]), float(exposure.iloc[-1])
        scale = float(lab.vol(asset, VOL_TARGET).iloc[-1])
        out.append(
            {
                "asset": asset,
                "median_qv_30d_musd": round(float(lab.qv[asset].loc[last_day - pd.Timedelta(days=29) : last_day].median()) / 1e6, 1),
                "don9_exposure_pct": round(now * 100.0),
                "vol_scale_pct": round(scale * 100.0),
                "target_weight_pct": round(float(weights.at[last_day, asset]) * now * scale * 100.0, 2),
                "label": action_label(prev, now),
                "live_engine_raw": str(today_live.get(asset, "—")),
            }
        )
    return sorted(out, key=lambda r: -r["median_qv_30d_musd"])


def universe_history(lab: V7Lab, meta: Dict[str, Any]) -> Dict[str, Any]:
    weights = lab.weights("TOP20").loc[lab.eval_index]
    monthly = weights.resample("MS").first()
    counts = (monthly > 0).sum(axis=1)
    months_in = (monthly > 0).sum().sort_values(ascending=False)
    ever = months_in[months_in > 0]
    status = meta.get("status") or {}
    gone = [a for a in ever.index if "#" in a or status.get(a, "TRADING") != "TRADING"]
    return {
        "distinct_assets": int(len(ever)),
        "months": int(len(monthly)),
        "coins_per_month": {"min": int(counts.min()), "median": int(counts.median()), "max": int(counts.max())},
        "first_full_month": str(counts[counts >= 20].index.min().date()) if (counts >= 20).any() else None,
        "most_persistent": {a: int(v) for a, v in ever.head(15).items()},
        "delisted_or_relisted": gone,
    }


# ----------------------------------------------------------------------------
# Orchestration
# ----------------------------------------------------------------------------
def run_crypto_research_v7(
    *,
    force_refresh: bool = False,
    run_plateau: bool = True,
    json_path: Path = DEFAULT_RESEARCH_V7_JSON,
    report_path: Optional[Path] = None,
) -> Dict[str, Any]:
    assets, meta = load_crypto_v7_prices(force_refresh=force_refresh)
    closes, qv = build_panels(assets)
    lab = V7Lab(assets, closes, qv, bil_daily_returns(closes.index, force_refresh=force_refresh))
    lab.live_panel = live_engine_panel(assets, lab.weights("TOP20"), lab.eval_index)

    runs = {spec.strategy_id: lab.run(spec) for spec in SPECS}
    trial_excess = [
        equity_curve(runs[sid].gross, runs[sid].turnover, COSTS[0]).pct_change().dropna() - lab.rf
        for sid in V7_TRIAL_IDS
    ]
    sr_var = compute_cross_sectional_sr_variance(trial_excess)
    results = {sid: summarize(bt, lab, sr_var) for sid, bt in runs.items()}

    control25 = results["BE_MA5"]["bps25"]["excess_sharpe"]
    bench_2022 = {"BTC+ETH": results["BE_BH"]["return_2022_pct"], "TOP20": results["T20_BH"]["return_2022_pct"]}
    bench_2022["TOP10"] = bench_2022["TOP20"]
    for spec in SPECS:
        if spec.is_benchmark or spec.is_control:
            continue
        neighbours = []
        if run_plateau:
            for nspec in plateau_specs(spec):
                nbt = lab.run(nspec)
                neighbours.append(_metrics(equity_curve(nbt.gross, nbt.turnover, COSTS[0]), lab.rf)["excess_sharpe"])
        results[spec.strategy_id]["gates"] = evaluate_gates(
            results[spec.strategy_id],
            benchmark_2022=bench_2022.get(spec.universe),
            control_exsh25=control25,
            neighbours=neighbours,
        )

    delay = {}
    for sid in ("BE_MA5", "BE_DON9_VT", "T20_DON9_VT", "T20_LIVE_TUT"):
        dbt = lab.run(runs[sid].spec, delay=1)
        delay[sid] = _metrics(equity_curve(dbt.gross, dbt.turnover, COSTS[0]), lab.rf)

    def edge(a: str, b: str, key: str) -> float:
        return round(results[a][key]["excess_sharpe"] - results[b][key]["excess_sharpe"], 2)

    tut_pairs = [
        {
            "three_state": a,
            "two_state": b,
            "edge_bps10": edge(a, b, "bps10"),
            "edge_bps25": edge(a, b, "bps25"),
            "edge_bps50": edge(a, b, "bps50"),
            "turnover_3s": results[a]["annual_turnover"],
            "turnover_2s": results[b]["annual_turnover"],
            "whipsaw_3s": results[a]["trades"].get("whipsaw_pct"),
            "whipsaw_2s": results[b]["trades"].get("whipsaw_pct"),
        }
        for a, b in TUT_PAIRS
    ]
    wins25 = sum(1 for p in tut_pairs if p["edge_bps25"] >= MIN_SHARPE_EDGE)
    worst10 = min(p["edge_bps10"] for p in tut_pairs)
    tut_verdict = "GEREKLİ" if wins25 >= TUT_MIN_WINS and worst10 >= -MIN_SHARPE_EDGE else "KANITLANMADI"

    universe_cmp = [
        {
            "strategy_id": sid,
            "edge_bps25_vs_btc_eth": edge(sid, "BE_DON9_VT", "bps25"),
            "verdict": results[sid]["gates"]["verdict"],
        }
        for sid in UNIVERSE_CHALLENGERS
    ]

    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "data_start": str(closes.index.min().date()),
        "data_end": str(closes.index.max().date()),
        "eval_start": EVAL_START,
        "cumulative_trials_n": N_TRIALS,
        "sr_variance": sr_var,
        "data_meta": {k: v for k, v in meta.items() if k != "status"},
        "assets_loaded": len(assets),
        "results": results,
        "tut_pairs": tut_pairs,
        "tut_wins_bps25": wins25,
        "tut_verdict": tut_verdict,
        "universe_vs_btc_eth": universe_cmp,
        "execution_delay_1d_bps10": delay,
        "live_label_test": live_label_test(lab),
        "latest_universe": current_universe_snapshot(lab),
        "universe_history": universe_history(lab, meta),
    }
    json_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    if report_path is not None:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(format_research_v7_markdown(payload), encoding="utf-8")
    return payload


# ----------------------------------------------------------------------------
# Report
# ----------------------------------------------------------------------------
# (source, claim, evidence, verdict, what we take) — reviewed 2026-12-19.
LITERATURE: Tuple[Tuple[str, str, str, str, str], ...] = (
    ("Liu & Tsyvinski 2021, *Review of Financial Studies* 34(6)", "Kripto getirilerinde zaman serisi momentumu var",
     "Hakemli, üst dergi", "SAĞLAM", "Trend takibinin temeli"),
    ("Liu, Tsyvinski & Wu 2022, *Journal of Finance* 77(2)", "Piyasa, büyüklük ve momentum faktörleri; momentum yalnız büyük coin'lerde anlamlı",
     "Hakemli, üst dergi", "SAĞLAM", "Evreni büyük ve likit coin'lerle sınırla"),
    ("Grobys & Sapkota 2019, *Economics Letters* 180", "143 coin'de kesitsel momentum (en çok yükseleni al) yok",
     "Hakemli", "SAĞLAM (uyarı)", "\"En çok yükselen coin\" sıralamasına güvenme"),
    ("Hudson & Urquhart 2021, *Annals of Operations Research* 297", "~15.000 teknik kural veri madenciliği düzeltmesinden sonra da anlamlı",
     "Hakemli", "SAĞLAM", "Basit trend kuralları meşru"),
    ("Detzel, Liu, Strauss, Zhou & Zhu 2021, *Financial Management* 50(1)", "Fiyat/hareketli ortalama oranları BTC getirisini örneklem dışında da tahmin ediyor",
     "Hakemli", "SAĞLAM", "MA tabanlı kurallar meşru"),
    ("Moskowitz, Ooi & Pedersen 2012, *Journal of Financial Economics* 104(2)", "58 vadeli kontratta zaman serisi momentumu",
     "Hakemli", "SAĞLAM", "Kripto dışı genel kanıt"),
    ("Zarattini, Pagani & Barbon 2025, \"Catching Crypto Trends\" (SSRN 5209907)", "Donchian topluluğu + %25 vol hedefi, Sharpe > 1,5",
     "Hakemsiz çalışma makalesi; kod yok; aynı gün kapanışta işlem; kaldıraç maliyeti yok", "UMUT VERİCİ, abartılı olabilir", "Bu çalışmada yeniden test edildi"),
    ("Brock, Lakonishok & LeBaron 1992, *Journal of Finance* 47(5)", "Hareketli ortalama kurallarına %1 bant eklemek sahte sinyali azaltır",
     "Hakemli", "SAĞLAM", "SMA bant testi buradan"),
    ("Moreira & Muir 2017, *Journal of Finance* 72(4)", "Volatiliteye göre pozisyon küçültmek Sharpe'ı artırır",
     "Hakemli; Cederburg vd. 2020 (JFE) ve DeMiguel vd. 2024 (JF) gerçek zamanlı uygulamada kazancı sorguluyor", "KARIŞIK", "Vol hedefi risk kontrolü olarak; getiri vaadi olarak değil"),
    ("Schmeling, Schrimpf & Todorov, \"Crypto Carry\" (BIS WP 1087)", "Yüksek vadeli baz/fonlama çöküş riskini öngörüyor",
     "Merkez bankası çalışma makalesi", "SAĞLAM (risk göstergesi)", "Aşırı fonlama → pozisyon küçült; AL sinyali değil"),
    ("Cong, Li, Tang & Yang 2023, *Management Science* 69(11)", "Düzenlenmemiş borsalarda hacmin %70'ten fazlası sahte",
     "Hakemli", "SAĞLAM (uyarı)", "Hacim filtresini büyük borsa verisiyle yap"),
    ("Glasserman & Lin 2023 (arXiv 2309.17322)", "GPT ile duygu backtest'lerinde ileriye bakma yanlılığı",
     "Çalışma makalesi", "SAĞLAM (uyarı)", "LLM karar vermesin, yalnız açıklasın"),
    ("Odean 1998 (JF 53(5)); Shefrin & Statman 1985 (JF)", "Yatırımcı kârdakini erken satar, zarardakini tutar",
     "Hakemli", "SAĞLAM", "TUT alış fiyatına veya kâra bağlı olmamalı"),
    ("Davis & Norman 1990; Gârleanu & Pedersen 2013 (JF)", "İşlem maliyeti varsa en iyi politikada işlem yapmama bölgesi bulunur",
     "Hakemli (teori)", "SAĞLAM", "TUT bölgesinin teorik dayanağı"),
    ("Korku & Açgözlülük endeksi", "Aşırı korku alım fırsatıdır",
     "Küçük örneklemli, karışık sonuçlu çalışmalar", "ZAYIF", "Bağlam; karar girdisi değil"),
    ("MVRV / NVT gibi on-chain oranlar", "Döngü dibini ve tepesini gösterir",
     "Hakemli örneklem dışı kanıt yok; satıcı araştırması", "KANITSIZ", "Kullanma"),
    ("FinRL (derin pekiştirmeli öğrenme)", "RL ajanları piyasayı yener",
     "Yazarları aşırı uyum sorununu kendileri yazıyor (arXiv 2209.05559)", "ŞÜPHELİ", "Alma"),
    ("TradingAgents (LLM çoklu ajan, arXiv 2412.20138)", "LLM ajanları yüksek getiri sağlar",
     "Kısa test penceresi, ileriye bakma riski", "ŞÜPHELİ", "Alma"),
    ("Freqtrade (açık kaynak bot)", "Strateji değil, altyapı",
     "Araç", "FAYDALI ARAÇ", "Yaş/hacim/spread evren filtreleri ve ileriye bakma testi fikri"),
    ("Bailey & López de Prado 2014 (DSR); Harvey, Liu & Zhu 2016 (RFS)", "Çok deneme yapınca şans eseri başarı çoğalır; t ≥ 3 iste",
     "Hakemli", "SAĞLAM", "Kümülatif deneme sayısı ve t eşikleri"),
)


def _f(v: Any, digits: int = 2, signed: bool = True, suffix: str = "") -> str:
    if v is None or (isinstance(v, float) and not math.isfinite(v)):
        return "—"
    return f"{v:+.{digits}f}{suffix}" if signed else f"{v:.{digits}f}{suffix}"


def format_research_v7_markdown(p: Dict[str, Any]) -> str:
    res = p["results"]
    meta = p["data_meta"]
    bil = res["BE_BH"]["bps10"]["rf_cagr_pct"]
    lines = [
        "# Strateji Araştırması v7 — Kripto Sinyal Yöntemleri, Coin Evreni ve TUT Bölgesi",
        "",
        f"> **Oluşturulma:** {p['generated_at']} · **Veri:** {p['data_start']} → {p['data_end']} · "
        f"**Değerlendirme:** {p['eval_start']}+ · **Kümülatif deneme sayısı (DSR N):** {p['cumulative_trials_n']}",
        "",
        f"Binance spot USDT çiftleri, kaldırılmış çiftler dahil: {meta.get('pairs_scanned')} çift tarandı "
        f"(bugün {meta.get('pairs_not_trading')} tanesi işlem görmüyor). Aylık hacimde en az bir kez ilk 60'a girmiş "
        f"{len(meta.get('candidates') or [])} coin'in günlük verisi yüklendi ({p['assets_loaded']} seri). "
        f"Yatırılmayan nakit BIL (ABD hazine bonosu) getirisi alır; bu dönemde BIL yıllık %{bil:.2f} getirdi. "
        "Hipotezler, parametreler ve kapılar `src/quant/crypto_research_v7.py` başındaki ön kayıtta sabittir. "
        "Yatırım tavsiyesi değildir.",
        "",
        "## 0. Özet (ön kayıtlı hipotezler)",
        "",
    ]
    rep = p["live_label_test"]
    al = rep.get("al_minus_weak") or {}
    for title, sid in (
        ("H1 — Donchian-9 + vol hedefi (BTC+ETH)", "BE_DON9_VT"),
        ("H3 — Donchian-9 + vol hedefi (Top-10)", "T10_DON9_VT"),
        ("H3 — Donchian-9 + vol hedefi (Top-20)", "T20_DON9_VT"),
        ("H3 — Donchian-9 + vol hedefi + BTC kapısı (Top-20)", "T20_DON9_VT_BTCGATE"),
        ("H5b — Canlı 5 sütunlu motor, TUT'lu (Top-20)", "T20_LIVE_TUT"),
    ):
        g = res[sid]["gates"]
        lines.append(f"- **{title}:** `{g['verdict']}` ({g['passed']}/5 kapı)")
    lines += [
        f"- **H2 — TUT bölgesi:** `{p['tut_verdict']}` ({p['tut_wins_bps25']}/{len(p['tut_pairs'])} çift)",
        f"- **H5a — Canlı motorun AL etiketi:** `{al.get('verdict', '—')}` (t = {_f(al.get('t_stat'))})",
        "",
        "## 1. Ana tablo (2019+, işlem başı 10 bps maliyetle)",
        "",
        "| Strateji | Karar | CAGR | CAGR (nakit USDT'de, faizsiz) | BIL üstü Sharpe 10 / 25 / 50 bps | MaxDD | 2022 | Yıllık devir | Ort. pozisyon | DSR |",
        "| :--- | :---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for sid, r in res.items():
        g = r.get("gates")
        verdict = f"`{g['verdict']}` ({g['passed']}/5)" if g else ("`BENCHMARK`" if sid.endswith("_BH") else "`KONTROL`")
        b10, b25, b50 = r["bps10"], r["bps25"], r["bps50"]
        lines.append(
            f"| **{r['label']}** | {verdict} | {_f(b10['cagr_pct'], 1, suffix='%')} | {_f(r['cagr_idle_usdt_pct'], 1, suffix='%')} | "
            f"{_f(b10['excess_sharpe'])} / {_f(b25['excess_sharpe'])} / {_f(b50['excess_sharpe'])} | "
            f"{_f(b10['max_drawdown_pct'], 1, suffix='%')} | {_f(r.get('return_2022_pct'), 1, suffix='%')} | "
            f"{_f(r['annual_turnover'], 1, signed=False)}x | %{r['avg_exposure_pct']:.0f} | %{b10['dsr_pct']:.0f} |"
        )

    lines += ["", "## 2. TUT (işlem yapmama bölgesi) gerekli mi?", ""]
    lines.append(
        f"**Karar: `{p['tut_verdict']}`** ({p['tut_wins_bps25']}/{len(p['tut_pairs'])} çiftte 25 bps'de ≥ +0,05 üstünlük). "
        f"Ön kayıt: {len(p['tut_pairs'])} çiftin en az {TUT_MIN_WINS}'ünde 25 bps'de +0,05 Sharpe üstünlüğü ve 10 bps'de "
        "hiçbir çiftte −0,05'ten kötü olmamak."
    )
    lines += [
        "",
        "| TUT bölgeli kural | TUT'suz ikizi | Sharpe farkı 10 / 25 / 50 bps | Yıllık devir (TUT'lu / TUT'suz) | ≤7 gün süren zararlı işlem payı (TUT'lu / TUT'suz) |",
        "| :--- | :--- | ---: | ---: | ---: |",
    ]
    for t in p["tut_pairs"]:
        lines.append(
            f"| {res[t['three_state']]['label']} | {res[t['two_state']]['label']} | "
            f"{_f(t['edge_bps10'])} / {_f(t['edge_bps25'])} / {_f(t['edge_bps50'])} | "
            f"{_f(t['turnover_3s'], 1, False)}x / {_f(t['turnover_2s'], 1, False)}x | "
            f"%{_f(t['whipsaw_3s'], 1, False)} / %{_f(t['whipsaw_2s'], 1, False)} |"
        )

    lines += [
        "",
        "## 3. İsabet oranı kâr demek değil (işlem başına, 10 bps)",
        "",
        "Topluluk üyelerinin tek tek alım-satımları; vol ölçeklemesi ve BTC kapısından önce.",
        "",
        "| Strateji | İşlem | İsabet | Ort. kazanç | Ort. kayıp | Kazanç/kayıp oranı | İşlem başı beklenti | Medyan süre |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for sid, r in res.items():
        t = r["trades"]
        if not t.get("n") or sid.endswith("_BH"):
            continue
        lines.append(
            f"| {r['label']} | {t['n']} | %{t['hit_rate_pct']:.0f} | {_f(t['avg_win_pct'], 1, suffix='%')} | "
            f"{_f(t['avg_loss_pct'], 1, suffix='%')} | {_f(t.get('payoff'), 2, False)} | {_f(t['expectancy_pct'], 2, suffix='%')} | "
            f"{t['median_hold_days']} gün |"
        )

    lines += ["", "## 4. Coin evreni: daha geniş evren değer katıyor mu?", ""]
    for u in p["universe_vs_btc_eth"]:
        lines.append(
            f"- **{res[u['strategy_id']]['label']}:** BTC+ETH Donchian'a göre 25 bps Sharpe farkı {_f(u['edge_bps25_vs_btc_eth'])}, "
            f"karar `{u['verdict']}`"
        )
    hist = p["universe_history"]
    cpm = hist["coins_per_month"]
    lines += [
        "",
        f"2019'dan bu yana Top-20'ye {hist['distinct_assets']} farklı coin girdi ({hist['months']} ay; ay başına "
        f"en az {cpm['min']}, medyan {cpm['median']}, en çok {cpm['max']} uygun coin; 20 coin'e ilk ulaşılan ay "
        f"{hist['first_full_month'] or '—'}). Bugün işlem görmeyen ya da yeniden listelenenler: "
        f"{', '.join(hist['delisted_or_relisted']) or '—'}.",
        "",
        "En uzun süre evrende kalanlar (ay): " + ", ".join(f"{a} {n}" for a, n in hist["most_persistent"].items()),
        "",
        f"### Bugünkü Top-20 ({p['data_end']}; kural: Binance'te ≥365 gün, 30 günlük medyan hacim ≥ 2 milyon $, en likit 20)",
        "",
        "| Coin | 30g medyan hacim (milyon $) | Donchian-9 pozisyonu | Vol ölçeği | Hedef ağırlık | Önerilen etiket | Canlı motorun ham sinyali |",
        "| :--- | ---: | ---: | ---: | ---: | :---: | :---: |",
    ]
    for row in p["latest_universe"]:
        lines.append(
            f"| {row['asset']} | {row['median_qv_30d_musd']:,.1f} | %{row['don9_exposure_pct']} | %{row['vol_scale_pct']} | "
            f"%{row['target_weight_pct']:.2f} | {row['label']} | {row['live_engine_raw']} |"
        )
    lines += ["", "> Etiketler araştırma çıktısıdır; ileri sınavdan geçmemiş bir kuraldan gelir ve yatırım tavsiyesi değildir."]

    rep = p["live_label_test"]
    lines += ["", "## 5. Canlı 5 sütunlu motorun etiketleri bir şey söylüyor mu? (H5a)", ""]
    if rep.get("n"):
        lines.append(
            f"{rep['months']} ay başı × Top-20 = {rep['n']} gözlem. Türev, on-chain ve duygu girdilerinin geçmişi ücretsiz "
            "bulunmadığı için motorun bu sütunları nötr değerde bırakıldı; fiyat ve hacim sütunları gerçek. "
            "Günlük ham sinyal dağılımı: "
            + ", ".join(f"{k} %{v}" for k, v in rep["daily_raw_share_pct"].items())
            + ". Elde tutulsaydı verilecek karar dağılımı: "
            + ", ".join(f"{k} %{v}" for k, v in rep["daily_held_decision_share_pct"].items())
            + "."
        )
        lines += [
            "",
            "| Etiket | Gözlem | Ay | 30 günlük getiri (evren ortalamasına göre) | t | Yükselen payı |",
            "| :--- | ---: | ---: | ---: | ---: | ---: |",
        ]
        for k, b in rep["buckets"].items():
            lines.append(
                f"| {k} | {b['n']} | {b['months']} | {_f(b.get('mean_excess_30d_pct'), 2, suffix='%')} | "
                f"{_f(b.get('t_stat'))} | %{_f(b.get('up_share_pct'), 1, False)} |"
            )
        a, d = rep["al_minus_weak"], rep["don9_hi_minus_lo"]
        lines += [
            "",
            f"- **AL − (SAT + UZAK DUR):** {_f(a.get('mean_spread_30d_pct'), 2, suffix='%')} / 30 gün, t = {_f(a.get('t_stat'))} "
            f"({a['months']} ay) → `{a['verdict']}`",
            f"- **Kıyas, Donchian-9 (pozisyon ≥ %50 − < %50):** {_f(d.get('mean_spread_30d_pct'), 2, suffix='%')} / 30 gün, "
            f"t = {_f(d.get('t_stat'))} ({d['months']} ay) → `{d['verdict']}`",
        ]
    else:
        lines.append("Atlandı.")

    era_names = [e[0] for e in ERAS]
    lines += [
        "",
        "## 6. Dönemler (10 bps, BIL üstü CAGR)",
        "",
        "| Strateji | " + " | ".join(era_names) + " |",
        "| :--- | " + " | ".join(["---:"] * len(era_names)) + " |",
    ]
    for r in res.values():
        cells = [_f(r["eras"].get(n, {}).get("excess_cagr_pct"), 1, suffix="%") for n in era_names]
        lines.append(f"| {r['label']} | " + " | ".join(cells) + " |")

    lines += ["", "## 7. Kapı ayrıntıları", ""]
    for r in res.values():
        g = r.get("gates")
        if not g:
            continue
        lines.append(f"- **{r['label']}** (`{g['verdict']}`, {g['passed']}/5):")
        for name, gate in g["gates"].items():
            lines.append(f"  - {'✓' if gate['pass'] else '✗'} {name}: {gate['detail']}")

    lines += ["", "## 8. Bir gün geç işlem duyarlılığı (10 bps, BIL üstü Sharpe)", ""]
    for sid, m in p["execution_delay_1d_bps10"].items():
        lines.append(f"- {res[sid]['label']}: aynı gün {_f(res[sid]['bps10']['excess_sharpe'])} → bir gün geç {_f(m['excess_sharpe'])}")

    lines += [
        "",
        "## 9. İncelenen kaynak ve projeler: hangisi sağlam, hangisi abartı?",
        "",
        "| Kaynak | İddia | Kanıtın niteliği | Karar | Bizim için |",
        "| :--- | :--- | :--- | :---: | :--- |",
    ]
    lines += [f"| {src} | {claim} | {evidence} | {verdict} | {take} |" for src, claim, evidence, verdict, take in LITERATURE]
    lines += [
        "",
        "## 10. Sınırlar",
        "",
        "- Kaldırılmış çiftler Binance'in sakladığı kadarıyla dahil; Binance'e hiç gelmemiş coin'ler yok. Kaldırılan bir coin'den son kapanış fiyatından çıkılmış sayılır.",
        "- Ad değiştiren coin'ler (MATIC→POL gibi) ayrı listeleme sayılır; yeni ad 365 gün dolmadan evrene giremez.",
        "- Geçmiş fon oranı, açık pozisyon, balina oranları ve on-chain verisi ücretsiz bulunmadığından canlı motorun bu sütunları test edilemedi.",
        "- Sonuçlar geçmiş simülasyondur. Aynı veriye bakılarak kural değiştirilirse deneme sayısı artırılmalıdır.",
    ]
    return "\n".join(lines) + "\n"
