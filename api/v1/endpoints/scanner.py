# -*- coding: utf-8 -*-
"""Live rule-based crypto scanner endpoints (paper execution only, never real orders)."""

from __future__ import annotations

import threading

from fastapi import APIRouter, HTTPException, Query

from api.v1.schemas.scanner import ScannerTerminalResponse
from src.services.live_scanner import LiveScanner, ScannerBusyError, ScannerSettings

router = APIRouter()

_feed_lock = threading.Lock()
_feed = None


def _shared_feed():
    """One REST feed per process so its daily/hourly caches survive between requests."""
    global _feed
    with _feed_lock:
        if _feed is None:
            from src.services.live_scanner_feed import BinanceMarketFeed

            _feed = BinanceMarketFeed()
        return _feed


def _scanner(feed=None) -> LiveScanner:
    return LiveScanner(feed, ScannerSettings.from_config())  # type: ignore[arg-type]


@router.get("/terminal", response_model=ScannerTerminalResponse)
def get_scanner_terminal(
    events: int = Query(200, ge=1, le=1000, description="How many recent events to return"),
) -> ScannerTerminalResponse:
    """Read-only snapshot written by the scanner loop (``scripts/live_scanner.py run``) or the last web scan."""
    return ScannerTerminalResponse(**_scanner().snapshot(event_limit=events))


@router.post("/scan", response_model=ScannerTerminalResponse)
def run_scanner_cycle() -> ScannerTerminalResponse:
    """Run one SCAN -> FILTER -> SIZE -> paper EXECUTE cycle over REST quotes."""
    try:
        snap = _scanner(_shared_feed()).run_once()
    except ScannerBusyError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    snap["transport"] = "rest"
    return ScannerTerminalResponse(**snap)
