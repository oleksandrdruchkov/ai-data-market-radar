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


def test_leader_label_and_eci_top():
    """Підпис лідера: двоє, якщо другий не менший за 90% першого; назви й години з даних."""
    import pandas as pd
    from ui_overview import eci_top, how_counted, leader_label, metr_leaders, short_name

    rows = pd.DataFrame([
        {"model_name": "GPT-6 Astra", "release_date": "2026-09-03", "value_hours": 40.27, "ci_low": 13.19, "ci_high": 2645},
        {"model_name": "Claude Opus 5.5", "release_date": "2026-09-22", "value_hours": 38.96, "ci_low": 11.91, "ci_high": 1253},
        {"model_name": "Claude Fable 5.1", "release_date": "2026-09-01", "value_hours": 30.21, "ci_low": 11.98, "ci_high": 308},
    ])
    leaders = metr_leaders(rows)
    assert leader_label(leaders, False) == "Astra ≈ Opus 5.5 · ~40 год"
    assert leader_label(metr_leaders(rows.iloc[[0, 2]]), False) == "Astra · ~40 год"
    assert leader_label(metr_leaders(rows.iloc[0:0]), False) == ""
    assert short_name("GPT-5.5") == "GPT-5.5"
    eci = pd.DataFrame([{"release_date": "2026-09-03", "eci": 169.4, "display_name": "A"},
                        {"release_date": "2026-12-11", "eci": 175.0, "display_name": "B"},
                        {"release_date": "2027-05-01", "eci": 190.0, "display_name": "C"}])
    top = eci_top(eci, pd.Timestamp("2026-12-24"))
    assert top["name"] == "B"
    text = how_counted(leaders, pd.Timestamp("2026-09-22"), top, False)
    assert "22.09.2026" in text and "B (175.0" in text and "Claude Opus 5.5: 39.0" in text
    from ui_overview import chart_label
    month = pd.Timestamp("2026-09-01")
    newer = chart_label(leaders, top, month, False)
    assert newer.startswith("<b>Зараз лідер: B</b>") and "09.2026: Astra ≈ Opus 5.5" in newer
    same = chart_label(leaders, {"name": "GPT-6 Astra"}, month, False)
    assert same == "<b>Astra ≈ Opus 5.5 · ~40 год</b>"


def test_history_keeps_only_changes():
    import pandas as pd
    from ui_overview import duration_text, history_points

    t = pd.Series([0.0009, 0.0009, 0.0665, 0.0665, 0.0894],
                  index=pd.to_datetime(["2019-11-01", "2020-01-01", "2023-03-01", "2023-04-01", "2024-01-01"]))
    h = history_points(t)
    assert list(h.index.strftime("%Y-%m")) == ["2019-11", "2023-03"]
    assert duration_text(0.0009, False) == "3 с" and duration_text(0.0674, False) == "4 хв"


def test_simple_view_counts_in_gpt2():
    import pandas as pd
    from ui_overview import count_text, gpt2_series

    aut = {"history": pd.Series([0.0009], index=pd.to_datetime(["2019-11-01"])),
           "measured": pd.Series([0.0674], index=pd.to_datetime(["2023-12-01"]))}
    new = pd.DataFrame({"value_hours": [40.27]}, index=pd.to_datetime(["2026-09-01"]))
    old, upd, unit = gpt2_series(aut, new)
    assert unit == 0.0009 and old.iloc[0] == 1
    assert count_text(upd.iloc[-1]) == "45 000" and count_text(old.iloc[-1]) == "75"


def test_trend_continues_from_eci_after_last_measurement():
    import pandas as pd
    from ui_overview import ECI_PER_DOUBLING, trend_series

    aut = {"history": pd.Series([0.001], index=pd.to_datetime(["2019-11-01"])),
           "measured": pd.Series([10.0], index=pd.to_datetime(["2026-04-01"]))}
    new = pd.DataFrame({"value_hours": [8.0, 40.0]}, index=pd.to_datetime(["2026-05-01", "2026-09-01"]))
    measured = pd.DataFrame({"model_name": ["A"], "release_date": ["2026-09-03"], "value_hours": [40.0],
                             "ci_low": [13.0], "ci_high": [2645.0]})
    eci = pd.DataFrame({"display_name": ["A", "weaker", "Ada", "future"],
                        "release_date": ["2026-09-03", "2026-10-01", "2026-12-21", "2027-05-01"],
                        "eci": [169.0, 165.0, 169.0 + ECI_PER_DOUBLING, 200.0]})
    trend, unit = trend_series(aut, new, measured, eci, pd.Timestamp("2026-12-24"))
    assert unit == 0.001
    assert trend["units"].round().tolist() == [1, 10000, 10000, 40000, 80000]  # лідер не слабшає
    assert trend["name"].iloc[-1] == "Ada" and trend["estimate"].tolist() == [False] * 4 + [True]


def test_estimate_range_follows_eci_bounds():
    import pandas as pd
    from ui_overview import ECI_PER_DOUBLING, estimate_range, trend_note

    trend = pd.DataFrame({"units": [1000.0], "estimate": [True], "name": ["Ada"]})
    eci = pd.DataFrame({"display_name": ["Ada"], "eci": [170.0], "ci_low": [170.0 - ECI_PER_DOUBLING],
                        "ci_high": [170.0 + ECI_PER_DOUBLING]})
    name, lo, hi = estimate_range(trend, eci)
    assert (name, round(lo), round(hi)) == ("Ada", 500, 2000)
    assert "500–2 000" in trend_note(False, (name, lo, hi))
    assert estimate_range(trend.assign(estimate=False), eci) is None
