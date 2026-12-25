"""Чисті функції collectors/epoch_compute.py (без бази й мережі)."""

from datetime import date

import pandas as pd
import pytest

from collectors.epoch_compute import compute_frontier


def frame(rows):
    return pd.DataFrame(rows, columns=["Model", "Publication date", "Training compute (FLOP)"])


def test_compute_frontier_keeps_records_relative_to_gpt2():
    df = frame([("Old", "2018-01-01", 9e22), ("GPT-2 (1.5B)", "2019-02-14", 2e21), ("A", "2020-01-01", 2e23),
                ("Small", "2021-01-01", 1e22), ("B", "2023-03-15", 2e25), ("NoData", "2025-01-01", None)])
    assert compute_frontier(df) == [(date(2019, 2, 14), 1.0), (date(2020, 1, 1), 100.0), (date(2023, 3, 15), 10000.0)]


def test_compute_frontier_needs_anchor_and_columns():
    with pytest.raises(ValueError):
        compute_frontier(frame([("A", "2020-01-01", 1e23)]))
    with pytest.raises(ValueError):
        compute_frontier(pd.DataFrame({"Model": []}))
