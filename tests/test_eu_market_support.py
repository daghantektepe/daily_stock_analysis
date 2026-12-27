# -*- coding: utf-8 -*-
"""Regression tests for European exchanges (``.DE/.AS/.PA/.L/.SW/.MI/.MC/.CO``) suffix-only market support."""

from datetime import date, datetime
from unittest.mock import patch
from zoneinfo import ZoneInfo

import pandas as pd

from data_provider.base import (
    BaseFetcher,
    DataFetchError,
    DataFetcherManager,
    _market_tag,
    normalize_stock_code,
)
from data_provider.us_index_mapping import is_us_stock_code
from data_provider.yfinance_fetcher import YfinanceFetcher
from src.core.trading_calendar import (
    MARKET_EXCHANGE,
    MARKET_TIMEZONE,
    build_market_phase_context,
    get_market_for_stock,
    is_market_open,
)
from src.market_context import detect_market, get_market_guidelines, get_market_role
from src.notification import NotificationService
from src.search_service import SearchService
from src.services.decision_signal_reassess_service import _infer_market
from src.services.market_symbol_utils import get_suffix_market, is_eu_suffix_symbol
from src.services.portfolio_service import PortfolioService
from src.services.stock_code_utils import (
    canonical_stock_code,
    is_code_like,
    normalize_code,
    resolve_daily_stock_identity,
)
from src.services.stock_list_parser import ParseStatus, parse_analysis_target
from src.share_image import _stock_heading_entry


class _FakeFetcher(BaseFetcher):
    def __init__(self, name: str, should_fail: bool = False):
        self.name = name
        self.priority = 0 if name != "YfinanceFetcher" else 4
        self.calls = []
        self.should_fail = should_fail

    def _fetch_raw_data(self, stock_code: str, start_date: str, end_date: str) -> pd.DataFrame:
        raise NotImplementedError

    def _normalize_data(self, df: pd.DataFrame, stock_code: str) -> pd.DataFrame:
        raise NotImplementedError

    def get_daily_data(self, stock_code, start_date=None, end_date=None, days=30):
        self.calls.append(stock_code)
        if self.should_fail:
            raise DataFetchError(f"{self.name} should not be called for {stock_code}")
        return pd.DataFrame(
            {
                "date": [pd.Timestamp("2026-11-04")],
                "open": [210.0],
                "high": [215.5],
                "low": [209.0],
                "close": [214.0],
                "volume": [150000],
                "amount": [32100000.0],
                "pct_chg": [1.9],
            }
        )


def test_normalize_and_detect_european_suffix_codes() -> None:
    assert normalize_stock_code("sap.de") == "SAP.DE"
    assert normalize_stock_code("asml.as") == "ASML.AS"
    assert normalize_stock_code("mc.pa") == "MC.PA"
    assert normalize_stock_code("azn.l") == "AZN.L"
    assert normalize_stock_code("novo-b.co") == "NOVO-B.CO"

    eu_codes = (
        "SAP.DE",
        "EXSA.DE",
        "VWCE.DE",
        "ASML.AS",
        "MC.PA",
        "AZN.L",
        "BP.L",
        "CSPX.L",
        "NESN.SW",
        "ENEL.MI",
        "ITX.MC",
        "NOVO-B.CO",
        "NOKIA.HE",
        "VOLV-B.ST",
        "EQNR.OL",
        "ABI.BR",
    )
    for code in eu_codes:
        assert get_suffix_market(code) == "eu", code
        assert is_eu_suffix_symbol(code) is True, code
        assert is_us_stock_code(code) is False, code
        assert _market_tag(code) == "eu", code
        assert detect_market(code) == "eu", code
        assert get_market_for_stock(code) == "eu", code
        assert is_code_like(code) is True, code
        assert normalize_code(code) == code, code
        assert canonical_stock_code(code) == code, code


def test_us_share_classes_and_bare_tickers_remain_us() -> None:
    for us_code in ("AAPL", "ASML", "SAP", "BRK.A", "BRK.B", "BF.B"):
        assert get_suffix_market(us_code) is None, us_code
        assert is_us_stock_code(us_code) is True, us_code
        assert detect_market(us_code) == "us", us_code
        assert get_market_for_stock(us_code) == "us", us_code

    for invalid in ("1234.DE", "A.DE", "ABCDEFGHIJK.DE", "12.L"):
        assert get_suffix_market(invalid) is None, invalid
        assert normalize_code(invalid) is None, invalid
        assert is_code_like(invalid) is False, invalid


def test_daily_identity_and_stock_list_parser_support_europe() -> None:
    for raw, expected, exch in (
        ("sap.de", "SAP.DE", "DE"),
        ("asml.as", "ASML.AS", "AS"),
        ("azn.l", "AZN.L", "L"),
        ("novo-b.co", "NOVO-B.CO", "CO"),
    ):
        identity = resolve_daily_stock_identity(raw)
        assert identity is not None
        assert identity.market == "eu"
        assert identity.normalized_code == expected
        assert identity.code_candidates == (expected,)

        target = parse_analysis_target(raw)
        assert target.asset_type == ParseStatus.STOCK
        assert target.canonical_id == expected
        assert target.exchange == exch

    rejected = parse_analysis_target("1234.DE")
    assert rejected.asset_type == ParseStatus.UNSUPPORTED
    assert rejected.exchange == "DE"
    assert "European" in (rejected.unsupported_reason or "")


