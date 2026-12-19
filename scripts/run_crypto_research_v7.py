"""Run Strategy Research v7: crypto signal methods, coin universe and the TUT (no-trade zone) question."""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.quant.crypto_research_v7 import (  # noqa: E402
    DEFAULT_RESEARCH_V7_JSON,
    DEFAULT_RESEARCH_V7_REPORT,
    format_research_v7_markdown,
    run_crypto_research_v7,
)

DEFAULT_LOCAL_RESEARCH_V7_REPORT = Path("data") / "reports" / "STRATEGY_RESEARCH_V7_REPORT.md"


def main() -> int:
    parser = argparse.ArgumentParser(description="Strateji Araştırması v7 — Kripto sinyal yöntemleri, coin evreni ve TUT")
    parser.add_argument("--refresh", action="store_true", help="Binance ve BIL fiyat önbelleğini yeniden indir")
    parser.add_argument("--skip-plateau", action="store_true", help="Komşu parametre (G4) testini atla")
    parser.add_argument("--output-json", type=str, default=str(DEFAULT_RESEARCH_V7_JSON))
    parser.add_argument(
        "--output-md",
        type=str,
        default=None,
        help="Markdown rapor yolu (varsayılan: data/reports/STRATEGY_RESEARCH_V7_REPORT.md; --publish ile docs/)",
    )
    parser.add_argument(
        "--publish",
        action="store_true",
        help="Raporu git tarafından izlenen docs/STRATEGY_RESEARCH_V7_REPORT.md dosyasına yaz",
    )
    parser.add_argument("--render-only", action="store_true", help="Yeniden hesaplamadan mevcut JSON'dan raporu üret")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")

    md_target = (
        Path(args.output_md)
        if args.output_md
        else (DEFAULT_RESEARCH_V7_REPORT if args.publish else DEFAULT_LOCAL_RESEARCH_V7_REPORT)
    )
    if args.render_only:
        payload = json.loads(Path(args.output_json).read_text(encoding="utf-8"))
        md_target.parent.mkdir(parents=True, exist_ok=True)
        md_target.write_text(format_research_v7_markdown(payload), encoding="utf-8")
    else:
        payload = run_crypto_research_v7(
            force_refresh=args.refresh,
            run_plateau=not args.skip_plateau,
            json_path=Path(args.output_json),
            report_path=md_target,
        )

    res = payload["results"]
    print(f"=== Strateji Araştırması v7 ({payload['data_start']} -> {payload['data_end']}, N={payload['cumulative_trials_n']}) ===")
    for sid, r in res.items():
        g = r.get("gates")
        verdict = f"{g['verdict']} {g['passed']}/5" if g else "-"
        print(
            f"{sid:22s} CAGR {r['bps10']['cagr_pct']:+7.2f}% | BIL üstü Sharpe 10/25bps "
            f"{r['bps10']['excess_sharpe']:+.2f}/{r['bps25']['excess_sharpe']:+.2f} | "
            f"MaxDD {r['bps10']['max_drawdown_pct']:+.1f}% | {verdict}"
        )
    print(f"TUT: {payload['tut_verdict']} ({payload['tut_wins_bps25']}/{len(payload['tut_pairs'])})")
    al = payload["live_label_test"].get("al_minus_weak") or {}
    print(f"Canlı motor AL-(SAT+UZAK): {al.get('mean_spread_30d_pct')}% / 30g, t={al.get('t_stat')} -> {al.get('verdict')}")
    print(f"Rapor: {md_target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
