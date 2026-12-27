# -*- coding: utf-8 -*-
"""Signal scorecard: how every AI signal, "watch" included, did against its market index.

Read-only. For each stock and session day the last signal counts once. Its return over
``horizon`` index trading days is compared with the index over exactly the same days.

Signals of one day (and overlapping 5-day windows) share the same market moves, so they are
not independent samples. Confidence intervals therefore resample whole weeks, and no verdict
is given before ``MIN_WEEKS`` different weeks and ``MIN_SIGNALS`` signals exist.
"""

from __future__ import annotations

import bisect
import random
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from src.services.paper_trading_benchmark import BENCHMARKS

WINDOW_DAYS = 90
DEFAULT_HORIZON = 5
MIN_SIGNALS = 30
MIN_WEEKS = 8

# group -> (label, sign the excess return should have when the signal works; 0 = no claim)
GROUPS: Dict[str, Tuple[str, int]] = {
    "buy": ("🟢 Al", 1),
    "hold": ("🔵 Tut", 0),
    "watch": ("🟡 İzle", 0),
    "reduce": ("🟠 Azalt", -1),
    "sell": ("🔴 Sat", -1),
}
_ACTION_GROUP = {
    "buy": "buy", "add": "buy", "hold": "hold", "watch": "watch",
    "reduce": "reduce", "sell": "sell", "avoid": "sell",
}
_MARKET_TITLES = {"tr": "🇹🇷 BIST (BIST 100'e göre)", "us": "🇺🇸 ABD (S&P 500'e göre)"}

Sample = Tuple[date, float]  # (start day, value in percentage points)


def _summary(samples: Sequence[Sample], expected: int = 0) -> Dict[str, Any]:
    """Mean with a week-clustered bootstrap 90% interval and a verdict."""
    weeks: Dict[Tuple[int, int], List[float]] = defaultdict(list)
    for day, value in samples:
        weeks[tuple(day.isocalendar())[:2]].append(value)
    n = len(samples)
    out: Dict[str, Any] = {
        "n": n,
        "days": len({day for day, _ in samples}),
        "weeks": len(weeks),
        "mean": sum(v for _, v in samples) / n if n else None,
        "ci90": None,
        "verdict": "early" if n else "none",
    }
    if n < MIN_SIGNALS or len(weeks) < MIN_WEEKS:
        return out
    clusters = [(sum(values), len(values)) for values in weeks.values()]
    rng = random.Random(42)
    means = []
    for _ in range(1000):
        picked = rng.choices(clusters, k=len(clusters))
        means.append(sum(total for total, _ in picked) / sum(count for _, count in picked))
    means.sort()
    low, high = means[49], means[949]
    out["ci90"] = (low, high)
    if low <= 0 <= high:
        out["verdict"] = "no_difference"
    elif expected:
        out["verdict"] = "works" if (low > 0) == (expected > 0) else "backwards"
    else:
        out["verdict"] = "above" if low > 0 else "below"
    return out


def _load(db_manager: Any, since: datetime, market: Optional[str]):
    from src.services.decision_signal_outcome_service import DecisionSignalOutcomeService
    from src.storage import DecisionSignalRecord as Signal, StockDaily

    service = DecisionSignalOutcomeService(db_manager=db_manager)
    with service.repo.db.get_session() as session:
        query = session.query(
            Signal.id, Signal.stock_code, Signal.market, Signal.action, Signal.created_at, Signal.metadata_json
        ).filter(Signal.created_at >= since)
        if market:
            query = query.filter(Signal.market == market)
        signals = [
            (row.id, str(row.stock_code), str(row.market or "").lower(), str(row.action or "").lower(),
             service._anchor_date(row))
            for row in query.order_by(Signal.id)
        ]
        codes = {code for _, code, _, _, _ in signals} | {cfg["index"] for cfg in BENCHMARKS.values()}
        closes: Dict[str, Dict[date, float]] = defaultdict(dict)
        bars = session.query(StockDaily.code, StockDaily.date, StockDaily.close).filter(
            StockDaily.code.in_(codes), StockDaily.date >= since.date() - timedelta(days=15)
        )
        for code, day, close in bars:
            if close and close > 0:
                closes[code][day] = float(close)
    return signals, closes


def _possible_return(market: str, pct: float, horizon: int) -> bool:
    """BIST moves at most 10% a day; anything beyond is an unadjusted split or bonus issue."""
    return market != "tr" or (0.89 ** horizon - 1) * 100 <= pct <= (1.11 ** horizon - 1) * 100


def _day_spreads(samples: Iterable[Tuple[str, str, date, float]], groups: Sequence[str]) -> List[Sample]:
    """Mean return of ``groups`` minus "watch" for each market day that has both."""
    by_day: Dict[Tuple[str, date], Dict[bool, List[float]]] = defaultdict(lambda: {True: [], False: []})
    for market, group, day, excess in samples:
        if group in groups or group == "watch":
            by_day[(market, day)][group != "watch"].append(excess)
    return [
        (day, sum(sides[True]) / len(sides[True]) - sum(sides[False]) / len(sides[False]))
        for (_, day), sides in sorted(by_day.items(), key=lambda item: item[0][1])
        if sides[True] and sides[False]
    ]


