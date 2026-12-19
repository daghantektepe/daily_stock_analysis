# -*- coding: utf-8 -*-
"""Read-only progress of the gates that stand between paper trading and real orders.

Only reads JSON files already written by the scanner loop, the daily quant paper
books and the walk-forward script. It never freezes a strategy, evaluates
signals, downloads data or writes anything, so it is safe to call on every poll.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

STAGE1_MIN_DAYS = 60
# 2018-2025 history of the BTC+ETH trend rule: median 14 weight changes per 60 days, >=10 in 71% of windows.
STAGE1_MIN_FILLS = 10
STAGE1_MAX_COST_BPS = 15.0
FORWARD_REGISTRY_PATH = Path("data") / "strategy_paper" / "forward_validation.json"
WALKFORWARD_DIR = Path("data") / "quant_cache"


def _read_json(path: Path) -> Optional[Dict[str, Any]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as exc:
        logger.warning("[proof-gates] %s okunamadı: %s", path, exc)
        return None
    return data if isinstance(data, dict) else None


def scanner_stage1_gate(state: Optional[Dict[str, Any]], fee_bps: float, now: Optional[datetime] = None) -> Dict[str, Any]:
    """Stage 1 of docs/live-scanner.md: 60 days live AND enough fills, realized spread + fee within the backtest cost."""
    now = now or datetime.now(timezone.utc)
    base = {"min_days": STAGE1_MIN_DAYS, "min_fills": STAGE1_MIN_FILLS, "max_cost_bps": STAGE1_MAX_COST_BPS}
    if not state or not state.get("created_at"):
        return {**base, "days_running": 0, "fills": 0, "avg_cost_bps": None, "status": "not_started"}
    created = datetime.fromisoformat(str(state["created_at"]))
    if created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    days = max(0, (now - created).days)
    fills = [t for t in state.get("trades") or [] if t.get("slippage_bps") is not None]
    avg_cost = round(sum(float(t["slippage_bps"]) for t in fills) / len(fills) + fee_bps, 2) if fills else None
    enough_fills = len(fills) >= STAGE1_MIN_FILLS
    # The cost verdict waits for the minimum sample so one bad fill cannot fail the gate.
    if enough_fills and avg_cost is not None and avg_cost > STAGE1_MAX_COST_BPS:
        status = "fail_cost"
    elif days < STAGE1_MIN_DAYS:
        status = "collecting"
    elif not enough_fills:
        status = "waiting_fills"
    else:
        status = "pass"
    return {**base, "days_running": days, "fills": len(fills), "avg_cost_bps": avg_cost, "status": status}


def frozen_forward_progress(registry_path: Path = FORWARD_REGISTRY_PATH) -> List[Dict[str, Any]]:
    """Forward-day count and NAV return of each frozen quant paper strategy (raw progress, not the verdict)."""
    registry = _read_json(registry_path) or {}
    out: List[Dict[str, Any]] = []
    for key, frozen in sorted((registry.get("strategies") or {}).items()):
        book = _read_json(registry_path.parent / f"quant_{key}.json") or {}
        history = book.get("history") or []
        initial = float(book.get("initial_capital") or 0.0)
        last_nav = float(history[-1].get("nav") or 0.0) if history else 0.0
        out.append({
            "strategy_key": key,
            "label": book.get("label") or key,
            "frozen_date": frozen.get("frozen_date"),
            "fingerprint": str((frozen.get("fingerprint") or {}).get("sha256") or "")[:12] or None,
            # The first history row is the freeze-day baseline (same convention as forward_validation).
            "forward_days": max(0, len(history) - 1),
            "min_trading_days": 120,
            "forward_return_pct": round((last_nav / initial - 1.0) * 100.0, 2) if initial and last_nav else None,
            "last_date": book.get("last_date"),
        })
    return out


def walkforward_verdicts(cache_dir: Path = WALKFORWARD_DIR) -> List[Dict[str, Any]]:
    """Out-of-sample verdicts written by ``scripts/run_signal_walkforward.py``."""
    out: List[Dict[str, Any]] = []
    for path in sorted(cache_dir.glob("signal_walkforward_*.json")):
        raw = _read_json(path)
        if not raw:
            continue
        oos = raw.get("out_of_sample") or {}
        out.append({
            "universe": raw.get("universe") or path.stem.replace("signal_walkforward_", ""),
            "benchmark": raw.get("benchmark"),
            "verdict": oos.get("verdict") or "UNKNOWN",
            "directional_samples": oos.get("directional_samples") or 0,
            "precision_10d_pct": oos.get("precision_10d_pct"),
            "profit_factor_net": oos.get("profit_factor_net"),
        })
    return out


def build_proof_gates(state: Optional[Dict[str, Any]], fee_bps: float) -> Dict[str, Any]:
    return {
        "scanner_stage1": scanner_stage1_gate(state, fee_bps),
        "frozen_forward": frozen_forward_progress(),
        "walkforward_oos": walkforward_verdicts(),
    }
