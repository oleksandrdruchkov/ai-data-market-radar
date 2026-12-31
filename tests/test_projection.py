import pandas as pd

from metrics.projection import doubling_trend


def dates(n, step=2):
    return [pd.Timestamp("2025-01-01") + pd.DateOffset(months=step * i) for i in range(n)]


def test_steady_doubling_is_recovered():
    central, low, high, n = doubling_trend(dates(8), [2 ** (i * 2 / 4) for i in range(8)])
    assert abs(central - 4) < 0.1 and low <= central <= high and high - low < 0.3 and n == 8


def test_old_records_are_outside_the_window():
    d = [pd.Timestamp("2019-01-01")] + dates(6)
    *_, n = doubling_trend(d, [0.001] + [2 ** i for i in range(6)])
    assert n == 6


def test_no_trend_without_enough_records_or_growth():
    assert doubling_trend(dates(4), [1, 2, 4, 8]) is None
    assert doubling_trend(dates(6), [5] * 6) is None
    assert doubling_trend([], []) is None
