# -*- coding: utf-8 -*-
"""FastAPI HTTP + WebSocket routes for the deterministic live scanner & 6-stage terminal."""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Dict

from fastapi import APIRouter, Depends, Query, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from api.deps import get_config_dep, get_database_manager
from src.auth import COOKIE_NAME, is_auth_enabled, verify_session
from src.config import Config
from src.services.live_scanner_service import (
    DEFAULT_MAX_CRYPTO_SPREAD_BPS,
    DEFAULT_MIN_REWARD_RISK,
    get_live_scanner_hub,
)
from src.storage import DatabaseManager

logger = logging.getLogger(__name__)

router = APIRouter()


class ManualScanRequest(BaseModel):
    refresh_crypto: bool = Field(True, description="Refresh live Binance spot quotes when WS is idle")
    max_spread_bps: float = Field(DEFAULT_MAX_CRYPTO_SPREAD_BPS, ge=1.0, le=200.0)
    min_reward_risk: float = Field(DEFAULT_MIN_REWARD_RISK, ge=1.0, le=5.0)


@router.get(
    "/snapshot",
    summary="Get deterministic 6-stage scanner snapshot, filtered reasons, ATR sizing, and proof gates",
)
async def get_scanner_snapshot(
    refresh_crypto: bool = Query(True, description="Seed/refresh Binance quotes if WS is idle"),
    max_spread_bps: float = Query(DEFAULT_MAX_CRYPTO_SPREAD_BPS, ge=1.0, le=200.0),
    min_reward_risk: float = Query(DEFAULT_MIN_REWARD_RISK, ge=1.0, le=5.0),
    config: Config = Depends(get_config_dep),
    db_manager: DatabaseManager = Depends(get_database_manager),
) -> Dict[str, Any]:
    hub = get_live_scanner_hub()
    return await run_in_threadpool(
        hub.build_snapshot,
        config=config,
        db_manager=db_manager,
        refresh_crypto=refresh_crypto,
        max_spread_bps=max_spread_bps,
        min_reward_risk=min_reward_risk,
    )


@router.post(
    "/scan",
    summary="Trigger an immediate deterministic scan across live crypto and watchlist bars",
)
async def trigger_manual_scan(
    req: ManualScanRequest,
    config: Config = Depends(get_config_dep),
    db_manager: DatabaseManager = Depends(get_database_manager),
) -> Dict[str, Any]:
    hub = get_live_scanner_hub()
    hub._log_event(
        "SCANNER",
        "info",
        "MANUAL",
        f"Manuel deterministik tarama çalıştırıldı (max_spread={req.max_spread_bps}bps, min_RR={req.min_reward_risk}).",
    )
    return await run_in_threadpool(
        hub.build_snapshot,
        config=config,
        db_manager=db_manager,
        refresh_crypto=req.refresh_crypto,
        max_spread_bps=req.max_spread_bps,
        min_reward_risk=req.min_reward_risk,
    )


@router.websocket("/ws")
async def scanner_websocket_stream(websocket: WebSocket) -> None:
    """Push real-time Binance bookTicker/miniTicker updates to connected UI terminals."""
    if is_auth_enabled():
        cookie_val = websocket.cookies.get(COOKIE_NAME)
        if not cookie_val or not verify_session(cookie_val):
            await websocket.close(code=4401, reason="Unauthorized")
            return

    await websocket.accept()
    hub = get_live_scanner_hub()
    queue = await hub.subscribe()
    try:
        # Immediately push current tick state upon connection
        await websocket.send_json(hub.build_ws_tick_frame())
        while True:
            try:
                frame = await asyncio.wait_for(queue.get(), timeout=15.0)
                await websocket.send_json(frame)
            except asyncio.TimeoutError:
                await websocket.send_json({"type": "heartbeat", **hub.build_ws_tick_frame()})
    except WebSocketDisconnect:
        pass
    except Exception as exc:  # noqa: BLE001
        logger.debug("[live-scanner] ws client closed: %s", exc)
    finally:
        hub.unsubscribe(queue)
