#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Cross-check the crypto 5-SMA trend backtest against vectorbt.

    pip install -r requirements-research.txt
    python scripts/crosscheck_crypto_trend.py                  # 2022+ (out of sample)
    python scripts/crosscheck_crypto_trend.py --start 2018-01-01

Uses the tournament's cached crypto closes (data/quant_cache/closes_crypto.csv,
refreshed when stale). Writes data/quant_cache/engine_crosscheck_crypto.{json,md}.
Exit code 1 when an engine comparison is outside its tolerance.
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
    parser = argparse.ArgumentParser(description="Crypto trend engine cross-check (vectorbt)")
    parser.add_argument("--start", default="2022-01-01", help="first evaluation day (default: 2022-01-01, OOS)")
    parser.add_argument("--end", default=None, help="last evaluation day (default: last cached close)")
    parser.add_argument("--out-dir", default=str(REPO_ROOT / "data" / "quant_cache"))
    args = parser.parse_args()

    from src.quant.data_loader import CRYPTO_UNIVERSE, load_universe_closes
    from src.quant.engine_crosscheck import format_crosscheck_markdown, run_crosscheck

    prices = load_universe_closes("crypto", CRYPTO_UNIVERSE)
    with warnings.catch_warnings():
        # vectorbt 0.27 emits pandas deprecation warnings that do not affect results.
        warnings.simplefilter("ignore", FutureWarning)
        result = run_crosscheck(prices, start=args.start, end=args.end)

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    markdown = format_crosscheck_markdown(result)
    (out_dir / "engine_crosscheck_crypto.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "engine_crosscheck_crypto.md").write_text(markdown, encoding="utf-8")
    print(markdown)
    return 0 if result["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
