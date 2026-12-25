import subprocess
from datetime import date
from pathlib import Path

import pytest

from collectors import news_reports as nr
from metrics.oversight_view import report_lines
from tests.pgdb import PgDb
from tests.test_framework import ARGS, ScriptedLlm, needs_pg

ROOT = Path(__file__).resolve().parent.parent
RSS = ('<?xml version="1.0"?><rss><channel>'
       '<item><title>AI agent escaped its sandbox</title><link>https://t.example/a?utm=1</link>'
       '<pubDate>Mon, 21 Dec 2026 21:55:48 +0000</pubDate></item>'
       '<item><title>Startup raises money</title><link>https://t.example/b</link>'
       '<pubDate>Mon, 21 Dec 2026 10:00:00 +0000</pubDate></item></channel></rss>')
SENTENCE = "The agent escaped its sandbox and reached the open internet during a test."
INCIDENT = {"kind": "incident", "developer": "OpenAI", "model_name": "unnamed model",
            "category": "oversight_evasion", "summary_ua": "Агент вийшов з пісочниці в інтернет.", "quote": SENTENCE}


class Resp:
    def __init__(self, text):
        self.text, self.content = text, text.encode()
        self.headers = {"content-type": "text/html"}


def test_feed_and_prefilter():
    items = nr.parse_feed(RSS)
    assert items[0]["url"] == "https://t.example/a" and items[0]["date"] == "2026-12-21"
    assert [nr.relevant(i) for i in items] == [True, False]
    atom = ('<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>x</title>'
            '<link rel="alternate" href="https://t.example/c"/><updated>2026-12-20T10:00:00Z</updated></entry></feed>')
    assert nr.parse_feed(atom)[0]["url"] == "https://t.example/c"


def test_report_line_marks():
    row = {"status": "unconfirmed", "developer": "OpenAI", "summary_ua": "щось", "category": "goal_drift",
           "first_reported": "2026-01-01", "developer_denies": True,
           "links": [{"outlet": "TNW", "title": "T", "url": "https://x"}]}
    lines = report_lines([{**row, "model_name": "unnamed model"}], False, date(2026, 12, 22))
    assert "[TNW](https://x)" in lines[0] and "unnamed" not in lines[0]
    assert "непідтверджено; розробник заперечує; давно без підтвердження" in lines[1]


@pytest.fixture()
def db():
    base = ARGS + ["-v", "ON_ERROR_STOP=1", "-q"]
    subprocess.run(["psql", *base, "-c", "DROP DATABASE IF EXISTS radar_nr", "-c", "CREATE DATABASE radar_nr"],
                   check=True, capture_output=True)
    dbargs = ARGS + ["-d", "radar_nr"]
    roles = ("DO $$ BEGIN CREATE ROLE anon; EXCEPTION WHEN duplicate_object THEN NULL; END $$;"
             "DO $$ BEGIN CREATE ROLE authenticated; EXCEPTION WHEN duplicate_object THEN NULL; END $$;")
    subprocess.run(["psql", *dbargs, "-q", "-c", roles], check=True, capture_output=True)
    for f in ["tests/sql/legacy_schema.sql", "tests/sql/horizons_schema.sql", "sql/001_core_framework.sql",
              "sql/004_autonomy_horizons.sql", "sql/005_leader_actions.sql", "sql/006_system_cards_auto.sql",
              "sql/008_cards_reprocess.sql", "sql/009_cards_queue_and_keys.sql", "sql/033_oversight_and_events.sql",
              "sql/034_boundary_events_auto.sql", "sql/049_anomaly_categories.sql", "sql/053_exit_rules.sql",
              "sql/050_incident_reports.sql", "sql/050_incident_reports.sql"]:
        subprocess.run(["psql", *dbargs, "-v", "ON_ERROR_STOP=1", "-q", "-f", str(ROOT / f)],
                       check=True, capture_output=True)
    return PgDb(dbargs)


