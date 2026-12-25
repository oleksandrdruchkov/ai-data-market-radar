"""Чисті функції collectors/epoch_compute.py і друга лінія головного графіка (без бази й мережі)."""

from datetime import date

import pandas as pd
import pytest

from collectors.epoch_compute import compute_frontier
from ui_overview import compute_line, legend_html, simple_figure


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


def trend():
    return pd.DataFrame({"units": [1.0, 1000.0], "estimate": [False, True], "name": ["GPT-2", "GPT-Ada"]},
                        index=pd.to_datetime(["2019-02-14", "2026-12-01"]))


def test_simple_figure_without_compute_data_is_one_line():
    fig = simple_figure(trend(), 1.0, False, compute_line(pd.DataFrame()))
    assert len(fig.data) == 2 and len(fig.layout.annotations) == 2


def test_simple_figure_adds_compute_line_to_last_known_point():
    raw = pd.DataFrame({"period_start": pd.to_datetime(["2019-02-14", "2026-09-03"]), "value": [1.0, 490000.0]})
    line = compute_line(raw)
    fig = simple_figure(trend(), 1.0, False, line)
    assert len(fig.data) == 4 and list(fig.data[2].y) == [1.0, 490000.0]
    assert pd.Timestamp(fig.data[2].x[-1]) == pd.Timestamp("2026-09-03")
    assert fig.layout.yaxis.range[1] > 5.69
    html = legend_html(trend(), line, False)
    assert "Витрати на навчання" in html and "Що вміє" in html
