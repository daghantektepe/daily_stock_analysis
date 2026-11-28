# -*- coding: utf-8 -*-
"""Binance public market data for the live scanner (no API keys, read-only).

- ``BinanceQuoteStream``: background WebSocket on ``<symbol>@bookTicker`` streams,
  keeping the latest bid/ask per asset; reconnects with back-off and tries the
  official public mirror when ``stream.binance.com`` refuses the region.
- ``BinanceMarketFeed``: the ``MarketFeed`` used by ``live_scanner.run_cycle``.
  Quotes come from the stream when fresh, otherwise from REST ``bookTicker``;
  daily closes reuse ``crypto_trend_strategy.load_daily_closes`` (the same data
  the validated backtest uses); hourly bars drop the still-open candle.
"""

from __future__ import annotations

import asyncio
import json
import logging
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Sequence

import pandas as pd

from src.brokers.binance.client import BinanceClient
from src.services.live_scanner import Quote

logger = logging.getLogger(__name__)

STREAM_URLS = (
    "wss://stream.binance.com:9443/stream?streams=",
    "wss://data-stream.binance.vision/stream?streams=",  # official public mirror
)
DAILY_TTL_SECONDS = 1800
HOURLY_TTL_SECONDS = 300
STATS_TTL_SECONDS = 300
QUOTE_FRESH_SECONDS = 30.0


def websocket_available() -> bool:
    try:
        import websockets  # noqa: F401
    except ImportError:
        return False
    return True


class BinanceQuoteStream:
    """Keeps the latest bookTicker quote per asset from a background WebSocket."""

    def __init__(self, assets: Sequence[str], *, urls: Sequence[str] = STREAM_URLS) -> None:
        self.assets = list(assets)
        self.urls = list(urls)
        self._symbol_to_asset = {BinanceClient.normalize_symbol(a).lower(): a for a in self.assets}
        self._quotes: Dict[str, Quote] = {}
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self.connected_url: Optional[str] = None
        self.last_error: Optional[str] = None

    def start(self) -> bool:
        if not websocket_available():
            self.last_error = "websockets paketi yok; REST ile devam"
            return False
        self._thread = threading.Thread(target=self._run, name="binance-quote-stream", daemon=True)
        self._thread.start()
        return True

    def stop(self) -> None:
        self._stop.set()

    def latest(self, asset: str) -> Optional[Quote]:
        with self._lock:
            return self._quotes.get(asset)

    def handle_message(self, raw: str) -> None:
        payload = json.loads(raw)
        data = payload.get("data", payload)
        asset = self._symbol_to_asset.get(str(data.get("s", "")).lower())
        if not asset:
            return
        quote = Quote(asset=asset, bid=float(data["b"]), ask=float(data["a"]), ts=time.time(), source="websocket")
        with self._lock:
            self._quotes[asset] = quote

    def _run(self) -> None:
        asyncio.run(self._loop())

    async def _loop(self) -> None:
        import websockets

        streams = "/".join(f"{sym}@bookTicker" for sym in self._symbol_to_asset)
        backoff = 1.0
        url_index = 0
        while not self._stop.is_set():
            url = self.urls[url_index % len(self.urls)] + streams
            try:
                async with websockets.connect(url, open_timeout=15, ping_interval=20) as ws:
                    self.connected_url, self.last_error, backoff = url.split("/stream")[0], None, 1.0
                    while not self._stop.is_set():
                        raw = await asyncio.wait_for(ws.recv(), timeout=60)
                        self.handle_message(raw)
            except Exception as exc:  # noqa: BLE001 - reconnect on anything
                self.connected_url = None
                self.last_error = f"{type(exc).__name__}: {exc}"
                url_index += 1  # alternate main / mirror
                logger.info("[live-scanner] websocket reconnect in %.0fs: %s", backoff, self.last_error)
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2.0, 60.0)


class BinanceMarketFeed:
    """``MarketFeed`` over Binance public endpoints with small in-memory caches."""

    def __init__(self, client: Optional[BinanceClient] = None, stream: Optional[BinanceQuoteStream] = None) -> None:
        self.client = client or BinanceClient()
        self.stream = stream
        self._daily: Optional[pd.DataFrame] = None
        self._daily_at = 0.0
        self._daily_assets: tuple = ()
        self._hourly: Dict[str, tuple] = {}
        self._stats: Dict[str, tuple] = {}

    def quotes(self, assets: Sequence[str]) -> Dict[str, Any]:
        out: Dict[str, Any] = {}
        now = time.time()
        for asset in assets:
            if self.stream is not None:
                live = self.stream.latest(asset)
                if live is not None and now - live.ts <= QUOTE_FRESH_SECONDS:
                    out[asset] = live
                    continue
            try:
                book = self.client.get_book_ticker(asset)
                out[asset] = Quote(asset=asset, bid=float(book["bid"]), ask=float(book["ask"]), ts=now, source="rest")
            except Exception as exc:  # noqa: BLE001 - reported per asset by the scanner
                out[asset] = exc
        return out

    def stats_24h(self, asset: str) -> Dict[str, Any]:
        cached = self._stats.get(asset)
        if cached and time.time() - cached[0] < STATS_TTL_SECONDS:
            return cached[1]
        stats = self.client.get_24h_ticker(asset)
        self._stats[asset] = (time.time(), stats)
        return stats

    def daily_closes(self, assets: Sequence[str]) -> pd.DataFrame:
        key = tuple(assets)
        utc_day = datetime.now(timezone.utc).date()
        fresh = self._daily is not None and key == self._daily_assets and time.time() - self._daily_at < DAILY_TTL_SECONDS
        # A new UTC day completes a daily candle: refresh right away instead of waiting for the TTL.
        if fresh and self._daily is not None and not self._daily.empty and self._daily.index[-1].date() >= utc_day - timedelta(days=1):
            return self._daily
        from src.services.crypto_trend_strategy import load_daily_closes

        start = (utc_day - timedelta(days=500)).isoformat()
        self._daily = load_daily_closes(list(assets), start=start)
        self._daily_at, self._daily_assets = time.time(), key
        return self._daily

    def hourly_bars(self, asset: str, limit: int) -> List[Dict[str, Any]]:
        cached = self._hourly.get(asset)
        if cached and time.time() - cached[0] < HOURLY_TTL_SECONDS:
            return cached[1]
        bars = self.client.get_klines(asset, interval="1h", limit=int(limit) + 1)
        now_ms = int(time.time() * 1000)
        completed = [b for b in bars if int(b["close_time_ms"]) < now_ms]
        self._hourly[asset] = (time.time(), completed)
        return completed

    def stream_status(self) -> Dict[str, Any]:
        if self.stream is None:
            return {"transport": "rest"}
        return {
            "transport": "websocket" if self.stream.connected_url else "rest (websocket bekleniyor)",
            "url": self.stream.connected_url,
            "error": self.stream.last_error,
        }
