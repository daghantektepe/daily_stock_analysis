# -*- coding: utf-8 -*-
"""Zero-cost multi-source crypto market, derivatives, whale-positioning, and on-chain fetcher.

All endpoints are public, keyless, and verified HTTP 200 from EU/Azure:
- Spot Universe & OHLCV (265d): ``data-api.binance.vision`` (fallback: ``api.binance.com``)
- Derivatives & Whale Positioning:
    * Binance Futures (``fapi.binance.com``): bulk ``premiumIndex`` (all USDT-M pairs in 1 call),
      ``openInterestHist``, ``topLongShortPositionRatio`` (top 20% accounts),
      ``globalLongShortAccountRatio`` (retail skew), ``takerlongshortRatio``
    * OKX Public (``www.okx.com``): cross-exchange funding rate
    * Bybit V5 Public (``api.bybit.com``): cross-exchange funding rate
- On-Chain & Macro Liquidity:
    * DeFiLlama (``stablecoins.llama.fi`` & ``api.llama.fi``): global stablecoin 7d/30d net flow
      + chain-level TVL 7d/30d momentum
    * CoinGecko Global (``api.coingecko.com``): BTC/ETH dominance & total market cap 24h change
    * Alternative.me (``api.alternative.me``): Crypto Fear & Greed Index (7d trend)
    * Mempool.space (``mempool.space``): Bitcoin network fee pressure
"""

from __future__ import annotations

import logging
import math
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence, Tuple

import pandas as pd
import requests

logger = logging.getLogger(__name__)

BINANCE_SPOT_MIRROR = "https://data-api.binance.vision"
BINANCE_SPOT_MAIN = "https://api.binance.com"
BINANCE_FAPI = "https://fapi.binance.com"
OKX_API = "https://www.okx.com"
BYBIT_API = "https://api.bybit.com"
DEFILLAMA_STABLES_URL = "https://stablecoins.llama.fi/stablecoincharts/all"
DEFILLAMA_CHAINS_URL = "https://api.llama.fi/v2/chains"
COINGECKO_GLOBAL_URL = "https://api.coingecko.com/api/v3/global"
FEAR_GREED_URL = "https://api.alternative.me/fng/?limit=8"
MEMPOOL_FEES_URL = "https://mempool.space/api/v1/fees/recommended"

CORE_CRYPTO_MAJORS: Tuple[str, ...] = (
    "BTC",
    "ETH",
    "SOL",
    "BNB",
    "XRP",
    "AVAX",
    "LINK",
    "SUI",
    "ADA",
    "DOGE",
)

# Stablecoins, fiat pairs, wrapped duplicates, and leveraged tokens excluded from top-100 scan
_EXCLUDED_BASE_ASSETS = frozenset(
    {
        "USDT", "USDC", "FDUSD", "TUSD", "USDP", "BUSD", "DAI", "USDE", "USD1",
        "BFUSD", "RLUSD", "XUSD", "AEUR", "EURI", "EUR", "GBP", "TRY", "BRL",
        "AUD", "ARS", "UAH", "PLN", "RON", "ZAR", "JPY", "MXN", "COP", "CZK",
        "PAXG", "XAUT", "WBTC", "WBETH", "BNSOL", "STETH", "WETH", "CBBTC",
        "USDD", "PYUSD", "GUSD", "FRAX", "LUSD", "CRVUSD", "GHO", "SUSD",
        "USTC", "USDJ", "U", "USD",
    }
)

