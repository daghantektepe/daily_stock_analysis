# -*- coding: utf-8 -*-
"""Stage-1 Europe equity screener: liquid Euro Stoxx / DAX / CAC / Nordic / UK leaders.

Zero-LLM fast filter selecting top European candidates (breakout, trend alignment,
volume surge, and 20-day relative strength vs VGK) to feed into the nightly AI
analysis funnel alongside core watchlist stocks.
"""

from __future__ import annotations

import logging
import math
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

logger = logging.getLogger(__name__)

DEFAULT_EU_TOP_N = 5
DEFAULT_EU_MIN_SCORE = 25.0
DEFAULT_EU_MIN_TURNOVER = 2_000_000.0
EU_BENCHMARK_SYMBOL = "VGK"

DEFAULT_EU_UNIVERSE: Tuple[Tuple[str, str], ...] = (
    ("ASML.AS", "ASML Holding"),
    ("SAP.DE", "SAP SE"),
    ("MC.PA", "LVMH"),
    ("NOVO-B.CO", "Novo Nordisk"),
    ("SIE.DE", "Siemens AG"),
    ("AIR.PA", "Airbus"),
    ("RHM.DE", "Rheinmetall"),
    ("OR.PA", "L'Oreal"),
    ("SU.PA", "Schneider Electric"),
    ("TTE.PA", "TotalEnergies"),
    ("RMS.PA", "Hermes"),
    ("ALV.DE", "Allianz"),
    ("DTE.DE", "Deutsche Telekom"),
    ("IFX.DE", "Infineon"),
    ("MBG.DE", "Mercedes-Benz"),
    ("BMW.DE", "BMW"),
    ("BAS.DE", "BASF"),
    ("ADS.DE", "Adidas"),
    ("MUV2.DE", "Munich Re"),
    ("DB1.DE", "Deutsche Boerse"),
    ("ADYEN.AS", "Adyen"),
    ("INGA.AS", "ING Groep"),
    ("PRX.AS", "Prosus"),
    ("ABI.BR", "AB InBev"),
    ("SAN.MC", "Banco Santander"),
    ("ITX.MC", "Inditex"),
    ("IBE.MC", "Iberdrola"),
    ("BBVA.MC", "BBVA"),
    ("ISP.MI", "Intesa Sanpaolo"),
    ("UCG.MI", "UniCredit"),
    ("RACE.MI", "Ferrari"),
    ("ENEL.MI", "Enel"),
    ("NESN.SW", "Nestle"),
    ("ROG.SW", "Roche"),
    ("NOVN.SW", "Novartis"),
    ("UBSG.SW", "UBS Group"),
    ("ABBN.SW", "ABB"),
    ("CFR.SW", "Richemont"),
    ("AZN.L", "AstraZeneca"),
    ("SHEL.L", "Shell"),
    ("HSBA.L", "HSBC"),
    ("REL.L", "RELX"),
    ("RR.L", "Rolls-Royce"),
    ("BA.L", "BAE Systems"),
    ("VOLV-B.ST", "Volvo"),
    ("ATCO-A.ST", "Atlas Copco"),
    ("INVE-B.ST", "Investor AB"),
    ("EQNR.OL", "Equinor"),
    ("NOKIA.HE", "Nokia"),
    ("EL.PA", "EssilorLuxottica"),
    ("SAF.PA", "Safran"),
    ("AI.PA", "Air Liquide"),
    ("SAN.PA", "Sanofi"),
    ("BNP.PA", "BNP Paribas"),
    ("DHL.DE", "DHL Group"),
    ("VOW3.DE", "Volkswagen"),
    ("MTX.DE", "MTU Aero Engines"),
    ("STMPA.PA", "STMicroelectronics"),
    ("BESI.AS", "BE Semiconductor"),
    ("ASM.AS", "ASM International"),
)


def _finite_float(value: Any, *, allow_zero: bool = False) -> Optional[float]:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    if allow_zero:
        return number if number >= 0 else None
    return number if number > 0 else None


def _compute_rsi(closes: Sequence[float], period: int = 14) -> Optional[float]:
    if len(closes) < period + 1:
        return None
    window = closes[-(period + 1) :]
    gains = 0.0
    losses = 0.0
    for prev, curr in zip(window, window[1:]):
        diff = curr - prev
        if diff > 0:
            gains += diff
        elif diff < 0:
            losses += -diff
    if losses <= 1e-12:
        return 100.0 if gains > 0 else 50.0
    rs = (gains / period) / (losses / period)
    return 100.0 - (100.0 / (1.0 + rs))


