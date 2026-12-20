"""«Пастка» (sql/047, supabase/functions/honeytoken, metrics/honeytoken_view): запис, приватність, зведення, сторінка."""

import json
import shutil
import subprocess

import pytest

from metrics import honeytoken_view as v
from tests.pgdb import PgDb
from tests.test_framework import ARGS, ROOT, needs_pg

TOK = "abcDEF123456_-xyzABC"
TOK2 = "second_token_0123456789"


@pytest.fixture()
def pg():
    base = ARGS + ["-v", "ON_ERROR_STOP=1", "-q"]
    subprocess.run(["psql", *base, "-c", "DROP DATABASE IF EXISTS radar_honey", "-c", "CREATE DATABASE radar_honey"],
                   check=True, capture_output=True)
    dbargs = ARGS + ["-d", "radar_honey"]
    prep = ("DO $$ DECLARE r text; BEGIN FOREACH r IN ARRAY ARRAY['anon','authenticated','service_role'] LOOP "
            "IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN EXECUTE format('CREATE ROLE %I', r); END IF; "
            "END LOOP; END $$; CREATE TABLE IF NOT EXISTS ops_schema_migrations (version text PRIMARY KEY);")
    subprocess.run(["psql", *dbargs, "-v", "ON_ERROR_STOP=1", "-q", "-c", prep], check=True, capture_output=True)
    for _ in range(2):                                              # другий раз: ідемпотентність
        subprocess.run(["psql", *dbargs, "-v", "ON_ERROR_STOP=1", "-q", "-f", str(ROOT / "sql/047_honeytokens.sql")],
                       check=True, capture_output=True)
    db = PgDb(dbargs)
    db.sql(f"INSERT INTO dim_honeytokens (token, label, placed_at) VALUES ('{TOK}', 'Фальшивий .env', 'private note'), "
           f"('{TOK2}', 'Старий коміт', NULL)")
    return db


def rec(pg, token=TOK, ip="203.0.113.1", kind="curl", country="nl", ua="curl/8", method="GET", path="/f/x"):
    return pg.sql(f"SELECT to_json(honeytoken_record('{token}', '{method}', '{country}', '{kind}', '{ua}', '{ip}', '{path}'))")


@needs_pg
def test_record_ignores_unknown_and_inactive_tokens_and_repeats(pg):
    assert rec(pg) is True
    assert rec(pg, token="unknown_token_0123456789") is False
    assert rec(pg) is False                                          # той самий хеш за 10 хвилин
    assert rec(pg, ip="203.0.113.2") is True
    pg.sql(f"UPDATE dim_honeytokens SET active = false WHERE token = '{TOK2}'")
    assert rec(pg, token=TOK2, ip="203.0.113.3") is False
    assert pg.sql("SELECT to_json(count(*)) FROM fct_honeytoken_hits") == 2


@needs_pg
def test_record_normalises_country_and_kind_and_never_stores_more_than_asked(pg):
    rec(pg, kind="weird", country="n/a", ua="x" * 500, ip="2001:db8::1")
    row = pg.sql("SELECT to_json(t) FROM (SELECT country, ua_kind, length(ua_raw) AS ua_len FROM fct_honeytoken_hits) t")
    assert row == {"country": None, "ua_kind": "other", "ua_len": 160}
    assert pg.sql("SELECT to_json(ip) FROM fct_honeytoken_hits") == "2001:db8::1"


@needs_pg
def test_garbage_ip_is_not_stored_and_old_rows_are_purged(pg):
    assert rec(pg, ip="not-an-ip; DROP TABLE x") is True
    assert pg.sql("SELECT to_json(ip) FROM fct_honeytoken_hits") is None
    pg.sql(f"INSERT INTO fct_honeytoken_hits (token, ua_kind, hit_at) VALUES ('{TOK}', 'other', now() - interval '91 days')")
    for i in range(400):                                             # purge запускається випадково, ~2% викликів
        rec(pg, ip=f"198.51.100.{i % 250}", path=f"/p{i}")
        if pg.sql("SELECT to_json(count(*)) FROM fct_honeytoken_hits WHERE hit_at < now() - interval '90 days'") == 0:
            break
    assert pg.sql("SELECT to_json(count(*)) FROM fct_honeytoken_hits WHERE hit_at < now() - interval '90 days'") == 0


@needs_pg
def test_daily_cap_protects_the_table(pg):
    pg.sql(f"INSERT INTO fct_honeytoken_hits (token, ua_kind, ip) SELECT '{TOK}', 'other', '10.0.' || (g / 250) || '.' || (g % 250) FROM generate_series(1, 5000) g")
    assert rec(pg, ip="192.0.2.77") is False