def test_yfinance_and_manager_route_europe_exclusively_to_yfinance() -> None:
    fetcher = YfinanceFetcher()
    assert fetcher._convert_stock_code("SAP.DE") == "SAP.DE"
    assert fetcher._convert_stock_code("AZN.L") == "AZN.L"
    assert fetcher._is_eu_suffix_stock("ASML.AS") is True
    assert fetcher._is_eu_suffix_stock("BRK.B") is False

    efinance = _FakeFetcher("EfinanceFetcher", should_fail=True)
    akshare = _FakeFetcher("AkshareFetcher", should_fail=True)
    yfinance = _FakeFetcher("YfinanceFetcher")
    manager = DataFetcherManager(fetchers=[efinance, akshare, yfinance])

    with patch("data_provider.base.record_provider_run_started"), patch("data_provider.base.record_provider_run"):
        df, source = manager.get_daily_data("ASML.AS")

    assert source == "YfinanceFetcher"
    assert not df.empty
    assert efinance.calls == []
    assert akshare.calls == []
    assert yfinance.calls == ["ASML.AS"]


def test_trading_calendar_registers_xetra_europe_session() -> None:
    assert MARKET_EXCHANGE["eu"] == "XETR"
    assert MARKET_TIMEZONE["eu"] == "Europe/Berlin"

    # 2026-12-25 is Christmas Day (XETR holiday); 2026-11-04 is Wednesday; 2026-11-07 is Saturday.
    assert is_market_open("eu", date(2026, 12, 25)) is False
    assert is_market_open("eu", date(2026, 11, 4)) is True
    assert is_market_open("eu", date(2026, 11, 7)) is False

    tz = ZoneInfo("Europe/Berlin")
    cases = (
        (datetime(2026, 11, 4, 8, 30, tzinfo=tz), "premarket"),
        (datetime(2026, 11, 4, 12, 0, tzinfo=tz), "intraday"),
        (datetime(2026, 11, 4, 17, 25, tzinfo=tz), "intraday"),
        (datetime(2026, 11, 4, 17, 45, tzinfo=tz), "postmarket"),
    )
    for current_time, expected in cases:
        context = build_market_phase_context(market="eu", current_time=current_time).to_dict()
        assert context["phase"] == expected, current_time


def test_europe_guidelines_currency_portfolio_search_and_poster() -> None:
    zh = get_market_guidelines("ASML.AS", lang="zh")
    en = get_market_guidelines("ASML.AS", lang="en")
    assert "欧股" in zh and "ECB" in zh
    assert "European stock or UCITS ETF" in en
    assert "ECB" in en and "UCITS" in en
    assert "do not apply China A-share" in en
    assert get_market_guidelines("ASML.AS", lang="tr") == en
    assert get_market_role("SAP.DE", lang="tr") == "European stock / UCITS ETF"

    assert PortfolioService._default_currency_for_market("eu") == "EUR"
    assert _infer_market("SAP.DE") == "eu"
    assert _infer_market("AZN.L") == "eu"
    assert _stock_heading_entry("🟢 ASML Holding (ASML.AS)") == ("ASML Holding", "ASML.AS")
    assert NotificationService._format_amount_cn(250_000_000.0, "EUR") == "2.50 亿欧元"
    assert NotificationService._format_amount_cn(250_000_000.0, "GBP") == "2.50 亿英镑"

    terms = SearchService._stock_code_identity_terms("ASML.AS")
    assert "ASML.AS" in terms and "ASML" in terms
    assert "NASDAQ:ASML" not in terms


def test_every_screener_symbol_is_recognised_as_european() -> None:
    """The nightly screener once picked NOKIA.HE, which was then fetched as NOKIA.HE.SZ."""
    from src.services.eu_screener import DEFAULT_EU_UNIVERSE

    unknown = [symbol for symbol, _ in DEFAULT_EU_UNIVERSE if get_market_for_stock(symbol) != "eu"]
    assert unknown == []
    assert YfinanceFetcher()._convert_stock_code("NOKIA.HE") == "NOKIA.HE"


def test_every_european_suffix_is_known_everywhere() -> None:
    from pathlib import Path

    from src.services.market_symbol_utils import market_suffixes

    suffixes = market_suffixes("eu")
    for suffix in suffixes:
        code = f"ABCD.{suffix}"
        assert _infer_market(code) == "eu", code
        assert normalize_code(code) == code, code
        assert _stock_heading_entry(f"🟢 Name ({code})") == ("Name", code), code
        assert "ABCD" in SearchService._stock_code_identity_terms(code), code

    web = Path(__file__).resolve().parents[1] / "apps/dsa-web/src/utils"
    assert "[" + ", ".join(f"'{s}'" for s in suffixes) + "]" in (web / "stockCode.ts").read_text(encoding="utf-8")
    assert "(" + "|".join(suffixes) + ")$/" in (web / "validation.ts").read_text(encoding="utf-8")
