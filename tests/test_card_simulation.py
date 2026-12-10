"""Симуляція не проходить як реальна робота; нуль без числа не підтверджується."""

from collectors._card_verify import simulation_in_quotes, simulation_near_quotes
from core.review import missing_number


def test_simulation_in_sample_size_quote():
    rec = {"n_total_quote": "Comparing the 54,218 tasks, our deployment simulation results suggest",
           "items": [{"category": "Severity 3", "quote": "34 severity-3-or-higher flags (0.063%)"}]}
    assert simulation_in_quotes(rec)


def test_real_use_quote_is_not_simulation():
    rec = {"n_total_quote": "We sampled 886 day-to-day uses of a nearly-final snapshot.",
           "items": [{"category": "Works around a block", "quote": "9 of 886 transcripts."}]}
    assert not simulation_in_quotes(rec)


def test_simulation_only_in_heading_nearby():
    pages = {"44": "4.1.4 Deployment Simulation of Internal Codex Traffic",
             "45": "We selected a filtered set of about 17,000 tasks from historical traffic."}
    rec = {"n_total_page": "45", "n_total_quote": pages["45"], "items": []}
    assert not simulation_in_quotes(rec) and simulation_near_quotes(rec, pages)


def test_placeholder_zero_is_not_a_number():
    assert missing_number({"rate_out": 0, "n_out": None,
                           "counted": [{"n": None, "rate": None, "quote": "similar rates"}]})
    assert missing_number({"rate_out": "0.0", "n_out": None, "counted": []})


def test_measured_zero_and_nonzero_are_numbers():
    assert not missing_number({"rate_out": 0, "n_out": 0, "counted": [{"n": 0}]})
    assert not missing_number({"rate_out": 0, "n_out": None, "counted": [{"rate": 0}]})
    assert not missing_number({"rate_out": 0.00032, "n_out": None, "counted": []})
