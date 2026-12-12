# -*- coding: utf-8 -*-
"""Strategy Research v6 lab: Tri-Region (US + Europe + Minimal USD-Gated BIST) Safe Core vs US-Only Control.

Evaluates ``V6_TRI_REGION_SAFE_CORE`` and ``V6_US_ONLY_SAFE_CONTROL`` on a unified
USD price matrix across 2008-2026 using the exact same 5 gates as v3/v4/v5
(multi-era consistency, 5/25 bps cost stress, 2008 & 2022 crisis protection,
±20 % parameter plateau, and orthogonality/blend value-add vs Meta-Portfolio A),
and reports regional allocation diagnostics plus Midas / IBKR UCITS / TEFAS
execution tables.
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd

from src.quant.data_loader import (
    DEFAULT_CACHE_DIR,
    MACRO_V3_UNIVERSE,
    load_universe_closes,
)
from src.quant.research_lab import (
    EVAL_START_DATE,
    PRIOR_TOURNAMENT_TRIALS,
    ResearchV3Gate,
    _compute_meta_a_reference_returns,
    _evaluate_candidate_single,
)
from src.quant.strategies.research_v6 import (
    TRI_REGION_V6_RAW_UNIVERSE,
    V6_BIST_USD_ASSETS,
    V6_BIST_USD_MAP,
    V6_EUROPE_ASSETS,
    V6_EXECUTION_EQUIVALENTS,
    V6_SAFE_ASSET,
    V6_US_CORE_ASSETS,
    build_v6_research_candidates,
    prepare_tri_region_usd_prices,
)

logger = logging.getLogger(__name__)

DEFAULT_RESEARCH_V6_JSON = DEFAULT_CACHE_DIR / "research_v6_latest.json"
DEFAULT_RESEARCH_V6_REPORT = Path("docs") / "STRATEGY_RESEARCH_V6_REPORT.md"
V3_TRIALS = 3
V4_TRIALS = 2
V5_TRIALS = 2
MIN_SHARPE_EDGE = 0.05

_USD_TO_RAW_BIST = {v: k for k, v in V6_BIST_USD_MAP.items()}


def load_tri_region_v6_closes(
    *,
    start_date: str = "2007-01-01",
    cache_dir: Optional[Path] = None,
    force_refresh: bool = False,
) -> pd.DataFrame:
    """Load raw closes for the Tri-Region v6 + Meta-A reference symbols in an isolated cache."""
    tickers = tuple(dict.fromkeys([*TRI_REGION_V6_RAW_UNIVERSE, *MACRO_V3_UNIVERSE]))
    return load_universe_closes(
        "tri_region_v6",
        tickers,
        start_date=start_date,
        cache_dir=cache_dir,
        force_refresh=force_refresh,
    )


def regional_sleeve_diagnostics(weights: pd.DataFrame) -> Dict[str, Any]:
    """Compute average and active regional sleeve shares (US, Europe, BIST, BIL cash) since 2008."""
    if weights is None or weights.empty:
        return {"available": False}
    held = weights.shift(1).fillna(0.0)
    held = held.loc[held.index >= pd.Timestamp(EVAL_START_DATE)]
    if held.empty:
        return {"available": False}

    us_cols = [c for c in V6_US_CORE_ASSETS if c in held.columns]
    eu_cols = [c for c in V6_EUROPE_ASSETS if c in held.columns]
    tr_cols = [c for c in V6_BIST_USD_ASSETS if c in held.columns]
    safe_col = V6_SAFE_ASSET if V6_SAFE_ASSET in held.columns else None

    us_s = held[us_cols].sum(axis=1) if us_cols else pd.Series(0.0, index=held.index)
    eu_s = held[eu_cols].sum(axis=1) if eu_cols else pd.Series(0.0, index=held.index)
    tr_s = held[tr_cols].sum(axis=1) if tr_cols else pd.Series(0.0, index=held.index)
    cash_s = held[safe_col] if safe_col else pd.Series(0.0, index=held.index)

    latest_raw = weights.iloc[-1]
    latest_weights: Dict[str, float] = {}
    for col, val in latest_raw.items():
        w_pct = round(float(val) * 100.0, 2)
        if w_pct > 0.01:
            display = _USD_TO_RAW_BIST.get(str(col), str(col))
            latest_weights[display] = w_pct

    return {
        "available": True,
        "avg_us_core_pct": round(float(us_s.mean()) * 100.0, 2),
        "avg_europe_pct": round(float(eu_s.mean()) * 100.0, 2),
        "avg_bist_pct": round(float(tr_s.mean()) * 100.0, 2),
        "avg_cash_bil_pct": round(float(cash_s.mean()) * 100.0, 2),
        "europe_active_days_pct": round(float((eu_s > 0.001).mean()) * 100.0, 1),
        "bist_active_days_pct": round(float((tr_s > 0.001).mean()) * 100.0, 1),
        "max_europe_weight_pct": round(float(eu_s.max()) * 100.0, 2),
        "max_bist_weight_pct": round(float(tr_s.max()) * 100.0, 2),
        "latest_date": weights.index[-1].strftime("%Y-%m-%d"),
        "latest_target_weights_pct": dict(sorted(latest_weights.items(), key=lambda kv: -kv[1])),
    }


def _compare_tri_region_vs_control(tri: Dict[str, Any], ctrl: Dict[str, Any]) -> Dict[str, Any]:
    def pick(res: Dict[str, Any]) -> Dict[str, Any]:
        full = res.get("full_2008_plus") or {}
        stress = res.get("cost_stress") or {}
        years = res.get("calendar_years") or {}
        yearly = years.get("yearly") or {}
        return {
            "cagr_pct": full.get("cagr_pct"),
            "excess_sharpe_5bps": (stress.get("5bps") or {}).get("excess_sharpe"),
            "excess_sharpe_25bps": (stress.get("25bps") or {}).get("excess_sharpe"),
            "max_drawdown_pct": full.get("max_drawdown_pct"),
            "return_2008_pct": (yearly.get("2008") or {}).get("return_pct"),
            "return_2022_pct": (yearly.get("2022") or {}).get("return_pct"),
            "verdict": res.get("verdict"),
        }

    a, b = pick(tri), pick(ctrl)
    edge5 = (a["excess_sharpe_5bps"] or 0.0) - (b["excess_sharpe_5bps"] or 0.0)
    edge25 = (a["excess_sharpe_25bps"] or 0.0) - (b["excess_sharpe_25bps"] or 0.0)
    passes_gates = tri.get("verdict") == "PROMOTE_TO_FORWARD_PAPER"
    beats_strict_edge = passes_gates and edge5 >= MIN_SHARPE_EDGE and edge25 >= MIN_SHARPE_EDGE
    # Also track non-inferiority: passes all 5 gates and stays within -0.03 Sharpe of US-only while diversifying
    non_inferior_diversifier = passes_gates and edge5 >= -0.03 and edge25 >= -0.03

    reasons: List[str] = []
    if not passes_gates:
        reasons.append(
            f"3-Bölgeli aday kapılardan geçemedi ({', '.join(tri.get('failed_gates') or []) or 'veri yok'})."
        )
    if edge5 < MIN_SHARPE_EDGE:
        reasons.append(f"5 bps'de BIL üstü Sharpe farkı {edge5:+.2f} (katı üstünlük eşiği ≥ +{MIN_SHARPE_EDGE:.2f}).")
    if edge25 < MIN_SHARPE_EDGE:
        reasons.append(f"25 bps'de BIL üstü Sharpe farkı {edge25:+.2f} (katı üstünlük eşiği ≥ +{MIN_SHARPE_EDGE:.2f}).")

    return {
        "tri_region": a,
        "us_only_control": b,
        "excess_sharpe_edge_5bps": round(edge5, 2),
        "excess_sharpe_edge_25bps": round(edge25, 2),
        "passes_all_5_gates": bool(passes_gates),
        "tri_region_strict_sharpe_win": bool(beats_strict_edge),
        "tri_region_safe_diversifier": bool(non_inferior_diversifier),
        "reasons": reasons,
    }


def run_strategy_research_v6(
    *,
    prices: Optional[pd.DataFrame] = None,
    meta_a_returns: Optional[pd.Series] = None,
    cache_dir: Optional[Path] = None,
    force_refresh: bool = False,
    run_plateau: bool = True,
    gate: ResearchV3Gate = ResearchV3Gate(),
    save_outputs: bool = True,
    json_path: Optional[Path] = None,
    report_path: Optional[Path] = None,
    write_report: bool = True,
) -> Dict[str, Any]:
    """Evaluate the v6 Tri-Region Safe Core candidate against its US-Only Safe Core control."""
    raw_frame = (
        prices
        if prices is not None
        else load_tri_region_v6_closes(cache_dir=cache_dir, force_refresh=force_refresh)
    )
    usd_frame = prepare_tri_region_usd_prices(raw_frame)
    if usd_frame is None or usd_frame.empty or "BIL" not in usd_frame.columns or "SPY" not in usd_frame.columns:
        raise RuntimeError("v6 USD fiyat matrisi (SPY, BIL ve bölgesel varlıklar) oluşturulamadı.")

    # Preserve extra MACRO_V3 columns on a copy for Meta-A reference if needed
    ref_source = raw_frame.reindex(usd_frame.index).ffill()
    rf = usd_frame["BIL"].pct_change()
    spy = usd_frame["SPY"].pct_change()
    meta_ref = meta_a_returns if meta_a_returns is not None else _compute_meta_a_reference_returns(ref_source)

    candidates = build_v6_research_candidates()
    n_trials = PRIOR_TOURNAMENT_TRIALS + V3_TRIALS + V4_TRIALS + V5_TRIALS + len(candidates)

    results: List[Dict[str, Any]] = []
    for cand in candidates:
        ev = _evaluate_candidate_single(
            cand,
            usd_frame,
            rf,
            spy_returns=spy,
            meta_a_returns=meta_ref,
            n_trials=n_trials,
            run_plateau=run_plateau,
            gate=gate,
        )
        ev["regional_sleeves"] = regional_sleeve_diagnostics(cand.builder(usd_frame))
        results.append(ev)

    by_id = {r["strategy_id"]: r for r in results}
    comparison = _compare_tri_region_vs_control(
        by_id["V6_TRI_REGION_SAFE_CORE"],
        by_id["V6_US_ONLY_SAFE_CONTROL"],
    )
    payload: Dict[str, Any] = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "eval_start_date": EVAL_START_DATE,
        "data_start": usd_frame.index[0].strftime("%Y-%m-%d"),
        "data_end": usd_frame.index[-1].strftime("%Y-%m-%d"),
        "cumulative_trials_n": n_trials,
        "gate_thresholds": asdict(gate),
        "promoted_ids": [r["strategy_id"] for r in results if r.get("verdict") == "PROMOTE_TO_FORWARD_PAPER"],
        "candidates": results,
        "tri_region_vs_control": comparison,
        "execution_equivalents": list(V6_EXECUTION_EQUIVALENTS),
    }

    if save_outputs:
        target = Path(json_path or DEFAULT_RESEARCH_V6_JSON)
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=str(target.parent), prefix=".res_v6_", suffix=".json")
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2, default=str)
        os.replace(tmp, target)
        if write_report:
            md = Path(report_path or DEFAULT_RESEARCH_V6_REPORT)
            md.parent.mkdir(parents=True, exist_ok=True)
            md.write_text(format_research_v6_markdown(payload), encoding="utf-8")
    return payload


def _fmt(value: Any, suffix: str = "", signed: bool = True, digits: int = 2) -> str:
    if value is None:
        return "—"
    return f"{float(value):+.{digits}f}{suffix}" if signed else f"{float(value):.{digits}f}{suffix}"


def format_research_v6_markdown(payload: Dict[str, Any]) -> str:
    """Turkish report: Tri-Region Safe Core vs US-Only Control, 5 gates, regional diagnostics & broker table."""
    cmp_ = payload.get("tri_region_vs_control") or {}
    tri, ctrl = cmp_.get("tri_region") or {}, cmp_.get("us_only_control") or {}
    cands = {c["strategy_id"]: c for c in payload.get("candidates") or []}
    tri_diag = (cands.get("V6_TRI_REGION_SAFE_CORE") or {}).get("regional_sleeves") or {}
    latest_w = tri_diag.get("latest_target_weights_pct") or {}
    latest_str = (
        " · ".join(f"`{sym}` %{w:.1f}" for sym, w in latest_w.items())
        if latest_w
        else "`BIL` %100.0"
    )

    lines = [
        "# Strateji Araştırması v6 — 3-Bölgeli Güvenli Çekirdek (ABD + Avrupa + Minimal USD-Kapılı BIST)",
        "",
        f"> **Oluşturulma:** {payload.get('generated_at')} · **Veri:** {payload.get('data_start')} → {payload.get('data_end')} "
        f"· **Değerlendirme:** {payload.get('eval_start_date')}+ · **Kümülatif deneme sayısı:** {payload.get('cumulative_trials_n')}",
        "",
        "Kullanıcının **ABD + Avrupa + çok minimal/güvenli BIST** hedefi için önceden kayıtlı tek değişkenli deney: "
        "ABD Güvenli Çekirdeğine (`SPY, USMV, IEF, SHY, GLD, UUP` + `BIL` nakit kalkanı) likit Avrupa ETF çekirdeği "
        "(`VGK, EZU`, toplam tavan `%25`) ve yalnızca `XU100` **dolar bazında** (`XU100.IS / TRY=X`) `SMA200` üstünde ve "
        "12 aylık getirisi `BIL` üstündeyken açılan 4 BIST kale hissesi (`THYAO.IS, FROTO.IS, ASELS.IS, BIMAS.IS`, "
        "toplam tavan `%15`, tek hisse tavanı `%5`) eklendi. Tüm BIST fiyatları `TRY=X` ile gerçek USD bazına çevrildi.",
        "",
        "## 1. Ana Karşılaştırma ve Kapı Kararı",
        "",
        f"- **5/5 anti-overfitting kapısından geçti mi?** `{'EVET' if cmp_.get('passes_all_5_gates') else 'HAYIR'}`",
        f"- **ABD kontrol grubuna göre katı Sharpe üstünlüğü (+0.05) sağladı mı?** `{'EVET' if cmp_.get('tri_region_strict_sharpe_win') else 'HAYIR'}`",
        f"- **Güvenli bölgesel çeşitlendirici (5/5 kapı + Sharpe kaybı ≤ 0.03) kriterini sağladı mı?** `{'EVET' if cmp_.get('tri_region_safe_diversifier') else 'HAYIR'}`",
    ]
    for reason in cmp_.get("reasons") or []:
        lines.append(f"  - {reason}")

    lines.extend([
        "",
        "| Metrik (USD Bazlı, 2008+) | v6 3-Bölgeli Güvenli Çekirdek | v6 Yalnızca-ABD Kontrol |",
        "| :--- | ---: | ---: |",
        f"| 5 Kapı Kararı | `{tri.get('verdict')}` | `{ctrl.get('verdict')}` |",
        f"| CAGR (Yıllık Bileşik, USD) | {_fmt(tri.get('cagr_pct'), '%')} | {_fmt(ctrl.get('cagr_pct'), '%')} |",
        f"| BIL üstü Sharpe (5 bps) | {_fmt(tri.get('excess_sharpe_5bps'))} | {_fmt(ctrl.get('excess_sharpe_5bps'))} |",
        f"| BIL üstü Sharpe (25 bps) | {_fmt(tri.get('excess_sharpe_25bps'))} | {_fmt(ctrl.get('excess_sharpe_25bps'))} |",
        f"| En Büyük Düşüş (MaxDD) | {_fmt(tri.get('max_drawdown_pct'), '%')} | {_fmt(ctrl.get('max_drawdown_pct'), '%')} |",
        f"| 2008 Küresel Kriz Getirisi | {_fmt(tri.get('return_2008_pct'), '%')} | {_fmt(ctrl.get('return_2008_pct'), '%')} |",
        f"| 2022 Faiz/Enflasyon Şoku Getirisi | {_fmt(tri.get('return_2022_pct'), '%')} | {_fmt(ctrl.get('return_2022_pct'), '%')} |",
        "",
        "## 2. Bölgesel Dağılım Tanıları ve Güncel Öneri",
        "",
        f"- **2008–2026 ortalama ağırlıklar:** ABD Çekirdek `%{tri_diag.get('avg_us_core_pct', 0):.1f}` · "
        f"Avrupa `%{tri_diag.get('avg_europe_pct', 0):.1f}` (aktif gün `%{tri_diag.get('europe_active_days_pct', 0):.1f}`) · "
        f"BIST Minimal `%{tri_diag.get('avg_bist_pct', 0):.1f}` (USD kapısı açık gün `%{tri_diag.get('bist_active_days_pct', 0):.1f}`) · "
        f"Nakit Kalkan (`BIL`) `%{tri_diag.get('avg_cash_bil_pct', 0):.1f}`",
        f"- **Son kapanış (`{tri_diag.get('latest_date', '—')}`) hedef dağılımı:** {latest_str}",
        "",
        "## 3. Aracı Kurum Uygulama Haritası (Midas · IBKR UCITS · TEFAS)",
        "",
        "| Rol / Dilim | Midas (ABD + BIST) | IBKR (Avrupa UCITS — Vergi Avantajlı) | TEFAS / Midas Fon (TL) |",
        "| :--- | :--- | :--- | :--- |",
    ])
    for row in payload.get("execution_equivalents") or []:
        lines.append(
            f"| {row['role']} | `{row['midas_symbol']}` | `{row['ibkr_ucits']}` | {row['tefas_category']} |"
        )
    lines.append("")
    return "\n".join(lines)