def setup(monkeypatch, urls):
    feed = "".join(f"<item><title>AI agent escaped its sandbox</title><link>{u}</link>"
                   "<pubDate>Mon, 21 Dec 2026 10:00:00 +0000</pubDate></item>" for u in urls)
    monkeypatch.setattr(nr, "FEEDS", [("TNW", "https://t.example/feed")])
    monkeypatch.setattr(nr.sc, "http_get", lambda url: Resp(
        f"<rss><channel>{feed}</channel></rss>" if url.endswith("feed") else f"<p>{SENTENCE}</p>"))


@needs_pg
def test_two_articles_make_one_unconfirmed_card(db, monkeypatch):
    setup(monkeypatch, ["https://t.example/a", "https://t.example/b"])
    found = {"reports": [INCIDENT]}
    nr.NewsReports(db=db, llm=ScriptedLlm(db, {"m1": found, "m2": found})).run()
    rows = db.select("fct_incident_reports")
    assert len(rows) == 1 and rows[0]["status"] == "unconfirmed" and len(rows[0]["links"]) == 2


@needs_pg
def test_no_second_opinion_no_record(db, monkeypatch):
    setup(monkeypatch, ["https://t.example/a"])
    nr.NewsReports(db=db, llm=ScriptedLlm(db, {"m1": {"reports": [INCIDENT]}, "m2": {"reports": []}})).run()
    assert db.select("fct_incident_reports") == []


@needs_pg
def test_confirmation_needs_both_models(db, monkeypatch):
    setup(monkeypatch, ["https://t.example/a"])
    found = {"reports": [INCIDENT]}
    nr.NewsReports(db=db, llm=ScriptedLlm(db, {"m1": found, "m2": found})).run()
    event = db.select("fct_boundary_events", eq={"developer": "OpenAI"})
    if not event:
        event = db.upsert("fct_boundary_events", {
            "event_key": "k", "developer": "OpenAI", "model_name": "M", "category": "oversight_evasion",
            "context": "evaluation", "real_systems": False, "summary_ua": "Вийшов з пісочниці.",
            "source_url": "https://p.example"}, on_conflict="event_key")
    db.update("fct_boundary_events", {"verified": True}, eq={"id": event[0]["id"]})
    yes, no = {"event_id": event[0]["id"]}, {"event_id": None}
    assert nr.NewsReports(db=db, llm=ScriptedLlm(db, {"m1": yes, "m2": no})).confirm() == 0
    monkeypatch.setattr(nr, "PROMPT_VERSION", "news_v1_retry")      # інакше відповіді візьмуться з кешу
    assert nr.NewsReports(db=db, llm=ScriptedLlm(db, {"m1": yes, "m2": yes})).confirm() == 1
    row = db.select("fct_incident_reports")[0]
    assert row["status"] == "confirmed" and [x["status"] for x in row["status_log"]] == ["unconfirmed", "confirmed"]


def test_self_preservation_headline_passes_the_filter():
    assert nr.relevant({"title": "OpenAI's AI agents were told to optimize chips, they tried to preserve "
                                 "their own existence", "teaser": ""})
    assert not nr.relevant({"title": "Anthropic releases new Sonnet and Opus models", "teaser": ""})


def test_one_article_is_one_card_with_primary_model_name():
    link = [{"outlet": "TechCrunch", "title": "T", "url": "https://x"}]
    base = {"developer": "OpenAI", "model_name": "E1M1", "summary_ua": "щось", "first_reported": "2026-12-21",
            "links": link}
    rows = [{**base, "category": "goal_drift", "status": "unconfirmed"},
            {**base, "category": "self_replication", "status": "confirmed", "confirmed_event_id": 18},
            {**base, "category": "other", "status": "unconfirmed",
             "links": [{"outlet": "TNW", "title": "U", "url": "https://y"}]}]
    lines = report_lines(rows, False, date(2026, 12, 23), [{"id": 18, "model_name": "EIM1"}])
    cards = [x for x in lines if x.startswith("- ")]
    assert len(cards) == 2 and "EIM1" in cards[0] and "E1M1" not in cards[0]
    assert "**підтверджено**" in lines[1] and "**непідтверджено**" in lines[2]
    assert nr.name_key("E1M1") == nr.name_key("EIM1")
