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
