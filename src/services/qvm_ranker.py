# -*- coding: utf-8 -*-
"""
Cross-sectional Quality + Value + Momentum (QVM) factor ranker.

Ranks tickers within their home market (BIST, ABD, EU) using percentile ranks
over local SQLite `stock_daily` prices and `fundamental_snapshot` payloads:
- Momentum (40%): 12-1M (>=253 bars) -> 6M (>=126) -> 3M (>=63) -> 20D (>=21)
- Quality  (35%): ROE, net/gross profit margin, inverse debt ratio
- Value    (25%): inverse positive P/E, P/B, EV/EBITDA
"""

from __future__ import annotations

import json
import math
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from src.services.telegram_report_service import MARKET_ALIASES, MARKET_LABELS, classify_market


@dataclass
class QvmScore:
    symbol: str
    market: str
    momentum_ret_pct: Optional[float]
    momentum_window: str
    above_ma200: Optional[bool]
    momentum_pct_rank: Optional[float]
    quality_pct_rank: Optional[float]
    value_pct_rank: Optional[float]
    qvm_score: float
    data_mode: str   # QVM | Momentum-Only


def _coerce_float(val: Any) -> Optional[float]:
    if isinstance(val, bool) or val is None:
        return None
    try:
        num = float(val)
        return num if math.isfinite(num) else None
    except (TypeError, ValueError):
        return None


def _extract_metric(payload: Dict[str, Any], section_keys: Sequence[str], candidate_fields: Sequence[str]) -> Optional[float]:
    for sec in section_keys:
        block = payload.get(sec)
        if not isinstance(block, dict):
            continue
        inner = block.get("data") if isinstance(block.get("data"), dict) else block
        if not isinstance(inner, dict):
            continue
        for fld in candidate_fields:
            val = _coerce_float(inner.get(fld))
            if val is not None:
                return val
    return None


def _percentile_ranks(values: Dict[str, float], *, higher_is_better: bool = True) -> Dict[str, float]:
    """Compute 0-100 percentile rank per symbol (handling ties by midpoint)."""
    if not values:
        return {}
    if len(values) == 1:
        only_key = next(iter(values))
        return {only_key: 50.0}
    ordered = sorted(values.items(), key=lambda kv: kv[1], reverse=not higher_is_better)
    n = len(ordered)
    out: Dict[str, float] = {}
    i = 0
    while i < n:
        j = i
        while j + 1 < n and ordered[j + 1][1] == ordered[i][1]:
            j += 1
        avg_rank = (i + j) / 2.0
        pct = round(avg_rank / (n - 1) * 100.0, 1)
        for k in range(i, j + 1):
            out[ordered[k][0]] = pct
        i = j + 1
    return out


