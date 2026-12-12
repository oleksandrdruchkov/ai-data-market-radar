"""Чисті функції collectors/epoch_extra.py (без бази й мережі)."""

from datetime import date

import pandas as pd
import pytest

from collectors.epoch_extra import rli_frontier, open_weight_lag


def test_rli_frontier_keeps_only_records_in_percent():
    df = pd.DataFrame({"Release date": ["2026-01-01", "2026-02-01", "2026-03-01", None],
                       "Score": [0.10, 0.05, 0.4125, 0.9]})
    assert rli_frontier(df) == [(date(2026, 1, 1), 10.0), (date(2026, 3, 1), 41.25)]


def test_rli_frontier_rejects_percent_input():
    with pytest.raises(ValueError):
        rli_frontier(pd.DataFrame({"Release date": ["2026-01-01"], "Score": [41.25]}))


def test_open_weight_lag_days():
    df = pd.DataFrame({
        "date": ["2026-01-01", "2026-03-01", "2026-04-01", "2026-05-01", "2026-06-01", "2026-07-01"],
        "eci": [150, 160, 151, 149, 170, 200],
        "Accessibility group": ["Closed weights", "Closed weights", "Open weights",
                                "Open weights", "Open weights", "Other"],
    })
    # 151 -> перша закрита з ECI >= 151 вийшла 1 березня; 149 - не рекорд;
    # 170 - ще жодна закрита не досягла; "Other" не враховується.
    assert open_weight_lag(df) == [(date(2026, 4, 1), 31.0)]
