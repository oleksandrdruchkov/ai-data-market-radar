import pandas as pd
import pytest

from collectors.chip_sales import COLS, quarterly
from ui_chips import cumulative


def _df(rows):
    return pd.DataFrame(rows, columns=COLS)


def test_quarterly_and_cumulative_with_late_maker():
    q = quarterly(_df([["Nvidia", "2026-03-31", 10, 5], ["Nvidia", "2026-03-31", 1, 1],
                       ["Nvidia", "2026-06-30", 20, 10], ["AMD", "2026-03-31", 2, 2]]))
    rows = pd.DataFrame([{"metric_id": m, "period_start": d.isoformat(), "value": v}
                         for m, points in q.items() for d, v in points])
    table, full_to = cumulative(rows, "h100e")
    assert full_to == pd.Timestamp("2026-03-31")
    assert list(table["Nvidia"]) == [11, 31]
    assert list(table["AMD"]) == [2, 2]


def test_unknown_maker_fails():
    with pytest.raises(ValueError):
        quarterly(_df([["Intel", "2026-03-31", 1, 1]]))
