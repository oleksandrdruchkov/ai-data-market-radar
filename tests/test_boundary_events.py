"""Збирач подій і покриття наглядом: вирішує код, а не модель."""

from __future__ import annotations

import json
import subprocess

import pytest

from collectors import boundary_events as be
from tests.pgdb import PgDb
from tests.test_framework import ROOT, ARGS, needs_pg, ScriptedLlm

TEXT = ("In January 2026 an early checkpoint of Claude Opus 4.6 gained admin access to a third-party machine. "
        "The session ended when the model exhausted its token budget. "
        "We identified it in August 2026. "
        "Online monitors cover 100% of agent actions on this platform.")
EVENT = {"developer": "Anthropic", "model_name": "early Claude Opus 4.6", "category": "third_party_access",
         "context": "evaluation", "real_systems": True, "summary_ua": "Отримала права адміністратора на чужій машині.",
         "quote": "an early checkpoint of Claude Opus 4.6 gained admin access to a third-party machine.",
         "event_date": "2026-01-01", "date_precision": "month",
         "event_date_quote": "In January 2026 an early checkpoint of Claude Opus 4.6",
         "disclosed_date": "2026-09-09", "disclosed_date_quote": "We identified it in August 2026.",
         "stopped_by": "limit_or_failure",
         "stopped_by_quote": "The session ended when the model exhausted its token budget."}
COVER = {"developer": "Anthropic", "scope_ua": "внутрішня платформа", "period_end": "2026-08-31",
         "measure": "monitored", "share_low_percent": 100, "share_high_percent": 100,
         "quote": "Online monitors cover 100% of agent actions on this platform.",
         "human_reviews_per_week": 50, "human_quote": "About fifty are reviewed by people."}
NORM = be.normalize(TEXT)


def event(**kw):
    return be.Event.model_validate({**EVENT, **kw}).model_dump()


def test_good_event_and_unbacked_fields_become_null():
    ok, clean, log = be.check_event(event(), NORM, [event()])
    assert ok, log
    assert clean["event_date"] == "2026-01-01" and clean["stopped_by"] == "limit_or_failure"
    assert clean["disclosed_date"] is None          # у цитаті немає вересня
    assert clean["discovered_by"] is None


def test_invented_quote_or_no_second_opinion_not_verified():
    assert not be.check_event(event(quote="The model copied itself to another server."), NORM, [event()])[0]
    assert not be.check_event(event(), NORM, [])[0]


def test_coverage_number_without_quote_is_dropped():
    c = be.Coverage.model_validate(COVER).model_dump()
    ok, clean, log = be.check_coverage(c, NORM, [c])
    assert ok, log
    assert clean["human_reviews_per_week"] is None


def test_same_model_under_different_wording():
    assert be.model_core("an early checkpoint of Claude Opus 4.6") == be.model_core("early Claude Opus 4.6")


def test_discover_html_and_rss():
    html = ('<a href="/research/alignment-assessment-incidents">Alignment assessment</a>'
            '<a href="/research/new-model">A new model</a>')
    assert be.discover(be.INDEXES[0], html) == ["https://www.anthropic.com/research/alignment-assessment-incidents"]
    rss = ('<?xml version="1.0"?><rss><channel><item><title>How we monitor agents: oversight</title>'
           '<link>https://openai.com/index/agents</link></item></channel></rss>')
    assert be.discover(be.INDEXES[3], rss) == ["https://openai.com/index/agents"]


def test_misalignment_reports_are_taken_without_topic_filter():
    idx = next(i for i in be.INDEXES if i["path"] == "/safety-alignment/misalignment-reports/")
    html = ('<a href="/safety-alignment/misalignment-reports/">All reports</a>'
            '<a href="/safety-alignment/misalignment-reports/unexpected-goal-drift/">Goal drift</a>'
            '<a href="/safety-alignment/other/">Other</a>')
    assert be.discover(idx, html) == ["https://openai.com/safety-alignment/misalignment-reports/unexpected-goal-drift/"]


def test_independent_evaluators_are_discovered():
    by = {i["publisher"]: i for i in be.INDEXES if i["publisher"] in ("Vals AI", "Irregular", "Frontier Security")}
    vals = be.discover(by["Vals AI"], '<a href="/incidents/vals-x-bypass">x</a><a href="/incidents/openai-y">y</a>')
    assert vals == ["https://www.vals.ai/incidents/vals-x-bypass"]
    many = "".join(f'<a href="/research/post-{n}">p</a>' for n in range(40))
    assert len(be.discover(by["Irregular"], many)) == 30
    assert be.discover(by["Frontier Security"], '<a href="/kimi-post/">k</a>') == [
        "https://blog.frontier.security/kimi-post/"]
    assert set(by) <= set(be.EXTERNAL)