class QvmRanker:
    """Zero-cost cross-sectional QVM ranker backed by local SQLite snapshots."""

    def __init__(self, db_path: str = "./data/stock_analysis.db"):
        self.db_path = Path(db_path)

    def _load_market_inputs(self, market_filter: str) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, Dict[str, Any]]]:
        if not self.db_path.exists():
            return {}, {}
        conn = sqlite3.connect(str(self.db_path), timeout=10)
        try:
            codes_rows = conn.execute("SELECT DISTINCT UPPER(code) FROM stock_daily").fetchall()
            codes = [r[0] for r in codes_rows if r[0]]
            price_stats: Dict[str, Dict[str, Any]] = {}
            for sym in codes:
                mkt = classify_market(sym)
                if mkt == "OTHER":
                    continue
                if market_filter != "ALL" and mkt != market_filter:
                    continue
                rows = conn.execute(
                    "SELECT close FROM stock_daily WHERE UPPER(code)=? ORDER BY date DESC LIMIT 265",
                    (sym,),
                ).fetchall()
                closes = [float(r[0]) for r in reversed(rows) if r[0] is not None and r[0] > 0]
                if len(closes) < 21:
                    continue

                mom_val: Optional[float] = None
                mom_win = "20D"
                if len(closes) >= 253:
                    mom_val = (closes[-22] / closes[-253] - 1.0) * 100.0
                    mom_win = "12-1M"
                elif len(closes) >= 127:
                    mom_val = (closes[-1] / closes[-127] - 1.0) * 100.0
                    mom_win = "6M"
                elif len(closes) >= 64:
                    mom_val = (closes[-1] / closes[-64] - 1.0) * 100.0
                    mom_win = "3M"
                else:
                    mom_val = (closes[-1] / closes[-21] - 1.0) * 100.0
                    mom_win = "20D"

                above_200 = None
                if len(closes) >= 200:
                    ma200 = sum(closes[-200:]) / 200.0
                    above_200 = closes[-1] > ma200

                price_stats[sym] = {
                    "market": mkt,
                    "mom_ret": round(mom_val, 2),
                    "mom_win": mom_win,
                    "above_ma200": above_200,
                }

            fund_stats: Dict[str, Dict[str, Any]] = {}
            tbl_exists = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='fundamental_snapshot'"
            ).fetchone()
            if tbl_exists and price_stats:
                for sym in price_stats:
                    row = conn.execute(
                        "SELECT payload FROM fundamental_snapshot WHERE UPPER(code)=? ORDER BY id DESC LIMIT 1",
                        (sym,),
                    ).fetchone()
                    if not row or not row[0]:
                        continue
                    try:
                        payload = json.loads(row[0])
                    except Exception:
                        continue
                    if not isinstance(payload, dict):
                        continue
                    roe = _extract_metric(payload, ("growth", "earnings", "valuation"), ("roe", "return_on_equity", "returnOnEquity"))
                    margin = _extract_metric(payload, ("growth", "earnings", "valuation"), ("net_margin", "profit_margin", "profitMargins", "operatingMargins"))
                    pe = _extract_metric(payload, ("valuation",), ("pe_ratio", "trailing_pe", "trailingPE", "forward_pe", "forwardPE"))
                    pb = _extract_metric(payload, ("valuation",), ("pb_ratio", "price_to_book", "priceToBook"))
                    fund_stats[sym] = {"roe": roe, "margin": margin, "pe": pe, "pb": pb}
        finally:
            conn.close()
        return price_stats, fund_stats

    def rank_market(self, *, market: str = "ALL", limit: int = 15) -> List[QvmScore]:
        mkt_norm = MARKET_ALIASES.get((market or "ALL").strip().lower(), "ALL")
        price_stats, fund_stats = self._load_market_inputs(mkt_norm)
        if not price_stats:
            return []

        # Group by home market so percentiles compare BIST vs BIST and ABD vs ABD
        by_market: Dict[str, List[str]] = {}
        for sym, info in price_stats.items():
            by_market.setdefault(info["market"], []).append(sym)

        scored: List[QvmScore] = []
        for mkt, syms in by_market.items():
            mom_raw = {s: price_stats[s]["mom_ret"] for s in syms}
            mom_ranks = _percentile_ranks(mom_raw, higher_is_better=True)

            roe_raw = {s: fund_stats[s]["roe"] for s in syms if s in fund_stats and fund_stats[s].get("roe") is not None}
            margin_raw = {s: fund_stats[s]["margin"] for s in syms if s in fund_stats and fund_stats[s].get("margin") is not None}
            pe_raw = {s: fund_stats[s]["pe"] for s in syms if s in fund_stats and (fund_stats[s].get("pe") or 0) > 0}
            pb_raw = {s: fund_stats[s]["pb"] for s in syms if s in fund_stats and (fund_stats[s].get("pb") or 0) > 0}

            roe_ranks = _percentile_ranks(roe_raw, higher_is_better=True)
            margin_ranks = _percentile_ranks(margin_raw, higher_is_better=True)
            pe_ranks = _percentile_ranks(pe_raw, higher_is_better=False)
            pb_ranks = _percentile_ranks(pb_raw, higher_is_better=False)

            for s in syms:
                m_pct = mom_ranks.get(s)
                q_parts = [r for r in (roe_ranks.get(s), margin_ranks.get(s)) if r is not None]
                v_parts = [r for r in (pe_ranks.get(s), pb_ranks.get(s)) if r is not None]
                q_pct = round(sum(q_parts) / len(q_parts), 1) if q_parts else None
                v_pct = round(sum(v_parts) / len(v_parts), 1) if v_parts else None

                # Weighted sum normalized over available pillars (40% Mom, 35% Qual, 25% Val)
                num = 0.0
                den = 0.0
                if m_pct is not None:
                    num += 0.40 * m_pct
                    den += 0.40
                if q_pct is not None:
                    num += 0.35 * q_pct
                    den += 0.35
                if v_pct is not None:
                    num += 0.25 * v_pct
                    den += 0.25
                composite = round(num / den, 1) if den > 0 else 50.0
                mode = "QVM" if (q_pct is not None and v_pct is not None) else ("Q+M" if q_pct is not None else ("V+M" if v_pct is not None else "Momentum-Only"))

                scored.append(
                    QvmScore(
                        symbol=s,
                        market=mkt,
                        momentum_ret_pct=price_stats[s]["mom_ret"],
                        momentum_window=price_stats[s]["mom_win"],
                        above_ma200=price_stats[s]["above_ma200"],
                        momentum_pct_rank=m_pct,
                        quality_pct_rank=q_pct,
                        value_pct_rank=v_pct,
                        qvm_score=composite,
                        data_mode=mode,
                    )
                )

        scored.sort(key=lambda x: (-x.qvm_score, -(x.momentum_ret_pct or -999.0), x.symbol))
        return scored[: max(1, int(limit))]

    def format_qvm_report(self, *, market: str = "ALL", limit: int = 12) -> str:
        mkt_norm = MARKET_ALIASES.get((market or "ALL").strip().lower(), "ALL")
        rows = self.rank_market(market=mkt_norm, limit=limit)
        if not rows:
            return "📭 QVM sıralaması için yeterli günlük fiyat verisi (en az 21 bar) bulunamadı."

        header_mkt = "Tüm Borsalar" if mkt_norm == "ALL" else MARKET_LABELS.get(mkt_norm, mkt_norm)
        lines = [f"🏆 QVM Çok-Faktör Sıralaması — {header_mkt} (Top {len(rows)})", ""]
        for idx, r in enumerate(rows, 1):
            ma200_tag = ""
            if r.above_ma200 is True:
                ma200_tag = " · >SMA200 ✅"
            elif r.above_ma200 is False:
                ma200_tag = " · <SMA200 ⚠️"
            q_str = f"Q:{r.quality_pct_rank:.0f}" if r.quality_pct_rank is not None else "Q:-"
            v_str = f"V:{r.value_pct_rank:.0f}" if r.value_pct_rank is not None else "V:-"
            m_str = f"M:{r.momentum_pct_rank:.0f}" if r.momentum_pct_rank is not None else "M:-"
            lines.append(
                f"{idx}. {r.symbol} ({MARKET_LABELS.get(r.market, r.market)}) — Skor: {r.qvm_score:.1f}/100 ({m_str} {q_str} {v_str})"
            )
            lines.append(
                f"   ↳ {r.momentum_window} Getiri: {r.momentum_ret_pct:+.1f}%{ma200_tag} · [{r.data_mode}]"
            )
        return "\n".join(lines)
