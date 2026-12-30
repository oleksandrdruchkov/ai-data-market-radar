from datetime import date

from collectors._sec_common import load_companies, resolve_ciks, with_listed_tickers
from metrics.freshness import as_of_note
from metrics.leader_ring import LABS, breaches, labs_for, ring_figure
from metrics.release_cadence import lab_map


def test_new_developer_gets_a_sector_and_alias_is_merged():
    def ev(dev):
        return {"developer": dev, "verified": True, "real_systems": True, "category": "third_party_access"}
    events = [ev("Moonshot AI"), ev("NewLab")]
    assert breaches(events) == {"Moonshot": 1, "NewLab": 1}
    assert labs_for(events) == LABS + ["NewLab"]
    assert len(ring_figure(events, False).data[0].theta) == len(LABS) + 1


def test_lab_joins_only_with_enough_close_models():
    def m(org, eci, n):
        return [{"organization": org, "eci": eci, "release_date": "2026-10-01"}] * n
    models = m("OpenAI", 170, 1) + m("Near", 162, 5) + m("Far", 150, 9) + m("Few", 169, 4) + m("A,B", 170, 6)
    labs = lab_map(models, date(2026, 12, 30))
    assert "Near" in labs and not {"Far", "Few", "A,B"} & set(labs)


def test_ticker_is_found_by_name_after_listing():
    tickers = {"0": {"ticker": "OAIX", "title": "OpenAI Index Fund", "cik_str": 1},
               "1": {"ticker": "OPAI", "title": "OpenAI Group PBC", "cik_str": 2}}
    companies = [c for c in with_listed_tickers(tickers, load_companies()) if c.label == "OpenAI"]
    assert resolve_ciks(tickers, companies)[0] == {"OPAI": 2}
    assert [c.ticker for c in with_listed_tickers({}, load_companies()) if c.label == "OpenAI"] == [""]


def test_as_of_warns_after_90_days():
    today = date(2026, 12, 30)
    assert "⚠️" not in as_of_note("x", "2026-11-20", False, today)
    assert "понад 90" in as_of_note("x", "2026-07-13", False, today)
    assert as_of_note("x", None, False, today) == ""