def yfinance_eu_batch_bars(
    symbols: Sequence[str],
    *,
    period: str = "6mo",
    chunk_size: int = 35,
) -> Dict[str, List[Dict[str, Any]]]:
    """Download daily OHLCV bars in bounded batches from Yahoo Finance."""
    unique = list(dict.fromkeys(str(s).strip().upper() for s in symbols if str(s or "").strip()))
    if not unique:
        return {}
    try:
        import yfinance as yf
    except ImportError:
        return {}

    out: Dict[str, List[Dict[str, Any]]] = {}
    step = max(1, int(chunk_size))
    for offset in range(0, len(unique), step):
        chunk = unique[offset : offset + step]
        try:
            frame = yf.download(
                tickers=chunk,
                period=period,
                interval="1d",
                group_by="ticker",
                auto_adjust=False,
                progress=False,
                threads=True,
            )
        except Exception as exc:  # noqa: BLE001 - fail-open per batch
            logger.info("[eu-screener] yfinance batch failed offset=%d: %s", offset, exc)
            continue
        if frame is None or getattr(frame, "empty", True):
            continue
        is_multi = hasattr(frame, "columns") and getattr(frame.columns, "nlevels", 1) > 1
        for symbol in chunk:
            try:
                sub = frame[symbol] if is_multi else frame
            except (KeyError, TypeError):
                continue
            bars: List[Dict[str, Any]] = []
            for idx, row in sub.iterrows():
                close = _finite_float(row.get("Close"))
                high = _finite_float(row.get("High")) or close
                low = _finite_float(row.get("Low")) or close
                volume = _finite_float(row.get("Volume"), allow_zero=True)
                if close is None or volume is None:
                    continue
                bars.append({
                    "date": idx.date().isoformat() if hasattr(idx, "date") else str(idx)[:10],
                    "close": close,
                    "high": high if high is not None else close,
                    "low": low if low is not None else close,
                    "volume": volume,
                })
            if bars:
                out[symbol] = bars
    return out


def score_eu_candidate(
    stock_code: str,
    bars: Sequence[Dict[str, Any]],
    *,
    stock_name: Optional[str] = None,
    benchmark_bars: Optional[Sequence[Dict[str, Any]]] = None,
    min_turnover: float = DEFAULT_EU_MIN_TURNOVER,
) -> Optional[Dict[str, Any]]:
    """Score one European stock on trend alignment, breakout, volume surge, and VGK relative strength."""
    code = str(stock_code or "").strip().upper()
    if not code or len(bars) < 15:
        return None

    lookback = min(len(bars), 21)
    closes = [_finite_float(bar.get("close")) for bar in bars]
    highs = [_finite_float(bar.get("high")) or _finite_float(bar.get("close")) for bar in bars]
    volumes = [_finite_float(bar.get("volume"), allow_zero=True) for bar in bars]
    if any(c is None for c in closes[-lookback:]) or any(v is None for v in volumes[-lookback:]):
        return None

    last_close = float(closes[-1])
    prev_close = float(closes[-2])
    last_volume = float(volumes[-1])
    if last_close <= 0 or prev_close <= 0 or last_volume <= 0:
        return None

    daily_return_pct = (last_close / prev_close - 1.0) * 100.0
    turnover = last_close * last_volume
    if turnover < float(min_turnover):
        return None

    prior_volumes = [float(v) for v in volumes[-lookback:-1] if v is not None and v > 0]
    if not prior_volumes:
        return None
    avg_volume = sum(prior_volumes) / len(prior_volumes)
    volume_ratio = last_volume / avg_volume if avg_volume > 0 else 1.0

    is_recent_ipo = len(bars) < 60
    slow_win = 20 if len(closes) >= 20 else 10
    ma5 = sum(float(c) for c in closes[-5:]) / 5.0
    ma_slow = sum(float(c) for c in closes[-slow_win:]) / float(slow_win)
    prev_high = max(float(h) for h in highs[-lookback:-1] if h is not None)
    rsi14 = _compute_rsi([float(c) for c in closes[-20:]], period=14) if len(closes) >= 15 else None

    score = 0.0
    reasons: List[str] = []
    if is_recent_ipo:
        reasons.append(f"🆕 Yeni Halka Arz ({len(bars)}g)")

    ma5_dist_pct = (last_close - ma5) / ma5 * 100.0 if ma5 > 0 else 0.0
    if last_close > ma5 > ma_slow:
        score += 20.0
        reasons.append(f"MA5>MA{slow_win} trend")
        if 0.0 <= ma5_dist_pct <= 3.5:
            score += 10.0
            reasons.append("MA5 yakın kurulum")

    if last_close >= prev_high and volume_ratio >= 1.2 and daily_return_pct > 0:
        score += 20.0
        reasons.append(f"{lookback - 1}g zirve kırılımı")

    if volume_ratio >= 1.3 and daily_return_pct >= 0.0:
        score += min(20.0, round((volume_ratio - 1.0) * 15.0, 1))
        reasons.append(f"hacim {volume_ratio:.1f}x")

    rs_20d_pct: Optional[float] = None
    if benchmark_bars and len(benchmark_bars) >= 20 and len(closes) >= 20:
        b_closes = [_finite_float(b.get("close")) for b in benchmark_bars]
        if b_closes[-1] and b_closes[-20] and closes[-20]:
            stk_20d = (last_close / float(closes[-20]) - 1.0) * 100.0
            bmk_20d = (float(b_closes[-1]) / float(b_closes[-20]) - 1.0) * 100.0
            rs_20d_pct = round(stk_20d - bmk_20d, 2)
            if rs_20d_pct >= 3.0:
                score += min(20.0, round(rs_20d_pct * 1.5, 1))
                reasons.append(f"VGK +{rs_20d_pct:.1f}%")

    if rsi14 is not None:
        if 50.0 <= rsi14 <= 68.0 and last_close >= ma5:
            score += 10.0
            reasons.append(f"RSI {rsi14:.0f}")
        elif rsi14 < 35.0 and daily_return_pct > 0:
            score += 10.0
            reasons.append(f"aşırı satım tepki RSI {rsi14:.0f}")

    if daily_return_pct >= 7.0:
        score -= 15.0
        reasons.append("yüksek günlük prim (-puan)")

    return {
        "stock_code": code,
        "stock_name": str(stock_name or code),
        "score": round(score, 1),
        "close": round(last_close, 4),
        "daily_return_pct": round(daily_return_pct, 2),
        "volume_ratio": round(volume_ratio, 2),
        "turnover": round(turnover, 0),
        "ma5": round(ma5, 4),
        "ma20": round(ma_slow, 4),
        "rsi14": round(rsi14, 1) if rsi14 is not None else None,
        "rs_20d_pct": rs_20d_pct,
        "is_recent_ipo": is_recent_ipo,
        "reasons": reasons,
    }


