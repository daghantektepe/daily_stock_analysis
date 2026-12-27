# -*- coding: utf-8 -*-
"""SCHEDULE_ANALYZE_AFTER_CLOSE: each market is analysed once, at the first slot after its close."""

from collections import Counter
from datetime import date, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import patch
from zoneinfo import ZoneInfo

import pytest

from tests.litellm_stub import ensure_litellm_stub

ensure_litellm_stub()

import exchange_calendars as xcals

import main
from src.core.trading_calendar import get_markets_closed_between
from src.scheduler import Scheduler, current_schedule_window, schedule_slot_window
from src.services.telegram_report_service import TelegramReportService, parse_date_arg

IST = ZoneInfo("Europe/Istanbul")
SLOTS = ["00:45", "23:15"]


def _due(year, month, day, hour, minute):
    now = datetime(year, month, day, hour, minute, 20, tzinfo=IST)
    return get_markets_closed_between(*schedule_slot_window(f"{hour:02d}:{minute:02d}", SLOTS, now))


def test_us_waits_for_its_close_in_winter_only():
    assert {"tr", "eu"} <= _due(2026, 12, 28, 23, 15) and "us" not in _due(2026, 12, 28, 23, 15)
    assert _due(2026, 12, 29, 0, 45) == {"us"}
    assert {"tr", "us"} <= _due(2026, 7, 1, 23, 15)  # New York closes at 23:00 in Istanbul
    assert _due(2026, 7, 2, 0, 45) == set()
    assert "us" in _due(2026, 12, 24, 23, 15)  # half day closes at 21:00
    assert _due(2026, 12, 26, 0, 45) == set()  # Christmas
    assert _due(2027, 1, 9, 0, 45) == {"us"}  # Friday's US session, already Saturday in Istanbul
    assert _due(2027, 1, 9, 23, 15) == _due(2027, 1, 11, 0, 45) == set()  # weekend


def test_every_session_of_a_year_is_covered_exactly_once():
    seen = Counter()
    day = date(2026, 1, 1)
    while day < date(2027, 1, 1):
        for slot in SLOTS:
            hour, minute = map(int, slot.split(":"))
            seen.update(m for m in _due(day.year, day.month, day.day, hour, minute) if m in ("us", "tr"))
        day += timedelta(days=1)
    first, last = datetime(2025, 12, 31, 23, 15, tzinfo=IST), datetime(2026, 12, 31, 23, 15, tzinfo=IST)
    for market, exchange in (("us", "XNYS"), ("tr", "XIST")):
        closes = xcals.get_calendar(exchange).closes
        assert seen[market] == sum(first < close <= last for close in closes)


def test_market_without_published_calendar_falls_back_to_weekdays():
    last = xcals.get_calendar("XSHG").last_session.date()
    monday = last + timedelta(days=7 - last.weekday())
    assert "cn" in _due(monday.year, monday.month, monday.day, 23, 15)
    saturday = monday + timedelta(days=5)
    assert "cn" not in _due(saturday.year, saturday.month, saturday.day, 23, 15)


def test_late_start_still_uses_its_own_slot():
    late = datetime(2026, 12, 29, 0, 5, tzinfo=IST)  # the 23:15 job was delayed past the US close
    assert "us" not in get_markets_closed_between(*schedule_slot_window("23:15", SLOTS, late))


def test_window_exists_only_inside_a_scheduled_slot():
    seen = []
    scheduler = Scheduler(schedule_times=SLOTS, register_signals=False)
    scheduler.set_daily_task(lambda: seen.append(current_schedule_window()), run_immediately=True)
    try:
        for job in list(scheduler._daily_jobs):
            job.job_func()
    finally:
        scheduler._cancel_daily_job()
    assert seen[0] is None and all(start < end for start, end in seen[1:]) and len(seen) == 3
    assert current_schedule_window() is None


@pytest.mark.parametrize("enabled,forced,expected", [
    (True, False, (["THYAO.IS", "NOKIA.HE", "ABC.XX"], "")), (False, False, None), (True, True, None),
])
def test_filter_keeps_only_closed_markets(enabled, forced, expected):
    config = SimpleNamespace(schedule_analyze_after_close=enabled, trading_day_check_enabled=True,
                             market_review_enabled=True, market_review_region="us")
    args = SimpleNamespace(force_run=forced, no_market_review=False)
    codes = ["THYAO.IS", "AAPL", "NOKIA.HE", "ABC.XX"]  # .XX: unknown market, kept
    window = schedule_slot_window("23:15", SLOTS, datetime(2026, 12, 28, 23, 15, tzinfo=IST))
    with patch("src.scheduler.current_schedule_window", return_value=window), \
            patch("src.core.trading_calendar.get_open_markets_today", return_value={"us", "tr", "eu"}):
        filtered, region, skip = main._compute_trading_day_filter(config, args, codes)
    assert not skip
    if expected:
        assert (filtered, region) == expected
    else:
        assert filtered == codes


def test_empty_slot_returns_before_any_work():
    config = SimpleNamespace(schedule_analyze_after_close=True, trading_day_check_enabled=True,
                             market_review_enabled=True)
    args = SimpleNamespace(force_run=False, no_market_review=False, portfolio=None)
    window = schedule_slot_window("00:45", SLOTS, datetime(2026, 7, 2, 0, 45, tzinfo=IST))
    with patch("src.scheduler.current_schedule_window", return_value=window), \
            patch("main._refresh_stock_index_cache_for_analysis") as work:
        assert main.run_full_analysis(config, args) is True
    work.assert_not_called()


def test_after_midnight_run_joins_the_evening_report(tmp_path):
    import sqlite3

    path = tmp_path / "h.db"
    with sqlite3.connect(path) as conn:
        conn.execute("""create table analysis_history (id integer primary key, code, name, sentiment_score,
            operation_advice, trend_prediction, analysis_summary, ideal_buy, secondary_buy, stop_loss,
            take_profit, created_at)""")
        conn.executemany("insert into analysis_history (code, name, operation_advice, created_at) values (?,?,?,?)", [
            ("THYAO.IS", "THY", "İzle", "2026-12-28 23:30:00.000001"), ("AAPL", "Apple", "İzle", "2026-12-29 01:05:00.000001"),
        ])
    service = TelegramReportService(db_path=str(path))
    assert service.get_latest_date() == "2026-12-28"
    assert {row.code for row in service.get_rows_for_date("2026-12-28")} == {"THYAO.IS", "AAPL"}
    with patch("src.services.telegram_report_service.datetime") as clock:
        clock.now.return_value = datetime(2026, 12, 29, 1, 30)
        assert parse_date_arg("bugün") == "2026-12-28"


def test_us_recap_keeps_the_us_session_date_after_midnight():
    from src.market_analyzer import MarketAnalyzer

    analyzer = MarketAnalyzer.__new__(MarketAnalyzer)
    analyzer.region, analyzer.profile = "us", SimpleNamespace(has_market_stats=False, has_sector_rankings=False)
    ny = datetime(2026, 12, 28, 16, 50, tzinfo=ZoneInfo("America/New_York"))
    with patch.object(analyzer, "_get_main_indices", return_value=[]), \
            patch("src.market_analyzer.get_market_now", return_value=ny):
        assert analyzer.get_market_overview().date == "2026-12-28"