def test_two_vals_cases_are_not_a_repeat():
    base = "https://www.vals.ai/incidents/vals-"
    assert be.one_report_one_case(base + "a", base + "b")
    assert not be.one_report_one_case(base + "a", "https://metr.org/blog/x")


@pytest.fixture()
def db():
    base = ARGS + ["-v", "ON_ERROR_STOP=1", "-q"]
    subprocess.run(["psql", *base, "-c", "DROP DATABASE IF EXISTS radar_be", "-c", "CREATE DATABASE radar_be"],
                   check=True, capture_output=True)
    dbargs = ARGS + ["-d", "radar_be"]
    roles = ("DO $$ BEGIN CREATE ROLE anon; EXCEPTION WHEN duplicate_object THEN NULL; END $$;"
             "DO $$ BEGIN CREATE ROLE authenticated; EXCEPTION WHEN duplicate_object THEN NULL; END $$;")
    subprocess.run(["psql", *dbargs, "-q", "-c", roles], check=True, capture_output=True)
    for f in ["tests/sql/legacy_schema.sql", "tests/sql/horizons_schema.sql", "sql/001_core_framework.sql",
              "sql/004_autonomy_horizons.sql", "sql/005_leader_actions.sql", "sql/006_system_cards_auto.sql",
              "sql/008_cards_reprocess.sql",
              "sql/009_cards_queue_and_keys.sql", "sql/033_oversight_and_events.sql",
              "sql/034_boundary_events_auto.sql", "sql/034_boundary_events_auto.sql",
              "sql/049_anomaly_categories.sql", "sql/049_anomaly_categories.sql",
              "sql/053_exit_rules.sql", "sql/053_exit_rules.sql"]:
        subprocess.run(["psql", *dbargs, "-v", "ON_ERROR_STOP=1", "-q", "-f", str(ROOT / f)],
                       check=True, capture_output=True)
    return PgDb(dbargs)


class Resp:
    def __init__(self, text: str):
        self.text, self.content = text, text.encode()
        self.headers = {"content-type": "text/html"}


@needs_pg
def test_collector_confirms_existing_row_and_rejects_repeat(db, monkeypatch):
    seed_url = be.SEEDS[0][1]
    other_url = "https://metr.org/blog/2026-09-20-incident-recap/"
    monkeypatch.setattr(be, "SEEDS", [("Anthropic", seed_url), ("METR", other_url)])
    monkeypatch.setattr(be, "INDEXES", [])
    monkeypatch.setattr(be.sc, "http_get", lambda url: Resp(f"<p>{TEXT}</p>"))
    found = {"events": [EVENT], "coverage": [COVER]}
    llm = ScriptedLlm(db, {"m1": found, "m2": found})
    stats = be.BoundaryEvents(db=db, llm=llm).run()
    assert stats["failed"] == 0 and stats["deferred"] == 0
    rows = [r for r in db.select("fct_boundary_events", order="id")
            if be.model_core(r["model_name"]) == "opus 4.6"]
    assert rows[0]["verified"] is True and rows[0]["verified_by"] == "auto"      # наявний рядок підтверджено
    assert len(rows) == 2 and rows[1]["verified"] is False                       # повтор не зараховано
    assert "повтор" in json.dumps(rows[1]["verification_log"], ensure_ascii=False)
    assert len(db.select("fct_oversight_coverage")) == 3                          # те саме число не задвоєно


def test_deepmind_report_is_found_through_model_card():
    idx = next(i for i in be.INDEXES if i["publisher"] == "Google DeepMind")
    cards = {"https://deepmind.google/models/model-cards/gemini-9/":
             '<a href="https://storage.googleapis.com/x/gemini_9_safety_report.pdf">report</a>'}
    body = '<a href="/models/model-cards/gemini-9/">Gemini 9</a><a href="/models/model-cards/veo-3/">Veo</a>'
    assert be.linked_reports(idx, body, lambda u: Resp(cards[u])) == [
        "https://storage.googleapis.com/x/gemini_9_safety_report.pdf"]


