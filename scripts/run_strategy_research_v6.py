#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Run Strategy Research v6: Tri-Region (US + Europe + Minimal USD-Gated BIST) Safe Core vs US-Only Control."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.quant.research_v6_lab import (  # noqa: E402
    DEFAULT_RESEARCH_V6_JSON,
    DEFAULT_RESEARCH_V6_REPORT,
    run_strategy_research_v6,
)

DEFAULT_LOCAL_RESEARCH_V6_REPORT = Path("data") / "reports" / "STRATEGY_RESEARCH_V6_REPORT.md"


def main() -> int:
    parser = argparse.ArgumentParser(description="Strateji Araştırması v6 — 3-Bölgeli Güvenli Çekirdek vs ABD Kontrol")
    parser.add_argument("--refresh", action="store_true", help="Fiyat önbelleğini yeniden indir")
    parser.add_argument("--skip-plateau", action="store_true", help="±%%20 komşuluk testini atla")
    parser.add_argument("--output-json", type=str, default=str(DEFAULT_RESEARCH_V6_JSON))
    parser.add_argument(
        "--output-md",
        type=str,
        default=None,
        help="Markdown rapor yolu (varsayılan: data/reports/STRATEGY_RESEARCH_V6_REPORT.md; --publish ile docs/)",
    )
    parser.add_argument(
        "--publish",
        action="store_true",
        help="Raporu git tarafından izlenen docs/STRATEGY_RESEARCH_V6_REPORT.md dosyasına da yaz",
    )
    args = parser.parse_args()

    md_target = (
        Path(args.output_md)
        if args.output_md
        else (DEFAULT_RESEARCH_V6_REPORT if args.publish else DEFAULT_LOCAL_RESEARCH_V6_REPORT)
    )

    payload = run_strategy_research_v6(
        force_refresh=args.refresh,
        run_plateau=not args.skip_plateau,
        json_path=Path(args.output_json),
        report_path=md_target,
    )
    cmp_ = payload["tri_region_vs_control"]
    tri, ctrl = cmp_["tri_region"], cmp_["us_only_control"]
    cands = {c["strategy_id"]: c for c in payload.get("candidates") or []}
    diag = (cands.get("V6_TRI_REGION_SAFE_CORE") or {}).get("regional_sleeves") or {}

    print(f"=== Strateji Araştırması v6 ({payload['data_start']} -> {payload['data_end']}) ===")
    print(
        f"3-Bölgeli: {tri['verdict']} | CAGR {tri['cagr_pct']:+.2f}% | "
        f"BIL üstü Sharpe 5/25bps {tri['excess_sharpe_5bps']:+.2f}/{tri['excess_sharpe_25bps']:+.2f} | "
        f"MaxDD {tri['max_drawdown_pct']:.2f}% | 2008 {tri['return_2008_pct']:+.1f}% | 2022 {tri['return_2022_pct']:+.1f}%"
    )
    print(
        f"ABD Ktrl:  {ctrl['verdict']} | CAGR {ctrl['cagr_pct']:+.2f}% | "
        f"BIL üstü Sharpe 5/25bps {ctrl['excess_sharpe_5bps']:+.2f}/{ctrl['excess_sharpe_25bps']:+.2f} | "
        f"MaxDD {ctrl['max_drawdown_pct']:.2f}% | 2008 {ctrl['return_2008_pct']:+.1f}% | 2022 {ctrl['return_2022_pct']:+.1f}%"
    )
    print(
        f"Ortalama ağırlıklar: ABD %{diag.get('avg_us_core_pct', 0):.1f} | "
        f"Avrupa %{diag.get('avg_europe_pct', 0):.1f} | "
        f"BIST %{diag.get('avg_bist_pct', 0):.1f} (aktif %{diag.get('bist_active_days_pct', 0):.1f}) | "
        f"BIL %{diag.get('avg_cash_bil_pct', 0):.1f}"
    )
    print(f"Son hedef ağırlıklar ({diag.get('latest_date')}): {diag.get('latest_target_weights_pct')}")
    print(f"5/5 kapı geçti mi? {'EVET' if cmp_['passes_all_5_gates'] else 'HAYIR'} | Katı Sharpe üstünlüğü? {'EVET' if cmp_['tri_region_strict_sharpe_win'] else 'HAYIR'}")
    for reason in cmp_.get("reasons") or []:
        print(f"  - {reason}")
    print(f"Rapor: {md_target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
