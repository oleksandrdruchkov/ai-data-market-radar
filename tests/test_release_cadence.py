from datetime import date

from metrics.release_cadence import (acceleration, build_rows, intervals, lab_waits, median_interval, records_by_lab)


def m(org, d, eci, name="m"):
    return {"organization": org, "release_date": d, "eci": eci, "display_name": name}


def test_record_needs_more_than_one_point_and_same_day_merges():
    recs = records_by_lab([m("OpenAI", "2025-01-01", 100), m("OpenAI", "2025-02-01", 100.9),   # не рекорд: лише +0.9
                           m("OpenAI", "2025-03-01", 101.5, "a"), m("OpenAI", "2025-03-01", 103, "b"),  # один день: лишається вищий
                           m("OpenAI", "2025-04-01", 102)])                                      # нижче - не рекорд
    assert [(d.isoformat(), v) for d, v, _ in recs["OpenAI"]] == [("2025-01-01", 100.0), ("2025-03-01", 103.0)]
    assert recs["OpenAI"][1][2] == "b"


def test_google_entries_merge_and_unknown_labs_are_ignored():
    recs = records_by_lab([m("Google DeepMind", "2025-01-01", 100), m("Google", "2025-03-01", 110),
                           m("Mistral", "2025-01-01", 120), m("OpenAI", "2025-01-01", None)])
    assert list(recs) == ["Google"] and len(recs["Google"]) == 2


def test_intervals_before_series_start_are_dropped():
    recs = records_by_lab([m("xAI", "2022-12-01", 100), m("xAI", "2023-02-01", 110), m("xAI", "2023-05-01", 120)])
    ivs = intervals(recs)
    assert ivs == []                                    # обидва інтервали починаються до 2023-03-01
    recs = records_by_lab([m("xAI", "2023-03-05", 100), m("xAI", "2023-06-03", 110)])
    assert intervals(recs)[0]["days"] == 90


def test_too_little_data_gives_no_value():
    models = [m("OpenAI", f"2025-{i:02d}-01", 100 + 5 * i) for i in range(1, 6)]
    assert median_interval(intervals(records_by_lab(models)), date(2025, 7, 1)) is None
    assert acceleration(intervals(records_by_lab(models)), date(2025, 7, 1)) is None
    assert all(r["metric_id"] in ("frontier_eci", "frontier_eci_gain_12m") for r in build_rows(models, date(2025, 7, 1)))


def test_shrinking_gaps_give_factor_above_one():
    models = []
    for lab, shift in (("OpenAI", 0), ("Anthropic", 10), ("Google", 20), ("xAI", 30)):
        d, gap, eci = date(2023, 4, 1).toordinal() + shift, 200.0, 100.0
        for _ in range(9):
            models.append(m(lab, date.fromordinal(int(d)).isoformat(), eci))
            d += gap
            gap *= 0.8
            eci += 5
    acc = acceleration(intervals(records_by_lab(models)), date(2027, 1, 1))
    assert acc is not None and acc[0] > 1.3 and acc[1] <= acc[0] <= acc[2]


def test_current_month_is_estimate_and_lab_waits():
    models = [m("OpenAI", "2025-01-01", 100), m("OpenAI", "2025-03-01", 110, "x")]
    rows = build_rows(models, date(2025, 3, 15))
    cur = [r for r in rows if r["period_start"] == "2025-03-01"]
    assert cur and all(r["is_estimate"] for r in cur)
    assert not any(r["is_estimate"] for r in rows if r["period_start"] == "2025-02-01")
    w = lab_waits(models, date(2025, 3, 11))[0]
    assert w["lab"] == "OpenAI" and w["waiting_days"] == 10 and w["model"] == "x" and w["median_interval"] == 59


def test_half_year_medians_only_complete_halves_with_enough_gaps():
    from metrics.release_cadence import half_year_medians
    ivs = ([{"lab": "A", "end": date(2025, 2, d), "days": 40 + d} for d in range(1, 11)]       # 10 інтервалів у 2025H1
           + [{"lab": "A", "end": date(2025, 8, d), "days": 20} for d in range(1, 4)]          # лише 3 у 2025H2: замало
           + [{"lab": "A", "end": date(2026, 2, d), "days": 10} for d in range(1, 10)])        # 9 у 2026H1
    out = half_year_medians(ivs, date(2026, 12, 20))
    assert [(h["start"].isoformat(), h["n"]) for h in out] == [("2025-01-01", 10), ("2026-01-01", 9)]
    assert out[0]["median"] == 45.5 and out[1]["median"] == 10.0
    assert out[0]["start"] < out[0]["mid"] < out[0]["end"]
    # півріччя, що ще не закінчилось, не показується навіть із достатньою кількістю інтервалів
    assert [h["start"].isoformat() for h in half_year_medians(ivs, date(2026, 6, 30))] == ["2025-01-01"]


def test_latest_picks_newest_period_or_none():
    from metrics.release_cadence import latest
    rows = [{"metric_id": "x", "period_start": "2026-01-01", "value": 1}, {"metric_id": "x", "period_start": "2026-03-01", "value": 3},
            {"metric_id": "y", "period_start": "2026-05-01", "value": 9}]
    assert latest(rows, "x")["value"] == 3 and latest(rows, "z") is None
