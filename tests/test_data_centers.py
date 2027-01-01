import pandas as pd

from collectors.data_centers import by_quarter
from ui_datacenters import table


def test_state_holds_between_records_and_owner_groups():
    timelines = pd.DataFrame([["A", "2024-01-15", 100], ["A", "2025-06-30", 300], ["B", "2024-05-01", 50]],
                             columns=["Data center", "Date", "Power (MW)"])
    centers = pd.DataFrame([["A", "Meta #confident"], ["B", None]], columns=["Name", "Owner"])
    series = by_quarter(timelines, centers)
    meta = dict((str(d), v) for d, v in series["dc_power_q_meta"])
    assert (meta["2023-12-31"], meta["2024-03-31"], meta["2025-03-31"], meta["2025-06-30"]) == (0, 100, 100, 300)
    assert dict((str(d), v) for d, v in series["dc_power_q_other"])["2024-06-30"] == 50
    rows = pd.DataFrame([{"metric_id": m, "period_start": d.isoformat(), "value": v,
                          "is_estimate": str(d) > "2025-01-01"} for m, p in series.items() for d, v in p])
    gw, now = table(rows)
    assert now == pd.Timestamp("2024-12-31") and round(gw.loc[now].sum(), 3) == 0.15
