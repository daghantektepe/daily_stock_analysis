# -*- coding: utf-8 -*-
"""Schemas for the read-only paper trading and KAP/news alert API."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class PaperPosition(BaseModel):
    stock_code: str
    stock_name: Optional[str] = None
    market: Optional[str] = None
    currency: Optional[str] = None
    quantity: float
    avg_cost: float
    last_close: Optional[float] = None
    last_close_date: Optional[str] = None
    price_stale: bool = Field(False, description="True when no stored daily close exists; marked at cost")
    market_value: float
    unrealized_pnl: float
    unrealized_pnl_pct: Optional[float] = None
    realized_pnl: float
    stop_loss: Optional[float] = None
    take_profit: Optional[float] = None
    stops_enforced: bool = False
    atr14: Optional[float] = None
    atr_pct: Optional[float] = None
    recommended_quantity: Optional[float] = None
    max_loss_amount: Optional[float] = None


class PaperCurrencyTotals(BaseModel):
    cost: float
    market_value: float
    realized_pnl: float
    unrealized_pnl: float


class PaperBenchmark(BaseModel):
    benchmark: str = Field(..., description="Benchmark index symbol, e.g. XU100.IS")
    benchmark_name: str
    currency: str
    capital_deployed: float = Field(..., description="Sum of buy amounts in the quote currency")
    strategy_return_pct: float
    benchmark_return_pct: Optional[float] = Field(
        None, description="Same cash flows invested in the benchmark index on the same days"
    )
    excess_return_pct: Optional[float] = None
    usd_return_pct: Optional[float] = Field(None, description="Strategy return with cash flows converted to USD")
    fx_change_pct: Optional[float] = Field(None, description="USD rate change since the first trade")


class PaperTradingSummaryResponse(BaseModel):
    enabled: bool
    position_size: float
    risk_pct: float = 5.0
    trade_count: int
    open_position_count: int
    closed_trade_count: int
    stop_loss_count: int = 0
    take_profit_count: int = 0
    win_rate_pct: Optional[float] = None
    positions: List[PaperPosition]
    totals_by_currency: Dict[str, PaperCurrencyTotals] = Field(
        default_factory=dict,
        description="Totals grouped by quote currency; currencies are never mixed",
    )
    benchmarks: Dict[str, PaperBenchmark] = Field(
        default_factory=dict,
        description="Per-market benchmark comparison (index shadow, USD-based return); empty when unavailable",
    )
    signal_outcomes: Dict[str, Any] = Field(
        default_factory=dict,
        description="Optional DecisionSignal 1/3/5/10d outcome hit rate summary",
    )
    risk_status: Dict[str, Any] = Field(
        default_factory=dict,
        description="Portfolio guardrails, drawdown circuit breaker, and US market regime status",
    )


class PaperTrade(BaseModel):
    id: int
    signal_id: int
    stock_code: str
    stock_name: Optional[str] = None
    market: Optional[str] = None
    currency: Optional[str] = None
    action: str
    side: str
    quantity: float
    price: float
    stop_loss: Optional[float] = None
    take_profit: Optional[float] = None
    trade_date: Optional[str] = None


class PaperTradeListResponse(BaseModel):
    items: List[PaperTrade]


class KapAlertItem(BaseModel):
    stock_code: str
    kind: str = Field("kap", description="kap | news | rumor")
    index: Optional[int] = None
    story_key: Optional[str] = None
    title: str
    published_date: str = ""
    class_label: Optional[str] = None
    verification: Optional[str] = None
    sources: List[str] = Field(default_factory=list)
    source_count: int = 1
    tags: List[str] = Field(default_factory=list)
    tag_labels_tr: List[str] = Field(default_factory=list)
    details: Optional[str] = None
    url: Optional[str] = None
    alerted_at: Optional[str] = None


class KapAlertListResponse(BaseModel):
    items: List[KapAlertItem]


class DisclosureCandidateItem(BaseModel):
    id: str
    status: str
    kind: str
    reason: str
    symbol: str
    source: str
    title: str = ""
    surprise_pct: Optional[float] = None
    order_allowed: bool = False
    recorded_at: Optional[str] = None


class DisclosureCandidateListResponse(BaseModel):
    order_allowed: bool = False
    note: str
    items: List[DisclosureCandidateItem]


class PaperManualOrderRequest(BaseModel):
    stock_code: str = Field(..., min_length=1, max_length=32)
    action: str = Field("buy", pattern="^(buy|add|reduce|sell)$")
    quantity: Optional[float] = Field(None, gt=0)
    price: Optional[float] = Field(None, gt=0)
    stop_loss: Optional[float] = Field(None, gt=0)
    take_profit: Optional[float] = Field(None, gt=0)
    stock_name: Optional[str] = Field(None, max_length=128)
    market: Optional[str] = Field(None, max_length=8)


class PaperUpdateStopsRequest(BaseModel):
    stop_loss: Optional[float] = Field(None, gt=0)
    take_profit: Optional[float] = Field(None, gt=0)


class PaperEquityPoint(BaseModel):
    date: str
    total_pnl: float
    realized_pnl: float
    unrealized_pnl: float
    market_value: float
    capital_deployed: float
    return_pct: float


class PaperEquityCurveResponse(BaseModel):
    points: List[PaperEquityPoint] = Field(default_factory=list)
    currencies: List[str] = Field(default_factory=list)


class AlpacaOrderRequest(BaseModel):
    symbol: str = Field(..., min_length=1, max_length=16)
    qty: float = Field(..., gt=0)
    side: str = Field("buy", pattern="^(buy|sell)$")
    order_type: str = Field("market", pattern="^(market|limit)$")
    time_in_force: str = Field("day", pattern="^(day|gtc)$")
    limit_price: Optional[float] = Field(None, gt=0)
    stop_loss: Optional[float] = Field(None, gt=0)
    take_profit: Optional[float] = Field(None, gt=0)


class AlpacaStatusResponse(BaseModel):
    configured: bool
    paper: bool = True
    auto_execute: bool = False
    account: Optional[Dict[str, Any]] = None
    clock: Optional[Dict[str, Any]] = None
    positions: List[Dict[str, Any]] = Field(default_factory=list)
    open_orders: List[Dict[str, Any]] = Field(default_factory=list)
    error: Optional[str] = None

