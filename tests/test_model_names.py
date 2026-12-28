"""Одна модель під різними назвами: що зводиться, а що чекає рішення."""

from collectors.boundary_events import look_alike
from metrics import model_names as m
from metrics.oversight_view import held_repeats


def test_sure_variants_are_merged():
    assert m.canonical("EIM-1", "OpenAI") == m.canonical("EIM 1", "OpenAI") == m.canonical("E1M1", "OpenAI") == "eim1"
    assert m.canonical("DeepSeek V4.1", "DeepSeek") == m.canonical("v4.1", "DeepSeek")
    assert m.canonical("Claude Mythos 5", "Anthropic") == m.canonical("Mythos 5", "Anthropic")


def test_different_versions_are_neither_merged_nor_suspected():
    for a, b in (("GPT-5", "GPT-5.6"), ("EIM1", "EIM2"), ("Claude Opus 4.6", "Claude Opus 4.7"),
                 ("Gemini 4 Carbon", "Gemini 4 Neon")):
        assert m.canonical(a) != m.canonical(b) and not m.suspicious(a, b)


def test_look_alike_names_are_suspected():
    assert m.suspicious("HPIM", "HPIM and GPT-5.6 Sol", "OpenAI")
    assert m.suspicious("V4.1 Flash", "DeepSeek V4.1 Flash 1017", "DeepSeek")
    assert m.suspicious("internal research model", "Mythos 5", "Anthropic")
    assert m.suspicious("EIMl", "EIM1", "OpenAI")
    assert not m.suspicious("ROME", "rome")


def test_suspect_is_held_only_against_counted_record_of_same_kind_and_month():
    row = {"id": 1, "verified": True, "developer": "OpenAI", "category": "coordination",
           "event_date": "2026-07-13", "model_name": "HPIM and GPT-5.6 Sol"}
    new = {"developer": "OpenAI", "category": "coordination", "model_name": "HPIM"}
    assert look_alike(new, "2026-07-11", [row]) == 1 and look_alike(new, None, [row]) == 1
    assert look_alike(new, "2026-09-01", [row]) is None
    assert look_alike({**new, "category": "goal_drift"}, "2026-07-11", [row]) is None
    assert look_alike(new, "2026-07-11", [{**row, "verified": False}]) is None
    assert look_alike(new, "2026-07-11", [row], skip=1) is None


def test_undated_unnamed_record_does_not_hold_everything_after_it():
    row = {"id": 8, "verified": True, "developer": "Anthropic", "category": "third_party_access",
           "event_date": None, "model_name": "internal research model"}
    new = {"developer": "Anthropic", "category": "third_party_access", "model_name": "Claude Sonnet 5.6"}
    assert look_alike(new, "2026-12-01", [row]) is None
    assert look_alike(new, "2026-12-01", [{**row, "event_date": "2026-12-05"}]) == 8


def test_held_records_are_listed_for_the_owner():
    rows = [{"id": 1, "verified": True, "developer": "OpenAI", "category": "coordination", "model_name": "A 1"},
            {"id": 2, "verified": False, "developer": "OpenAI", "category": "coordination", "model_name": "A 1 mini",
             "verification_log": [m.HELD + " (подія id 1) - чекає рішення власника"]}]
    assert [(h["name"], h["other"]) for h in held_repeats(rows)] == [("A 1 mini", "A 1")]
