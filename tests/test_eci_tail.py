import pandas as pd

from ui_overview import eci_tail


def test_eci_tail_keeps_only_estimated_points_in_hours():
    trend = pd.DataFrame({"units": [1.0, 600.0, 900.0], "estimate": [False, False, True],
                          "name": ["", "", "GPT-Ada"]},
                         index=pd.to_datetime(["2023-12-01", "2026-09-01", "2026-12-21"]))
    tail = eci_tail(trend, 0.5)
    assert list(tail.index) == [pd.Timestamp("2026-12-21")]
    assert tail["hours"].tolist() == [450.0] and tail["name"].tolist() == ["GPT-Ada"]


def test_eci_tail_empty_without_estimate():
    assert eci_tail(pd.DataFrame(columns=["units", "estimate", "name"]), 1.0).empty
