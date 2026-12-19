#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Cross-check our backtest engines against vectorbt.

    pip install -r requirements-research.txt
    python scripts/crosscheck_engines.py                  # crypto + frozen equity strategies, 2022+
    python scripts/crosscheck_engines.py --only crypto --start 2018-01-01
    python scripts/crosscheck_engines.py --only equity

Uses the cached closes in data/quant_cache (refreshed when stale). Writes
data/quant_cache/engine_crosscheck_crypto.{json,md} and engine_crosscheck_equity.{json,md}.
The real paper books and frozen strategies are only read. Exit code 1 when an
engine comparison is outside its tolerance.
"""

from __future__ import annotations

import argparse
import json
import sys
import warnings
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def main() -> int:
    parser = argparse.ArgumentParser(description="Backtest engine cross-check against vectorbt")
    parser.add_argument("--start", default="2022-01-01", help="first evaluation day (default: 2022-01-01, OOS)")
    parser.add_argument("--end", default=None, help="last evaluation day (default: last cached close)")
    parser.add_argument("--only", choices=("crypto", "equity"), default=None, help="run one family only")
    parser.add_argument("--out-dir", default=str(REPO_ROOT / "data" / "quant_cache"))
    args = parser.parse_args()

    from src.quant import engine_crosscheck as xc

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    ok = True
    with warnings.catch_warnings():
        # vectorbt 0.27 emits pandas deprecation warnings that do not affect results.
        warnings.simplefilter("ignore", FutureWarning)
        if args.only in (None, "crypto"):
            from src.quant.data_loader import CRYPTO_UNIVERSE, load_universe_closes

            result = xc.run_crosscheck(load_universe_closes("crypto", CRYPTO_UNIVERSE), start=args.start, end=args.end)
            _write(out_dir, "engine_crosscheck_crypto", result, xc.format_crosscheck_markdown(result))
            ok = ok and result["pass"]
        if args.only in (None, "equity"):
            from src.quant.paper_book import DEFAULT_QUANT_PAPER_STRATEGIES, QUANT_PAPER_SPECS, load_quant_paper_prices

            results = []
            for key in DEFAULT_QUANT_PAPER_STRATEGIES:
                prices = load_quant_paper_prices(
                    include_macro_v3=bool(QUANT_PAPER_SPECS[key].get("requires_macro_v3")),
                    include_tri_region_v6=bool(QUANT_PAPER_SPECS[key].get("requires_tri_region_v6")),
                )
                results.append(xc.run_equity_crosscheck(key, prices, start=args.start, end=args.end))
            _write(out_dir, "engine_crosscheck_equity", results, xc.format_equity_crosscheck_markdown(results))
            ok = ok and all(r["pass"] for r in results)
    return 0 if ok else 1


def _write(out_dir: Path, stem: str, payload, markdown: str) -> None:
    (out_dir / f"{stem}.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / f"{stem}.md").write_text(markdown, encoding="utf-8")
    print(markdown)


if __name__ == "__main__":
    sys.exit(main())