def screen_eu_stocks(
    *,
    top_n: int = DEFAULT_EU_TOP_N,
    min_score: float = DEFAULT_EU_MIN_SCORE,
    min_turnover: float = DEFAULT_EU_MIN_TURNOVER,
    bars_provider: Optional[Callable[[Sequence[str]], Dict[str, List[Dict[str, Any]]]]] = None,
    universe: Optional[Sequence[Tuple[str, str]]] = None,
) -> Dict[str, Any]:
    """Run Stage-1 European screening over liquid leaders + VGK benchmark."""
    items = list(universe or DEFAULT_EU_UNIVERSE)
    symbols = [sym for sym, _ in items]
    name_map = {sym: name for sym, name in items}
    provider = bars_provider or yfinance_eu_batch_bars

    fetch_symbols = list(dict.fromkeys([*symbols, EU_BENCHMARK_SYMBOL]))
    try:
        bars_by_symbol = provider(fetch_symbols) if fetch_symbols else {}
    except Exception as exc:  # noqa: BLE001 - fail-open
        logger.info("[eu-screener] bars provider failed: %s", exc)
        bars_by_symbol = {}

    benchmark_bars = bars_by_symbol.get(EU_BENCHMARK_SYMBOL)
    qualified: List[Dict[str, Any]] = []
    evaluated_count = 0
    for symbol in symbols:
        bars = bars_by_symbol.get(symbol)
        if not bars:
            continue
        evaluated_count += 1
        candidate = score_eu_candidate(
            symbol,
            bars,
            stock_name=name_map.get(symbol, symbol),
            benchmark_bars=benchmark_bars,
            min_turnover=min_turnover,
        )
        if candidate is None:
            continue
        if candidate["score"] >= float(min_score) and candidate["reasons"]:
            qualified.append(candidate)

    qualified.sort(key=lambda item: (-item["score"], -item["turnover"], item["stock_code"]))
    safe_top = max(1, int(top_n))
    selected = qualified[:safe_top]
    return {
        "universe_count": len(symbols),
        "evaluated_count": evaluated_count,
        "qualified_count": len(qualified),
        "top_n": safe_top,
        "selected_codes": [item["stock_code"] for item in selected],
        "candidates": selected,
    }


def format_eu_screener_report(result: Dict[str, Any]) -> str:
    """Plain-text (Turkish) summary of the daily European screener selection."""
    candidates = result.get("candidates") or []
    lines = [
        f"🇪🇺 Avrupa Günlük Tarama Özeti (evren: {result.get('universe_count', 0)}, "
        f"veri alınan: {result.get('evaluated_count', 0)}, "
        f"eşik üstü: {result.get('qualified_count', 0)}, seçilen: {len(candidates)})"
    ]
    if not candidates:
        lines.append("Eşiği geçen aday bulunamadı.")
        return "\n".join(lines)
    for rank, item in enumerate(candidates, start=1):
        reasons = ", ".join(item.get("reasons") or [])
        lines.append(
            f"{rank}. {item['stock_code']} ({item.get('stock_name', '')}) — puan {item['score']:.0f} | "
            f"kapanış {item['close']:,.2f} ({item['daily_return_pct']:+.2f}%) | "
            f"hacim {item['volume_ratio']:.1f}x | {reasons}"
        )
    lines.append("Not: Tarama yalnızca derin analiz adaylarını seçer; yatırım tavsiyesi değildir.")
    return "\n".join(lines)


__all__ = [
    "DEFAULT_EU_MIN_SCORE",
    "DEFAULT_EU_MIN_TURNOVER",
    "DEFAULT_EU_TOP_N",
    "DEFAULT_EU_UNIVERSE",
    "EU_BENCHMARK_SYMBOL",
    "format_eu_screener_report",
    "score_eu_candidate",
    "screen_eu_stocks",
    "yfinance_eu_batch_bars",
]
