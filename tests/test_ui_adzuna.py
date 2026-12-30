import pandas as pd

from ui_adzuna import latest_shares, share_figure, weekly_share


def _daily(start, values):
    return pd.DataFrame({"period_start": pd.date_range(start, periods=len(values)).strftime("%Y-%m-%d"),
                         "value": [str(v) for v in values]})


def test_weekly_share_averages_and_drops_short_weeks():
    # 2026-11-09 - понеділок: повний тиждень і 3 дні наступного
    w = weekly_share(_daily("2026-11-09", [0.10] * 7 + [0.20] * 3))
    assert list(w["week"]) == [pd.Timestamp("2026-11-09")]
    assert round(w["value"].iloc[0], 3) == 0.10


def test_share_figure_one_line_per_country():
    fig = share_figure({"US": _daily("2026-11-09", [0.1] * 7), "DE": pd.DataFrame()})
    assert [t.name for t in fig.data] == ["US", "DE"]
    assert list(fig.data[0].y) == [10.0]


def test_latest_shares_skips_empty_country():
    cells, day = latest_shares({"US": _daily("2026-11-09", [0.1, 0.2]), "DE": pd.DataFrame()})
    assert cells == [("US", 0.2)] and day == "2026-11-10"