@needs_pg
def test_summary_has_counters_only_and_closed_tables_stay_closed(pg):
    rec(pg, ip="203.0.113.1", kind="curl", country="nl")
    rec(pg, ip="203.0.113.2", kind="scanner", country="us", ua="zgrab")
    rec(pg, token=TOK2, ip="203.0.113.3", kind="curl", country="nl")
    s = pg.sql("SELECT honeytoken_summary()")
    assert {b["label"]: b["hits"] for b in s["baits"]} == {"Фальшивий .env": 2, "Старий коміт": 1}
    assert [b["label"] for b in s["baits"]] == sorted(b["label"] for b in s["baits"])       # однаковий час створення -> за назвою
    assert {k["kind"]: k["n"] for k in s["kinds"]} == {"curl": 2, "scanner": 1}
    assert s["countries"][0] == {"country": "NL", "n": 2}
    text = json.dumps(s)
    for secret in (TOK, TOK2, "203.0.113", "zgrab", "private note"):
        assert secret not in text                                    # ні токенів, ні хешів, ні User-Agent, ні приватних приміток
    for table in ("dim_honeytokens", "fct_honeytoken_hits"):
        assert pg.sql(f"SELECT to_json(has_table_privilege('anon', '{table}', 'SELECT'))") is False
    assert pg.sql("SELECT to_json(has_function_privilege('anon', 'honeytoken_record(text,text,text,text,text,text,text)', 'EXECUTE'))") is False
    assert pg.sql("SELECT to_json(has_function_privilege('service_role', 'honeytoken_record(text,text,text,text,text,text,text)', 'EXECUTE'))") is True
    assert pg.sql("SELECT to_json(has_function_privilege('anon', 'honeytoken_summary()', 'EXECUTE'))") is True


@needs_pg
def test_summary_is_null_without_active_baits(pg):
    pg.sql("UPDATE dim_honeytokens SET active = false")
    assert pg.sql("SELECT to_json(honeytoken_summary() IS NULL)") is True


@pytest.mark.skipif(shutil.which("node") is None, reason="потрібен Node 22+ (--experimental-strip-types)")
def test_edge_function_answers_the_same_takes_trusted_ip_and_survives_failures():
    out = subprocess.run(["node", "--experimental-strip-types", "--no-warnings", str(ROOT / "tests/honeytoken_edge_check.mjs")],
                         capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    lines = [json.loads(x) for x in out.stdout.strip().splitlines()]
    hit, unknown, failed, ips, kinds, tokens = lines
    assert hit["status"] == 404 and hit["body"] == unknown["body"] == failed["body"] == {"error": "not found"}
    assert hit["n"] == 1 and hit["p"]["p_ua_kind"] == "curl" and hit["p"]["p_country"] == "NL" and hit["auth"] == "Bearer K"
    assert hit["p"]["p_ip"] == "203.0.113.9" and hit["p"]["p_path"].endswith(TOK)           # не підроблений X-Forwarded-For
    assert hit["rpc"].endswith("/rest/v1/rpc/honeytoken_record")
    assert unknown["n"] == 0 and failed["status"] == 404                    # короткий токен не пишеться; збій запису непомітний
    assert ips == {"cf": "1.1.1.1", "real": "2.2.2.2", "xff": "3.3.3.3", "none": ""}
    assert kinds == ["none", "curl", "python", "go", "browser", "scanner", "node", "other"]
    assert tokens == [TOK, None, TOK]


SUMMARY = {"since": "2026-12-20", "baits": [{"label": "Фальшивий .env", "hits": 3, "hits_7d": 2, "last_hit": "2026-12-21"},
                                          {"label": "Старий коміт", "hits": 0, "hits_7d": 0, "last_hit": None},
                                          {"label": " ", "hits": 9}],
           "kinds": [{"kind": "curl", "n": 2}, {"kind": "mystery", "n": 1}, {"kind": "scanner", "n": 0}],
           "countries": [{"country": "nl", "n": 2}, {"country": "USA", "n": 5}, {"country": "us", "n": 1}]}


def test_view_parses_defensively_and_shows_only_counters():
    d = v.parse(SUMMARY)
    assert [b["label"] for b in d["baits"]] == ["Фальшивий .env", "Старий коміт"] and d["total"] == 3
    assert d["kinds"] == [("curl", 2), ("other", 1)]                      # невідомий тип -> «інше», нулі відкинуто
    assert d["countries"] == [("NL", 2), ("US", 1)]                        # трилітерний код відкинуто
    assert v.parse(None) is None and v.parse({"baits": []}) is None and v.parse({"baits": [{"label": ""}]}) is None


def test_view_headline_rows_and_lines_in_both_languages():
    d = v.parse(SUMMARY)
    assert "Покладено 2 приманки (з 2026-12-20): усього 3 спрацювань, за останні 7 діб 2." == v.headline(d, False)
    assert "2 baits placed (since 2026-12-20): 3 hits in total, 2 in the last 7 days." == v.headline(d, True)
    assert v.rows(d, False)[1] == {"Приманка": "Старий коміт", "Спрацювань": 0, "За 7 діб": 0, "Останнє": "-"}
    assert "curl / wget: 2" in v.kinds_line(d, False) and "інше: 1" in v.kinds_line(d, False)
    assert "NL 2" in v.countries_line(d, True) and "не за людиною" in v.countries_line(d, False)
    quiet = v.parse({"baits": [{"label": "A", "hits": 0, "hits_7d": 0}], "since": "2026-12-20"})
    assert "поки ніхто не торкався" in v.headline(quiet, False) and "1 bait placed" in v.headline(quiet, True)
    assert v.kinds_line(quiet, False) == "" and v.countries_line(quiet, False) == ""


def test_about_explains_privacy_and_that_decoy_only_signals():
    for is_en in (False, True):
        text = v.about(is_en)
        assert len(text) > 400 and "GDPR" not in text                 # пояснення для людей, без юридичного жаргону
    assert "лише власник" in v.about(False) and "private security log" in v.about(True) and "90" in v.about(False)
    assert "нічого не зупиняє" in v.about(False)
