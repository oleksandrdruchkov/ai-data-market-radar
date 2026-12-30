import pandas as pd

from ui_ladder import ipo_points, quarter_change, ratio_figure


def series(values, ipo):
    return pd.DataFrame({"period_start": pd.date_range("2026-05-31", periods=len(values), freq="ME"),
                         "value": values, "numerator": ipo})


def test_change_against_three_months_earlier():
    assert round(quarter_change(series([0.6, 0.7, 0.7, 0.7, 0.9], [0] * 5)), 2) == 0.2
    assert quarter_change(series([0.6, 0.7], [0, 0])) is None


def test_ipo_marked_only_when_count_grows():
    d = series([0.6] * 5, [None, 1, 1, 2, 1])
    assert list(ipo_points(d).index) == [1, 3]
    assert len(ratio_figure(d, False).data) == 2


def test_no_ipo_data_yet():
    assert len(ratio_figure(series([0.6, 1.4], [None, None]), True).data) == 1


def test_ipo_points_ignores_gaps_in_counts():
    df = pd.DataFrame({"period_start": pd.date_range("2026-12-28", periods=4),
                       "value": [0.89] * 4, "numerator": [2, None, None, 2]})
    assert len(ipo_points(df)) == 1
