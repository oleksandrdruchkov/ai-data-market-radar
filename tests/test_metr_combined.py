import pandas as pd

from ui_overview import combined_frontier


def frame(rows):
    return pd.DataFrame(rows, columns=["model_name", "release_date", "value_hours", "ci_low", "ci_high"])


ROWS = frame([("a", "2026-04-23", 11.0, 6.0, 18.0), ("b", "2026-06-09", 15.6, 9.0, 32.0),
              ("c", "2026-07-09", 11.9, 6.5, 20.0), ("d", "2026-09-03", 40.3, 13.0, 2645.0)])


def test_leader_by_month_only_after_old_series():
    g = combined_frontier(ROWS, pd.Timestamp("2026-04-01"))
    assert list(g.index.strftime("%m")) == ["05", "06", "07", "08", "09"]   # не далі останнього виміру
    assert list(g["model_name"]) == ["a", "b", "b", "b", "d"]               # слабша модель не знижує лінію


def test_no_data():
    assert combined_frontier(pd.DataFrame(), pd.Timestamp("2026-04-01")).empty
    assert combined_frontier(None, pd.Timestamp("2026-04-01")).empty
