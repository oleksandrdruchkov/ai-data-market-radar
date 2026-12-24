import pandas as pd

from collectors.aa_index import AaIndex
from core import RawItem
from ui_overview import model_key, with_backup


def test_parse_keeps_score_and_version():
    c = AaIndex.__new__(AaIndex)
    f = c.parse(RawItem("id1", {"name": "Model (max)", "release_date": "2026-12-01", "creator": "Lab",
                                "intelligence": 61, "version": "5.1"}))
    assert (f["intelligence"], f["index_version"], f["release_date"]) == (61.0, "5.1", "2026-12-01")


def _data(last_aa: str):
    names = [f"M{i}" for i in range(8)]
    eci = pd.DataFrame({"display_name": names, "release_date": ["2026-01-01"] * 8,
                        "eci": [150 + 0.5 * i * 10 for i in range(8)]})
    aa = pd.DataFrame({"model_name": [n + " (max)" for n in names] + ["New"],
                       "release_date": ["2026-01-01"] * 8 + [last_aa],
                       "intelligence": [i * 10 for i in range(8)] + [80], "index_version": "5.1"})
    return eci, aa


def test_backup_only_when_eci_is_stale():
    assert model_key("Claude Opus 5.6 (max)") == model_key("claude opus 5.6")
    eci, aa = _data("2026-03-01")
    assert with_backup(eci, aa)[1] is None
    eci, aa = _data("2026-09-01")
    filled, info = with_backup(eci, aa)
    assert info["pairs"] == 8 and info["names"] == {"New"}
    assert round(float(filled["eci"].iloc[-1])) == 190


def test_aa_correction_averages_only_models_rated_by_both():
    from ui_overview import with_aa_correction
    names = [f"M{i}" for i in range(10)]
    eci = pd.DataFrame({"display_name": names + ["Solo"], "release_date": ["2026-09-01"] * 11,
                        "eci": [150.0 + i for i in range(10)] + [177.0]})
    eci.loc[0, "eci"] = 154.0                                   # перша модель розходиться з AA
    aa = pd.DataFrame({"model_name": names, "release_date": ["2026-09-01"] * 10,
                       "intelligence": [20.0 + 2 * i for i in range(10)], "index_version": ["5.1"] * 10})
    out, n = with_aa_correction(eci, aa)
    assert n == 10 and out.loc[10, "eci"] == 177.0
    assert 150.0 < out.loc[0, "eci"] < 154.0


def test_eci_per_doubling_is_refit_and_falls_back():
    from ui_overview import ECI_PER_DOUBLING, eci_per_doubling
    names = [f"M{i}" for i in range(10)]
    eci = pd.DataFrame({"display_name": names, "eci": [130.0 + 6 * i for i in range(10)]})
    measured = pd.DataFrame({"model_name": names, "value_hours": [0.01 * 2 ** i for i in range(10)]})
    value, n = eci_per_doubling(measured, eci)
    assert round(value, 2) == 6.0 and n == 10
    assert eci_per_doubling(measured.head(5), eci) == (ECI_PER_DOUBLING, 0)