# Map base crypto ticker -> DeFiLlama chain name for TVL fundamental signal
COIN_TO_DEFILLAMA_CHAIN: Dict[str, str] = {
    "ETH": "Ethereum",
    "SOL": "Solana",
    "BNB": "BSC",
    "TRX": "Tron",
    "AVAX": "Avalanche",
    "ARB": "Arbitrum",
    "OP": "Optimism",
    "POL": "Polygon",
    "MATIC": "Polygon",
    "SUI": "Sui",
    "APT": "Aptos",
    "NEAR": "Near",
    "ATOM": "CosmosHub",
    "ADA": "Cardano",
    "TON": "TON",
    "SEI": "Sei",
    "INJ": "Injective",
    "FTM": "Fantom",
    "S": "Sonic",
    "ALGO": "Algorand",
    "DOT": "Polkadot",
    "HBAR": "Hedera",
    "ICP": "ICP",
    "STX": "Stacks",
    "MNT": "Mantle",
    "STRK": "Starknet",
    "ZK": "zkSync Era",
    "BERA": "Berachain",
    "HYPE": "Hyperliquid L1",
    "CRO": "Cronos",
    "KAVA": "Kava",
    "CELO": "Celo",
    "CFX": "Conflux",
    "EGLD": "MultiversX",
    "XTZ": "Tezos",
    "FLOW": "Flow",
    "ROSE": "Oasis Emerald",
    "EOS": "EOS",
    "NEO": "Neo",
    "KAS": "Kaspa",
}


def normalize_crypto_base(raw: str) -> str:
    """Normalize BTC, BTC-USD, BTC/USDT, btcusdt -> 'BTC'."""
    s = str(raw or "").strip().upper()
    if not s:
        return ""
    s = s.replace("/", "").replace("-", "").replace("_", "")
    for suffix in ("USDT", "BUSD", "FDUSD", "USDC", "USD"):
        if s.endswith(suffix) and len(s) > len(suffix):
            s = s[: -len(suffix)]
            break
    return s


def to_binance_usdt_pair(raw: str) -> str:
    base = normalize_crypto_base(raw)
    return f"{base}USDT" if base else ""


def _safe_float(val: Any) -> Optional[float]:
    try:
        if val is None or val == "":
            return None
        f = float(val)
        return None if (math.isnan(f) or math.isinf(f)) else f
    except (TypeError, ValueError):
        return None


@dataclass
class CryptoTickerSnapshot:
    base: str
    pair: str
    price: float
    change_24h_pct: float
    quote_volume_24h_usd: float
    high_24h: Optional[float] = None
    low_24h: Optional[float] = None
    mcap_rank: Optional[int] = None  # rank among non-stable, non-wrapped coins (CoinGecko)
    mcap_usd: Optional[float] = None


@dataclass
class CryptoDerivativesSnapshot:
    base: str
    pair: str
    funding_binance_pct: Optional[float] = None  # per 8h in percent, e.g. +0.01%
    funding_okx_pct: Optional[float] = None
    funding_bybit_pct: Optional[float] = None
    funding_consensus_pct: Optional[float] = None
    perp_basis_pct: Optional[float] = None  # (mark - index) / index * 100
    oi_usd: Optional[float] = None
    oi_change_24h_pct: Optional[float] = None
    oi_change_7d_pct: Optional[float] = None
    top_trader_ls_ratio: Optional[float] = None  # Top 20% accounts (whale proxy)
    retail_ls_ratio: Optional[float] = None  # Global accounts
    whale_vs_retail_ratio: Optional[float] = None  # top_ls / retail_ls
    taker_buy_sell_ratio: Optional[float] = None  # > 1.0 aggressive buy dominance
    taker_ratio_7d_avg: Optional[float] = None
    deep_fetched: bool = False


@dataclass
class CryptoMacroSnapshot:
    fetched_at: str
    fear_greed_value: Optional[int] = None
    fear_greed_label: str = "N/A"
    fear_greed_7d_delta: Optional[int] = None
    btc_dominance_pct: Optional[float] = None
    eth_dominance_pct: Optional[float] = None
    total_mcap_change_24h_pct: Optional[float] = None
    stablecoin_total_usd: Optional[float] = None
    stablecoin_change_7d_pct: Optional[float] = None
    stablecoin_change_30d_pct: Optional[float] = None
    total_defi_tvl_usd: Optional[float] = None
    chain_tvl_usd: Dict[str, float] = field(default_factory=dict)
    btc_mempool_fast_fee: Optional[int] = None
    sources_ok: List[str] = field(default_factory=list)


