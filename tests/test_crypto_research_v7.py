"""Offline checks for the v7 crypto research lab (synthetic prices, no network)."""

import numpy as np
import pandas as pd

from src.quant.crypto_research_v7 import (
    N_TRIALS,
    action_label,
    donchian_position,
    live_engine_states,
    select_monthly_universe,
    simulate,
    sma_band_position,
    split_listing_segments,
)


def _series(values):
    return pd.Series(values, index=pd.date_range("2024-01-01", periods=len(values), freq="D"), dtype=float)


def test_donchian_keeps_position_inside_the_zone_but_does_not_open_there():
    close = _series([100, 100, 100, 100, 110, 108, 101, 104, 106, 112])
    three = donchian_position(close, 4).tolist()
    two = donchian_position(close, 4, three_state=False).tolist()
    # day 5: 108 sits between the midpoint 105 and the high 110 → kept (TUT)
    # day 8: 106 is above the midpoint 105.5 but below the high 110 → 3-state stays out (İZLE)
    assert three == [0, 0, 0, 0, 1, 1, 0, 0, 0, 1]
    assert two == [0, 0, 0, 0, 1, 1, 0, 0, 1, 1]


def test_sma_band_holds_inside_the_band():
    close = _series([100, 100, 100, 110, 104, 98, 92])
    assert sma_band_position(close, window=3, band=0.05).tolist() == [0, 0, 0, 1, 1, 0, 0]
    assert sma_band_position(close, window=3, band=0.0).tolist() == [0, 0, 0, 1, 0, 0, 0]


def test_split_listing_segments_on_gap_and_redenomination_jump():
    days = list(pd.date_range("2022-01-01", periods=40)) + list(pd.date_range("2022-03-01", periods=40))
    close = [1.0] * 40 + [1.0] * 20 + [10.0] * 20  # >7-day gap, then a x10 jump
    df = pd.DataFrame({"close": close}, index=pd.DatetimeIndex(days))
    assert [len(s) for s in split_listing_segments(df, min_bars=10)] == [40, 20, 20]


def test_universe_is_point_in_time_and_drops_dead_coins():
    idx = pd.date_range("2018-01-01", "2019-03-31", freq="D")
    closes = pd.DataFrame(1.0, index=idx, columns=["OLD", "YOUNG", "DEAD"])
    closes.loc[: "2018-11-30", "YOUNG"] = np.nan  # listed 2018-12-01: too young in 2019
    closes.loc["2019-02-10":, "DEAD"] = np.nan  # stops trading mid-February
    qv = pd.DataFrame({"OLD": 5e6, "YOUNG": 9e9, "DEAD": 6e6}, index=idx)
    w = select_monthly_universe(closes, qv, 2, start="2019-01-01")
    assert w.loc["2019-01-15"].to_dict() == {"OLD": 0.5, "YOUNG": 0.0, "DEAD": 0.5}
    assert w.loc["2019-02-15"].to_dict() == {"OLD": 0.5, "YOUNG": 0.0, "DEAD": 0.0}
    assert w.loc["2019-03-15"].to_dict() == {"OLD": 1.0, "YOUNG": 0.0, "DEAD": 0.0}


def test_simulate_trades_at_close_earns_next_day_and_pays_cash_rate():
    idx = pd.date_range("2024-01-01", periods=4, freq="D")
    closes = pd.DataFrame({"A": [100.0, 110.0, 121.0, 121.0]}, index=idx)
    target = pd.DataFrame({"A": [1.0, 1.0, 0.0, 0.0]}, index=idx)
    rf = pd.Series(0.001, index=idx)
    gross, turnover, exposure, cash = simulate(target, target, closes, rf)
    assert np.allclose(gross.to_numpy(), [0.001, 0.10, 0.10, 0.001])  # bought at day-0 close
    assert turnover.tolist() == [1.0, 0.0, 1.0, 0.0]
    assert exposure.tolist() == [1.0, 1.0, 0.0, 0.0]
    delayed, _, _, _ = simulate(target, target, closes, rf, delay=1)
    assert np.allclose(delayed.to_numpy(), [0.001, 0.001, 0.10, 0.0])  # bought a day later


def test_live_engine_states_tut_vs_al_only_twin():
    idx = pd.date_range("2024-01-01", periods=6, freq="D")
    panel = pd.DataFrame(
        {
            "day": idx,
            "asset": "X",
            "raw": ["AL", "IZLE", "IZLE", "AL", "IZLE", "SAT"],
            "held": ["EKLE", "TUT", "AZALT", "EKLE", "TUT", "SAT"],
            "score": 0,
        }
    )
    weights = pd.DataFrame({"X": 1.0}, index=idx)
    assert live_engine_states(panel, weights, with_tut=True)["X"].tolist() == [1, 1, 0.5, 1, 1, 0]
    assert live_engine_states(panel, weights, with_tut=False)["X"].tolist() == [1, 0, 0, 1, 0, 0]


def test_action_labels_and_trial_count():
    assert [action_label(0, 0), action_label(0, 0.4), action_label(0.4, 0.6), action_label(0.6, 0.6),
            action_label(0.6, 0.2), action_label(0.2, 0)] == ["İZLE", "AL", "EKLE", "TUT", "AZALT", "SAT"]
    assert N_TRIALS == 47  # 34 earlier + 13 pre-registered in v7
