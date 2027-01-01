import pandas as pd

from ui_overview import compute_growth


def test_compute_growth_rebased_to_base_month():
    rows = pd.DataFrame({"period_start": pd.to_datetime(["2023-03-15", "2023-12-06", "2025-02-17"]),
                         "value": [10.0, 20.0, 80.0]})
    s = compute_growth(rows, pd.Timestamp("2027-01-01"))
    assert list(s) == [1.0, 4.0, 4.0]
    assert s.index[0] == pd.Timestamp("2023-12-01")
    assert s.index[-1] == pd.Timestamp("2027-01-01")


def test_compute_growth_without_base_is_empty():
    assert compute_growth(pd.DataFrame(), pd.Timestamp("2027-01-01")).empty
    late = pd.DataFrame({"period_start": pd.to_datetime(["2025-02-17"]), "value": [80.0]})
    assert compute_growth(late, pd.Timestamp("2027-01-01")).empty
