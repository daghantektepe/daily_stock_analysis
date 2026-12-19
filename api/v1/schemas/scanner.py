# -*- coding: utf-8 -*-
"""Live scanner terminal payloads (paper execution only)."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field


class ScannerTerminalResponse(BaseModel):
    """Snapshot of the rule-based scanner: last cycle, paper book, events and locks."""

    model_config = ConfigDict(extra="allow")

    ok: bool = False
    mode: str = Field("paper", description="Always 'paper': the scanner never sends real orders")
    message: Optional[str] = None
    last_cycle_at: Optional[str] = None
    seconds_since_last_cycle: Optional[float] = None
    counts: Dict[str, int] = Field(default_factory=dict)
    rows: List[Dict[str, Any]] = Field(default_factory=list)
    equity: Optional[float] = None
    capital: Optional[float] = None
    return_pct: Optional[float] = None
    benchmark_return_pct: Optional[float] = None
    drawdown_pct: Optional[float] = None
    kill_switch: bool = False
    positions: Dict[str, Any] = Field(default_factory=dict)
    trades: List[Dict[str, Any]] = Field(default_factory=list)
    equity_curve: List[Dict[str, Any]] = Field(default_factory=list)
    observations: Dict[str, Any] = Field(default_factory=dict)
    rules: Dict[str, Any] = Field(default_factory=dict)
    events: List[Dict[str, Any]] = Field(default_factory=list)
    locks: Dict[str, Any] = Field(default_factory=dict)
    transport: Optional[str] = None
    proof_gates: Dict[str, Any] = Field(default_factory=dict, description="Read-only progress of the gates before real orders")