class CryptoIntelligenceFetcher:
    """Resilient, TTL-cached public crypto market/derivatives/on-chain fetcher."""

    def __init__(
        self,
        *,
        session: Optional[requests.Session] = None,
        timeout: float = 10.0,
        macro_ttl_seconds: int = 1800,
        universe_ttl_seconds: int = 300,
        klines_ttl_seconds: int = 900,
    ) -> None:
        self.session = session or requests.Session()
        self.session.headers.setdefault("User-Agent", "DailyStockAnalysis-CryptoEngine/1.0")
        self.timeout = float(timeout)
        self.macro_ttl_seconds = macro_ttl_seconds
        self.universe_ttl_seconds = universe_ttl_seconds
        self.klines_ttl_seconds = klines_ttl_seconds

        self.mcap_ttl_seconds = 6 * 3600
        self._mcap_cache: Optional[Tuple[float, Dict[str, Tuple[int, float]]]] = None
        self.radar_movers: List[Dict[str, Any]] = []
        self._macro_cache: Optional[Tuple[float, CryptoMacroSnapshot]] = None
        self._universe_cache: Optional[Tuple[float, List[CryptoTickerSnapshot]]] = None
        self._bulk_funding_cache: Optional[Tuple[float, Dict[str, Dict[str, Optional[float]]]]] = None
        self._klines_cache: Dict[str, Tuple[float, pd.DataFrame]] = {}

    def _get_json(self, url: str, params: Optional[Dict[str, Any]] = None, timeout: Optional[float] = None) -> Any:
        resp = self.session.get(url, params=params, timeout=timeout or self.timeout)
        resp.raise_for_status()
        return resp.json()

    # ------------------------------------------------------------------
    # 0. Market-cap ranks (CoinGecko, 1 call, cached 6h) -> stable universe
    # ------------------------------------------------------------------
    def fetch_marketcap_ranks(self, *, force_refresh: bool = False) -> Dict[str, Tuple[int, float]]:
        """Return {BASE: (rank, market_cap_usd)} ranked by market cap, skipping stable/wrapped coins."""
        now = time.time()
        if (
            not force_refresh
            and self._mcap_cache is not None
            and (now - self._mcap_cache[0]) < self.mcap_ttl_seconds
        ):
            return self._mcap_cache[1]
        out: Dict[str, Tuple[int, float]] = {}
        try:
            data = self._get_json(
                "https://api.coingecko.com/api/v3/coins/markets",
                params={"vs_currency": "usd", "order": "market_cap_desc", "per_page": 250, "page": 1},
                timeout=15.0,
            )
            if isinstance(data, list):
                rank = 0
                for item in data:
                    if not isinstance(item, dict):
                        continue
                    base = str(item.get("symbol") or "").upper()
                    mcap = _safe_float(item.get("market_cap"))
                    if not base or not mcap or base in _EXCLUDED_BASE_ASSETS or base in out:
                        continue
                    rank += 1
                    out[base] = (rank, mcap)
        except Exception as exc:
            logger.warning("[CryptoFetcher] CoinGecko market-cap ranks failed: %s", exc)
        if out:
            self._mcap_cache = (now, out)
        elif self._mcap_cache is not None:
            return self._mcap_cache[1]
        return out

    # ------------------------------------------------------------------
    # 1. Top-N Liquid USDT Universe (1 single API call -> 100+ coins!)
    # ------------------------------------------------------------------
    def fetch_top_liquid_universe(
        self,
        *,
        limit: int = 100,
        min_quote_volume_usd: float = 500_000.0,
        force_refresh: bool = False,
    ) -> List[CryptoTickerSnapshot]:
        now = time.time()
        if (
            not force_refresh
            and self._universe_cache is not None
            and (now - self._universe_cache[0]) < self.universe_ttl_seconds
            and len(self._universe_cache[1]) >= limit
        ):
            return self._universe_cache[1]

        raw_list: Optional[List[Dict[str, Any]]] = None
        for base_url in (BINANCE_SPOT_MIRROR, BINANCE_SPOT_MAIN):
            try:
                data = self._get_json(f"{base_url}/api/v3/ticker/24hr", timeout=15.0)
                if isinstance(data, list) and data:
                    raw_list = data
                    break
            except Exception as exc:
                logger.warning("[CryptoFetcher] ticker/24hr failed on %s: %s", base_url, exc)

        if not raw_list:
            return []

        snapshots: Dict[str, CryptoTickerSnapshot] = {}
        for item in raw_list:
            pair = str(item.get("symbol") or "").upper()
            if not pair.endswith("USDT"):
                continue
            base = pair[:-4]
            if not base or not base.isalnum():
                continue
            if base in _EXCLUDED_BASE_ASSETS:
                continue
            if base.endswith(("UP", "DOWN", "BULL", "BEAR")) and len(base) > 4:
                continue
            price = _safe_float(item.get("lastPrice"))
            qvol = _safe_float(item.get("quoteVolume"))
            chg = _safe_float(item.get("priceChangePercent"))
            if not price or price <= 0 or qvol is None:
                continue
            if qvol < min_quote_volume_usd and base not in CORE_CRYPTO_MAJORS:
                continue
            snapshots[base] = CryptoTickerSnapshot(
                base=base,
                pair=pair,
                price=price,
                change_24h_pct=round(chg or 0.0, 2),
                quote_volume_24h_usd=qvol,
                high_24h=_safe_float(item.get("highPrice")),
                low_24h=_safe_float(item.get("lowPrice")),
            )

        ranks = self.fetch_marketcap_ranks(force_refresh=force_refresh)
        perp_set: set = set()
        try:
            perp_set = {b for b in self.fetch_bulk_binance_funding().keys() if b}
        except Exception:
            perp_set = set()

        selected: List[CryptoTickerSnapshot] = []
        for s in snapshots.values():
            info = ranks.get(s.base)
            if info:
                s.mcap_rank, s.mcap_usd = info
        eligible = [
            s
            for s in snapshots.values()
            if s.mcap_rank is not None and (not perp_set or s.base in perp_set)
        ]
        if len(eligible) >= 30:
            # Stable universe: market-cap order, must have a USDT perpetual (derivatives/whale data)
            pool_cap = max(limit, 100) + 40
            ranked = sorted(eligible, key=lambda x: x.mcap_rank or 10_000)
            selected = list(ranked[:pool_cap])
        else:
            # Fallback when CoinGecko is unavailable: 24h quote-volume ranking
            ranked = sorted(snapshots.values(), key=lambda x: x.quote_volume_24h_usd, reverse=True)
            selected = list(ranked[: max(limit, 100)])
        selected_bases = {s.base for s in selected}
        for core in CORE_CRYPTO_MAJORS:
            if core not in selected_bases and core in snapshots:
                selected.append(snapshots[core])
                selected_bases.add(core)

        # Radar: sharp movers OUTSIDE the scored universe (listed as unscored alerts)
        radar = [
            s
            for s in snapshots.values()
            if s.base not in selected_bases and s.quote_volume_24h_usd >= 20_000_000 and abs(s.change_24h_pct) >= 12.0
        ]
        radar.sort(key=lambda x: abs(x.change_24h_pct), reverse=True)
        self.radar_movers = [
            {
                "symbol": s.base,
                "price": s.price,
                "change_24h_pct": s.change_24h_pct,
                "quote_volume_24h_usd": s.quote_volume_24h_usd,
            }
            for s in radar[:8]
        ]

        self._universe_cache = (now, selected)
        return selected

    def fetch_single_ticker(self, raw_symbol: str) -> Optional[CryptoTickerSnapshot]:
        pair = to_binance_usdt_pair(raw_symbol)
        base = normalize_crypto_base(raw_symbol)
        if not pair:
            return None
        for base_url in (BINANCE_SPOT_MIRROR, BINANCE_SPOT_MAIN):
            try:
                item = self._get_json(f"{base_url}/api/v3/ticker/24hr", params={"symbol": pair})
                if isinstance(item, dict) and item.get("lastPrice"):
                    return CryptoTickerSnapshot(
                        base=base,
                        pair=pair,
                        price=_safe_float(item.get("lastPrice")) or 0.0,
                        change_24h_pct=round(_safe_float(item.get("priceChangePercent")) or 0.0, 2),
                        quote_volume_24h_usd=_safe_float(item.get("quoteVolume")) or 0.0,
                        high_24h=_safe_float(item.get("highPrice")),
                        low_24h=_safe_float(item.get("lowPrice")),
                    )
            except Exception as exc:
                logger.debug("[CryptoFetcher] single ticker failed %s on %s: %s", pair, base_url, exc)
        return None

    # ------------------------------------------------------------------
    # 2. Daily OHLCV Klines (265 bars for 5-SMA 250 + 90D RS + ATR)
    # ------------------------------------------------------------------
    def fetch_daily_ohlcv(
        self,
        raw_symbol: str,
        *,
        limit: int = 265,
        force_refresh: bool = False,
    ) -> pd.DataFrame:
        pair = to_binance_usdt_pair(raw_symbol)
        if not pair:
            return pd.DataFrame()
        now = time.time()
        cached = self._klines_cache.get(pair)
        same_utc_day = cached is not None and cached[0] // 86400 == now // 86400  # no daily close since the fetch
        if not force_refresh and same_utc_day and (now - cached[0]) < self.klines_ttl_seconds:
            return cached[1]

        rows = None
        for base_url in (BINANCE_SPOT_MIRROR, BINANCE_SPOT_MAIN):
            try:
                data = self._get_json(
                    f"{base_url}/api/v3/klines",
                    params={"symbol": pair, "interval": "1d", "limit": min(max(int(limit), 30), 1000)},
                    timeout=10.0,
                )
                if isinstance(data, list) and data:
                    rows = data
                    break
            except Exception as exc:
                logger.debug("[CryptoFetcher] klines failed %s on %s: %s", pair, base_url, exc)

        if not rows:
            return pd.DataFrame()

        records: List[Dict[str, Any]] = []
        for r in rows:
            if not isinstance(r, list) or len(r) < 8:
                continue
            if float(r[6]) >= now * 1000.0:
                continue  # today's UTC candle is still forming: indicators use closed daily bars only
            dt = datetime.fromtimestamp(int(r[0]) / 1000.0, tz=timezone.utc).strftime("%Y-%m-%d")
            o = _safe_float(r[1])
            h = _safe_float(r[2])
            l = _safe_float(r[3])
            c = _safe_float(r[4])
            v = _safe_float(r[5])
            qv = _safe_float(r[7])
            if None in (o, h, l, c, v):
                continue
            records.append(
                {
                    "date": dt,
                    "open": o,
                    "high": h,
                    "low": l,
                    "close": c,
                    "volume": v,
                    "quote_volume": qv or (c * v),
                }
            )
        if not records:
            return pd.DataFrame()

        df = pd.DataFrame(records)
        df = df.drop_duplicates(subset=["date"]).sort_values("date").reset_index(drop=True)
        self._klines_cache[pair] = (now, df)
        return df

    def fetch_daily_ohlcv_batch(
        self,
        symbols: Sequence[str],
        *,
        limit: int = 265,
        max_workers: int = 8,
        force_refresh: bool = False,
    ) -> Dict[str, pd.DataFrame]:
        bases = []
        seen = set()
        for sym in symbols:
            b = normalize_crypto_base(sym)
            if b and b not in seen:
                seen.add(b)
                bases.append(b)
        out: Dict[str, pd.DataFrame] = {}
        if not bases:
            return out
        with ThreadPoolExecutor(max_workers=max(1, min(max_workers, len(bases)))) as pool:
            futs = {
                pool.submit(self.fetch_daily_ohlcv, b, limit=limit, force_refresh=force_refresh): b
                for b in bases
            }
            for fut in as_completed(futs):
                b = futs[fut]
                try:
                    df = fut.result()
                    if not df.empty:
                        out[b] = df
                except Exception as exc:
                    logger.debug("[CryptoFetcher] batch klines error %s: %s", b, exc)
        return out

    # ------------------------------------------------------------------
    # 3. Bulk Funding & Perp/Spot Basis (1 API call for ALL USDT-M pairs!)
    # ------------------------------------------------------------------
    def fetch_bulk_binance_funding(self, *, force_refresh: bool = False) -> Dict[str, Dict[str, Optional[float]]]:
        now = time.time()
        if (
            not force_refresh
            and self._bulk_funding_cache is not None
            and (now - self._bulk_funding_cache[0]) < self.universe_ttl_seconds
        ):
            return self._bulk_funding_cache[1]

        out: Dict[str, Dict[str, Optional[float]]] = {}
        try:
            data = self._get_json(f"{BINANCE_FAPI}/fapi/v1/premiumIndex", timeout=10.0)
            if isinstance(data, list):
                for item in data:
                    pair = str(item.get("symbol") or "").upper()
                    if not pair.endswith("USDT"):
                        continue
                    base = pair[:-4]
                    fr = _safe_float(item.get("lastFundingRate"))
                    mark = _safe_float(item.get("markPrice"))
                    idx = _safe_float(item.get("indexPrice"))
                    basis = None
                    if mark and idx and idx > 0:
                        basis = round((mark - idx) / idx * 100.0, 4)
                    out[base] = {
                        "funding_pct": round(fr * 100.0, 4) if fr is not None else None,
                        "basis_pct": basis,
                    }
        except Exception as exc:
            logger.warning("[CryptoFetcher] bulk premiumIndex failed: %s", exc)

        self._bulk_funding_cache = (now, out)
        return out

    # ------------------------------------------------------------------
    # 4. Deep Per-Coin Derivatives + Whale/Retail L/S + 3-Exchange Consensus
    # ------------------------------------------------------------------
    def fetch_deep_derivatives(
        self,
        raw_symbol: str,
        *,
        bulk_funding: Optional[Dict[str, Dict[str, Optional[float]]]] = None,
    ) -> CryptoDerivativesSnapshot:
        base = normalize_crypto_base(raw_symbol)
        pair = f"{base}USDT"
        snap = CryptoDerivativesSnapshot(base=base, pair=pair, deep_fetched=True)

        # Binance funding & basis (reuse bulk if provided)
        bf = (bulk_funding or {}).get(base)
        if bf:
            snap.funding_binance_pct = bf.get("funding_pct")
            snap.perp_basis_pct = bf.get("basis_pct")
        else:
            try:
                p = self._get_json(f"{BINANCE_FAPI}/fapi/v1/premiumIndex", params={"symbol": pair}, timeout=6.0)
                if isinstance(p, dict):
                    fr = _safe_float(p.get("lastFundingRate"))
                    mark = _safe_float(p.get("markPrice"))
                    idx = _safe_float(p.get("indexPrice"))
                    if fr is not None:
                        snap.funding_binance_pct = round(fr * 100.0, 4)
                    if mark and idx and idx > 0:
                        snap.perp_basis_pct = round((mark - idx) / idx * 100.0, 4)
            except Exception:
                pass

        # Binance Open Interest 8d history
        try:
            oi_rows = self._get_json(
                f"{BINANCE_FAPI}/futures/data/openInterestHist",
                params={"symbol": pair, "period": "1d", "limit": 8},
                timeout=6.0,
            )
            if isinstance(oi_rows, list) and oi_rows:
                vals = [_safe_float(r.get("sumOpenInterestValue")) for r in oi_rows]
                vals = [v for v in vals if v is not None and v > 0]
                if vals:
                    snap.oi_usd = round(vals[-1], 2)
                    if len(vals) >= 2:
                        snap.oi_change_24h_pct = round((vals[-1] / vals[-2] - 1.0) * 100.0, 2)
                    if len(vals) >= 6:
                        snap.oi_change_7d_pct = round((vals[-1] / vals[0] - 1.0) * 100.0, 2)
        except Exception:
            pass

        # Binance Top Trader Position L/S (Whale/Smart Money proxy)
        try:
            top_rows = self._get_json(
                f"{BINANCE_FAPI}/futures/data/topLongShortPositionRatio",
                params={"symbol": pair, "period": "1d", "limit": 5},
                timeout=6.0,
            )
            if isinstance(top_rows, list) and top_rows:
                snap.top_trader_ls_ratio = _safe_float(top_rows[-1].get("longShortRatio"))
        except Exception:
            pass

        # Binance Global Account L/S (Retail proxy)
        try:
            ret_rows = self._get_json(
                f"{BINANCE_FAPI}/futures/data/globalLongShortAccountRatio",
                params={"symbol": pair, "period": "1d", "limit": 5},
                timeout=6.0,
            )
            if isinstance(ret_rows, list) and ret_rows:
                snap.retail_ls_ratio = _safe_float(ret_rows[-1].get("longShortRatio"))
        except Exception:
            pass

        if snap.top_trader_ls_ratio and snap.retail_ls_ratio and snap.retail_ls_ratio > 0:
            snap.whale_vs_retail_ratio = round(snap.top_trader_ls_ratio / snap.retail_ls_ratio, 3)

        # Binance Taker Buy/Sell Volume Ratio (Aggressive Orderflow / CVD proxy)
        try:
            tk_rows = self._get_json(
                f"{BINANCE_FAPI}/futures/data/takerlongshortRatio",
                params={"symbol": pair, "period": "1d", "limit": 7},
                timeout=6.0,
            )
            if isinstance(tk_rows, list) and tk_rows:
                ratios = [_safe_float(r.get("buySellRatio")) for r in tk_rows]
                ratios = [x for x in ratios if x is not None and x > 0]
                if ratios:
                    snap.taker_buy_sell_ratio = round(ratios[-1], 3)
                    snap.taker_ratio_7d_avg = round(sum(ratios) / len(ratios), 3)
        except Exception:
            pass

        # OKX Cross-Exchange Funding Rate
        try:
            okx = self._get_json(
                f"{OKX_API}/api/v5/public/funding-rate",
                params={"instId": f"{base}-USDT-SWAP"},
                timeout=5.0,
            )
            if isinstance(okx, dict) and okx.get("code") == "0" and okx.get("data"):
                fr = _safe_float(okx["data"][0].get("fundingRate"))
                if fr is not None:
                    snap.funding_okx_pct = round(fr * 100.0, 4)
        except Exception:
            pass

        # Bybit V5 Cross-Exchange Funding Rate
        try:
            byb = self._get_json(
                f"{BYBIT_API}/v5/market/funding/history",
                params={"category": "linear", "symbol": pair, "limit": 1},
                timeout=5.0,
            )
            if isinstance(byb, dict) and byb.get("retCode") == 0:
                lst = (byb.get("result") or {}).get("list") or []
                if lst:
                    fr = _safe_float(lst[0].get("fundingRate"))
                    if fr is not None:
                        snap.funding_bybit_pct = round(fr * 100.0, 4)
        except Exception:
            pass

        fundings = [
            f for f in (snap.funding_binance_pct, snap.funding_okx_pct, snap.funding_bybit_pct) if f is not None
        ]
        if fundings:
            snap.funding_consensus_pct = round(sum(fundings) / len(fundings), 4)

        return snap

    def fetch_deep_derivatives_batch(
        self,
        symbols: Sequence[str],
        *,
        bulk_funding: Optional[Dict[str, Dict[str, Optional[float]]]] = None,
        max_workers: int = 6,
    ) -> Dict[str, CryptoDerivativesSnapshot]:
        bases = []
        seen = set()
        for sym in symbols:
            b = normalize_crypto_base(sym)
            if b and b not in seen:
                seen.add(b)
                bases.append(b)
        out: Dict[str, CryptoDerivativesSnapshot] = {}
        if not bases:
            return out
        with ThreadPoolExecutor(max_workers=max(1, min(max_workers, len(bases)))) as pool:
            futs = {pool.submit(self.fetch_deep_derivatives, b, bulk_funding=bulk_funding): b for b in bases}
            for fut in as_completed(futs):
                b = futs[fut]
                try:
                    out[b] = fut.result()
                except Exception as exc:
                    logger.debug("[CryptoFetcher] deep deriv error %s: %s", b, exc)
        return out

    # ------------------------------------------------------------------
    # 5. Macro On-Chain & Liquidity Context (DeFiLlama + CoinGecko + F&G + Mempool)
    # ------------------------------------------------------------------
    def fetch_macro_context(self, *, force_refresh: bool = False) -> CryptoMacroSnapshot:
        now = time.time()
        if not force_refresh and self._macro_cache is not None and (now - self._macro_cache[0]) < self.macro_ttl_seconds:
            return self._macro_cache[1]

        snap = CryptoMacroSnapshot(fetched_at=datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"))

        # 1) Alternative.me Fear & Greed (7d trend)
        try:
            fg = self._get_json(FEAR_GREED_URL, timeout=8.0)
            rows = (fg or {}).get("data") if isinstance(fg, dict) else None
            if isinstance(rows, list) and rows:
                v0 = int(float(rows[0].get("value")))
                snap.fear_greed_value = v0
                snap.fear_greed_label = str(rows[0].get("value_classification") or "N/A")
                if len(rows) >= 7:
                    v7 = int(float(rows[6].get("value")))
                    snap.fear_greed_7d_delta = v0 - v7
                snap.sources_ok.append("Fear&Greed")
        except Exception as exc:
            logger.debug("[CryptoFetcher] Fear&Greed failed: %s", exc)

        # 2) CoinGecko Global (BTC.D, ETH.D, 24h market cap change)
        try:
            cg = self._get_json(COINGECKO_GLOBAL_URL, timeout=8.0)
            data = (cg or {}).get("data") if isinstance(cg, dict) else None
            if isinstance(data, dict):
                dom = data.get("market_cap_percentage") or {}
                btc_d = _safe_float(dom.get("btc"))
                eth_d = _safe_float(dom.get("eth"))
                chg24 = _safe_float(data.get("market_cap_change_percentage_24h_usd"))
                if btc_d is not None:
                    snap.btc_dominance_pct = round(btc_d, 2)
                if eth_d is not None:
                    snap.eth_dominance_pct = round(eth_d, 2)
                if chg24 is not None:
                    snap.total_mcap_change_24h_pct = round(chg24, 2)
                snap.sources_ok.append("CoinGecko")
        except Exception as exc:
            logger.debug("[CryptoFetcher] CoinGecko global failed: %s", exc)

        # 3) DeFiLlama Global Stablecoins 7D/30D Net Flow
        try:
            stables = self._get_json(DEFILLAMA_STABLES_URL, timeout=12.0)
            if isinstance(stables, list) and len(stables) >= 31:
                def _peg(row: Dict[str, Any]) -> Optional[float]:
                    tc = row.get("totalCirculating") or {}
                    return _safe_float(tc.get("peggedUSD"))

                cur = _peg(stables[-1])
                d7 = _peg(stables[-8])
                d30 = _peg(stables[-31])
                if cur and cur > 0:
                    snap.stablecoin_total_usd = round(cur, 2)
                    if d7 and d7 > 0:
                        snap.stablecoin_change_7d_pct = round((cur / d7 - 1.0) * 100.0, 2)
                    if d30 and d30 > 0:
                        snap.stablecoin_change_30d_pct = round((cur / d30 - 1.0) * 100.0, 2)
                    snap.sources_ok.append("DeFiLlama-Stablecoins")
        except Exception as exc:
            logger.debug("[CryptoFetcher] DeFiLlama stablecoins failed: %s", exc)

        # 4) DeFiLlama Chain TVLs
        try:
            chains = self._get_json(DEFILLAMA_CHAINS_URL, timeout=10.0)
            if isinstance(chains, list) and chains:
                total_tvl = 0.0
                for c in chains:
                    name = str(c.get("name") or "").strip()
                    tvl = _safe_float(c.get("tvl"))
                    if name and tvl is not None and tvl > 0:
                        snap.chain_tvl_usd[name] = tvl
                        total_tvl += tvl
                if total_tvl > 0:
                    snap.total_defi_tvl_usd = round(total_tvl, 2)
                    snap.sources_ok.append("DeFiLlama-TVL")
        except Exception as exc:
            logger.debug("[CryptoFetcher] DeFiLlama chains failed: %s", exc)

        # 5) Mempool.space BTC Fee Pressure
        try:
            fees = self._get_json(MEMPOOL_FEES_URL, timeout=6.0)
            if isinstance(fees, dict) and fees.get("fastestFee") is not None:
                snap.btc_mempool_fast_fee = int(fees["fastestFee"])
                snap.sources_ok.append("Mempool")
        except Exception as exc:
            logger.debug("[CryptoFetcher] Mempool failed: %s", exc)

        self._macro_cache = (now, snap)
        return snap
