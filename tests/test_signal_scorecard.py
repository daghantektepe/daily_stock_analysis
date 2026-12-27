# -*- coding: utf-8 -*-
"""Scorecard: every signal, "watch" included, against its index over the same days."""

from datetime import date, datetime, timedelta, timezone
from unittest.mock import patch

import pytest

from src.services.paper_trading_benchmark import maybe_send_weekly_performance_report
from src.services.signal_scorecard import _summary, build_signal_scorecard, format_signal_scorecard
from src.services.telegram_report_service import TelegramReportService
from src.storage import DatabaseManager, DecisionSignalRecord, StockDaily

NOW = datetime(2026, 12, 25, 20, 0, tzinfo=timezone.utc)  # Friday 23:00 Istanbul
CJK = tuple(chr(c) for c in range(0x4E00, 0x9FFF))


@pytest.fixture()
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "t.db"))
    monkeypatch.setenv("ENV_FILE", str(tmp_path / ".env"))
    from src.config import Config

    Config.reset_instance()
    DatabaseManager.reset_instance()
    yield DatabaseManager.get_instance()
    DatabaseManager.reset_instance()
    Config.reset_instance()


def _weekdays(start: date, count: int):
    days, day = [], start
    while len(days) < count:
        if day.weekday() < 5:
            days.append(day)
        day += timedelta(days=1)
    return days


def _bars(db, code, days, closes):
    with db.session_scope() as session:
        for day, close in zip(days, closes):
            session.add(StockDaily(code=code, date=day, open=close, high=close, low=close, close=close, volume=1))


def _signal(db, code, day, action, market="tr"):
    with db.session_scope() as session:
        session.add(DecisionSignalRecord(
            stock_code=code, market=market, source_type="analysis", trigger_source="cli", action=action,
            created_at=datetime(day.year, day.month, day.day, 20, 0),
        ))


def test_watch_is_measured_against_index_over_the_same_days(db):
    days = _weekdays(date(2026, 12, 7), 8)
    _bars(db, "XU100.IS", days, [100, 100, 100, 100, 100, 102, 102, 102])
    _bars(db, "AAA.IS", days, [10, 10, 10, 10, 10, 10.5, 10.5, 10.5])
    _signal(db, "AAA.IS", days[0], "buy")
    _signal(db, "AAA.IS", days[0], "watch")  # the day's last signal wins
    _signal(db, "AAA.IS", days[6], "watch")  # five sessions have not passed yet
    _signal(db, "NOKIA.HE", days[0], "watch", market="eu")  # no index for this market
    card = build_signal_scorecard(db_manager=db, now=NOW)
    watch = card["markets"]["tr"]["watch"]
    assert (watch["n"], round(watch["mean"], 2), watch["verdict"]) == (1, 3.0, "early")
    assert card["markets"]["tr"]["buy"]["n"] == 0
    assert (card["measured"], card["pending"], card["unmeasurable"]) == (1, 1, 1)
    assert (card["changes"], card["change_steps"]) == (0, 1)


def test_weekend_signal_starts_from_friday_and_split_is_not_a_return(db):
    days = _weekdays(date(2026, 12, 11), 7)  # starts on a Friday
    _bars(db, "XU100.IS", days, [100] * 7)
    _bars(db, "AAA.IS", days, [10, 11, 11, 11, 11, 11, 11])
    _bars(db, "SPLIT.IS", days, [100, 100, 10, 10, 10, 10, 10])
    _signal(db, "AAA.IS", date(2026, 12, 13), "reduce")  # Sunday
    _signal(db, "SPLIT.IS", days[0], "watch")
    card = build_signal_scorecard(db_manager=db, now=NOW)
    assert round(card["markets"]["tr"]["reduce"]["mean"], 2) == 10.0
    assert (card["measured"], card["unmeasurable"]) == (1, 1)


def test_verdict_needs_many_weeks_not_just_many_stocks():
    monday = date(2026, 9, 7)
    same_week = [(monday, -3.0)] * 500
    assert _summary(same_week, -1)["verdict"] == "early"
    ten_weeks = [(monday + timedelta(weeks=w), -3.0 + (w % 3) * 0.5) for w in range(10) for _ in range(5)]
    assert _summary(ten_weeks, -1)["verdict"] == "works"
    assert _summary(ten_weeks, 1)["verdict"] == "backwards"
    assert _summary(ten_weeks, 0)["verdict"] == "below"
    noisy = [(monday + timedelta(weeks=w), 3.0 if w % 2 else -3.0) for w in range(10) for _ in range(5)]
    assert _summary(noisy, 1)["verdict"] == "no_difference"


def test_reduce_is_compared_with_watch_of_the_same_day(db):
    days = _weekdays(date(2026, 12, 7), 6)
    _bars(db, "XU100.IS", days, [100] * 6)
    _bars(db, "UP.IS", days, [10, 10, 10, 10, 10, 11])
    _bars(db, "FLAT.IS", days, [10] * 6)
    _signal(db, "UP.IS", days[0], "reduce")
    _signal(db, "FLAT.IS", days[0], "watch")
    card = build_signal_scorecard(db_manager=db, now=NOW)
    assert round(card["spreads"]["reduce"]["mean"], 2) == 10.0
    text = format_signal_scorecard(card)
    assert "Azalt/Sat ile İzle farkı: +10,0 puan (eksi olmalı)" in text
    assert "karar için erken" in text


def test_card_reaches_telegram_command_and_weekly_report(db, tmp_path):
    command, _ = TelegramReportService(db_path=str(tmp_path / "t.db")).handle_command("/karne")
    assert "Henüz sonucu belli olan sinyal yok" in command

    with patch("src.services.signal_scorecard.build_signal_scorecard", side_effect=RuntimeError("db kilitli")):
        assert "hazırlanamadı: db kilitli" in TelegramReportService(db_path="x").handle_command("/karne")[0]

    days = _weekdays(date(2026, 12, 7), 6)
    _bars(db, "XU100.IS", days, [100] * 6)
    _bars(db, "AAA.IS", days, [10] * 6)
    _signal(db, "AAA.IS", days[0], "watch")
    sent = []

    class Notifier:
        def send(self, text, **_):
            sent.append(text)
            return True

    assert maybe_send_weekly_performance_report(
        notifier=Notifier(), db_manager=db, state_path=tmp_path / "s.json", now=NOW, history=lambda *_: {}
    )
    assert "📋 Sinyal Karnesi" in sent[0] and "🟡 İzle: +0,0 puan · 1 sinyal" in sent[0]
    assert not any(ch in CJK for ch in sent[0])