def build_signal_scorecard(
    *,
    db_manager: Optional[Any] = None,
    horizon: int = DEFAULT_HORIZON,
    market: Optional[str] = None,
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    end = now or datetime.now(timezone.utc)
    since = end.replace(tzinfo=None) - timedelta(days=WINDOW_DAYS)
    signals, closes = _load(db_manager, since, market)
    calendars = {mkt: sorted(closes.get(cfg["index"], {})) for mkt, cfg in BENCHMARKS.items()}

    latest: Dict[Tuple[str, str, date], str] = {}
    unmeasurable = 0
    for _, code, mkt, action, anchor in signals:  # id order: the day's last signal wins
        group, calendar = _ACTION_GROUP.get(action), calendars.get(mkt)
        position = bisect.bisect_right(calendar, anchor) - 1 if calendar and anchor else -1
        # A weekend or holiday signal starts from the last close before it.
        if group is None or position < 0 or (anchor - calendar[position]).days > 5:
            unmeasurable += 1
            continue
        latest[(mkt, code, calendar[position])] = group

    samples: List[Tuple[str, str, date, float]] = []
    pending = 0
    for (mkt, code, start), group in latest.items():
        calendar, index = calendars[mkt], closes[BENCHMARKS[mkt]["index"]]
        position = bisect.bisect_left(calendar, start) + horizon
        if position >= len(calendar):
            pending += 1
            continue
        finish, bars = calendar[position], closes.get(code, {})
        if start not in bars or finish not in bars:
            unmeasurable += 1
            continue
        stock_pct = (bars[finish] / bars[start] - 1) * 100
        if not _possible_return(mkt, stock_pct, horizon):
            unmeasurable += 1
            continue
        samples.append((mkt, group, start, stock_pct - (index[finish] / index[start] - 1) * 100))

    history: Dict[Tuple[str, str], List[Tuple[date, str]]] = defaultdict(list)
    for (mkt, code, start), group in latest.items():
        history[(mkt, code)].append((start, group))
    steps = changes = 0
    for items in history.values():
        ordered = [group for _, group in sorted(items)]
        steps += len(ordered) - 1
        changes += sum(a != b for a, b in zip(ordered, ordered[1:]))

    return {
        "horizon": horizon,
        "window_days": WINDOW_DAYS,
        "markets": {
            mkt: {
                group: _summary([(d, x) for m, g, d, x in samples if m == mkt and g == group], expected)
                for group, (_, expected) in GROUPS.items()
            }
            for mkt in BENCHMARKS
            if any(m == mkt for m, _, _, _ in samples)
        },
        "spreads": {
            "buy": _summary(_day_spreads(samples, ("buy",)), 1),
            "reduce": _summary(_day_spreads(samples, ("reduce", "sell")), -1),
        },
        "measured": len(samples),
        "pending": pending,
        "unmeasurable": unmeasurable,
        "changes": changes,
        "change_steps": steps,
    }


def _points(value: float) -> str:
    return f"{value:+.1f}".replace(".", ",").replace("-", "−") + " puan"


def _verdict_text(summary: Dict[str, Any]) -> str:
    return {
        "early": "⏳ karar için erken",
        "no_difference": "➖ fark şansla açıklanabilir",
        "works": "✅ işe yarıyor",
        "backwards": "❌ ters çalışıyor",
        "above": "endeksten iyi",
        "below": "endeksten kötü",
    }[summary["verdict"]]


def format_signal_scorecard(card: Dict[str, Any]) -> str:
    title = f"📋 Sinyal Karnesi — son {card['window_days']} gün"
    if not card["measured"]:
        return f"{title}\n\nHenüz sonucu belli olan sinyal yok ({card['pending']} sinyal bekliyor)."
    lines = [
        title,
        f"Sinyalden {card['horizon']} işlem günü sonra hisse, endeksten kaç puan farklı? Artı: endeksten iyi.",
    ]
    for market, groups in card["markets"].items():
        lines += ["", _MARKET_TITLES[market]]
        for group, (label, _) in GROUPS.items():
            item = groups[group]
            if item["n"]:
                lines.append(
                    f"• {label}: {_points(item['mean'])} · {item['n']} sinyal, {item['days']} gün — {_verdict_text(item)}"
                )
    spread_lines = [
        f"• {label}: {_points(item['mean'])} ({hint}) · {item['n']} gün — {_verdict_text(item)}"
        for label, hint, item in (
            ("Al ile İzle farkı", "artı olmalı", card["spreads"]["buy"]),
            ("Azalt/Sat ile İzle farkı", "eksi olmalı", card["spreads"]["reduce"]),
        )
        if item["n"]
    ]
    if spread_lines:
        lines += ["", "🔍 Öneriler hisseleri ayırt edebiliyor mu? (aynı gün, aynı borsa)", *spread_lines]
    lines.append("")
    if card["change_steps"]:
        share = card["changes"] / card["change_steps"] * 100
        lines.append(f"🔁 Aynı hissede önerinin bir sonraki sinyalde değişme oranı: %{share:.0f}")
    lines.append(f"Ölçülen {card['measured']} · sonucu beklenen {card['pending']} · ölçülemeyen {card['unmeasurable']}")
    if any(item["verdict"] == "early" for groups in (*card["markets"].values(), card["spreads"]) for item in groups.values()):
        lines.append(f"⏳ Hüküm için en az {MIN_SIGNALS} örnek ve {MIN_WEEKS} ayrı hafta gerekir.")
    lines.append("Geçmiş ölçümdür; işlem maliyeti dahil değildir, al-sat tavsiyesi değildir.")
    return "\n".join(lines)


__all__ = ["build_signal_scorecard", "format_signal_scorecard"]