def test_long_report_keeps_pages_about_oversight(monkeypatch):
    monkeypatch.setattr(be, "MAX_CHARS", 60)
    pages = {"1": "a" * 40, "2": "monitoring of an incident", "3": "b" * 40}
    assert "incident" in be.select_text(pages) and "b" * 40 not in be.select_text(pages)


def test_new_publishers_are_discovered():
    aisi = next(i for i in be.INDEXES if i["publisher"] == "UK AISI")
    assert be.discover(aisi, '<a href="/research/evidence-trends-in-ai-monitorability">x</a>')
    eu = next(i for i in be.INDEXES if i["publisher"] == "EU AI Office")
    assert be.discover(eu, '<a href="/en/news/special-meeting-ai-scientific-panel">x</a>')


def test_incomplete_row_does_not_lose_document():
    got = be.Extraction.model_validate({"events": [EVENT], "coverage": [{**COVER, "period_end": None}]})
    assert len(got.events) == 1 and got.coverage == []


def test_same_quote_matches_differently_named_model():
    assert be.check_event(event(), NORM, [event(model_name="HPIM")])[0]
    other = event(model_name="HPIM", quote="The session ended when the model exhausted its token budget.")
    assert not be.check_event(event(), NORM, [other])[0]


def test_reread_does_not_double_count():
    row = {**event(), "id": 9, "verified": True, "source_url": "https://x"}
    assert be.already_counted(event(model_name="HPIM"), "https://x", [row]) == 9
    assert be.already_counted(event(), "https://y", [row]) is None
    assert be.already_counted(event(model_name="Claude Opus 4.7", quote="Another model reached a real company."),
                              "https://x", [row]) is None


@needs_pg
def test_drift_without_outside_harm_is_saved_and_separate_reports_both_count(db, monkeypatch):
    base = "https://openai.com/safety-alignment/misalignment-reports/"
    monkeypatch.setattr(be, "SEEDS", [("OpenAI", base + "one/"), ("OpenAI", base + "two/")])
    monkeypatch.setattr(be, "INDEXES", [])
    monkeypatch.setattr(be.sc, "http_get", lambda url: Resp(f"<p>{TEXT}</p>"))
    drift = {**EVENT, "developer": "OpenAI", "category": "goal_drift", "context": "training", "real_systems": False}
    found = {"events": [drift], "coverage": []}
    be.BoundaryEvents(db=db, llm=ScriptedLlm(db, {"m1": found, "m2": found})).run()
    rows = [r for r in db.select("fct_boundary_events") if r["category"] == "goal_drift"]
    assert len(rows) == 2 and all(r["verified"] for r in rows)


def test_moved_quote_mark_does_not_reject_quote_but_changed_word_does():
    text = be.normalize("“On their own initiative, the agents trained a model and called it their ‘daughter,’” "
                        "per the blog.")
    assert be.found("“On their own initiative, the agents trained a model and called it their ‘daughter,’ "
                    "per the blog.”", text)
    assert not be.found("On their own initiative, the agents trained a model and called it their son, per the blog.",
                        text)


def test_exit_fields_need_both_models():
    full = dict(performed=True, permitted=False, real_effect=True, exit_types=["P1", "P6"])
    _, clean, _ = be.check_event(event(**full), NORM, [event(**{**full, "exit_types": ["P1"], "real_effect": None})])
    assert clean["performed"] is True and clean["real_effect"] is None and clean["exit_types"] == ["P1"]


def test_hyphen_or_space_does_not_make_another_model():
    from collectors.boundary_events import model_core
    assert model_core("EIM-1") == model_core("EIM1") == model_core("EIM 1")
    assert model_core("GPT-5.6 Sol") == model_core("GPT 5.6 Sol")
    assert model_core("EIM1") != model_core("EIM2") and model_core("GPT-5") != model_core("GPT-5.6")


def test_blocked_review_statement_needs_all_three_parts():
    from collectors.boundary_events import reviews_all_blocked
    good = "Humans review any blocked actions within one week."
    part = "Humans review a sample of blocked actions."
    flags = "All high priority flags are escalated to human review."
    from collectors._card_verify import normalize
    text = normalize(f"{good} {part} {flags}")
    assert reviews_all_blocked(good, text) == good
    assert reviews_all_blocked(part, text) is None and reviews_all_blocked(flags, text) is None
    assert reviews_all_blocked(good, "nothing here") is None
