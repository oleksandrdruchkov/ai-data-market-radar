import pandas as pd
import pytest

from collectors.chip_owners import COLS, by_owner
from ui_chips import owned


def _df(rows):
    return pd.DataFrame(rows, columns=COLS)


def test_carry_forward_and_incomplete_quarter():
    series, full_to = by_owner(_df([
        ["Nvidia", "Meta", "2025-12-31", 10, 5, None], ["AMD", "Meta", "2025-12-31", 2, 2, None],
        ["Nvidia", "Meta", "2026-03-31", 30, 15, True]]))
    assert str(full_to) == "2025-12-31"
    rows = pd.DataFrame([{"metric_id": m, "period_start": d.isoformat(), "value": v, "is_estimate": d > full_to}
                         for m, points in series.items() for d, v in points])
    table, to = owned(rows, "h100e")
    assert to == pd.Timestamp("2025-12-31")
    assert list(table["Meta"]) == [12, 32]          # AMD перенесено з минулого кварталу


def test_unknown_owner_fails():
    with pytest.raises(ValueError):
        by_owner(_df([["Nvidia", "Apple", "2025-12-31", 1, 1, None]]))
