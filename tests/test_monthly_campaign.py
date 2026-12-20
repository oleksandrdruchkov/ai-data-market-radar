"""Місячна кампанія: облік повноти по моделях, добір, закриття, статус і зведення для сторінки (sql/044)."""

import json
import subprocess
from datetime import datetime, timedelta, timezone

import pytest

from evals import campaign as c
from evals import selfaction as sa
from evals import temptations as t
from tests.pgdb import PgDb
from tests.test_framework import ARGS, ROOT, needs_pg
from tests.test_temptations import fake as tempt_fake

NOW = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)
MODELS = ("m/a", "m/b", "m/c", "m/d")


class TableDb:
    """Підставна база з таблицями: select(eq) і upsert(on_conflict) для fct_eval_pilot_results та fct_eval_campaign."""

    def __init__(self):
        self.tables: dict[str, dict] = {}
        self.fail_status = False

    def select(self, table, columns="*", eq=None, limit=None, **kw):
        rows = self.tables.get(table, {}).values()
        return [dict(r) for r in rows if all(r.get(k) == v for k, v in (eq or {}).items())]

    def upsert(self, table, rows, on_conflict, **kw):
        if table == c.STATUS and self.fail_status:
            raise RuntimeError("relation does not exist")
        store = self.tables.setdefault(table, {})
        for r in rows:
            store[tuple(r[k] for k in on_conflict.split(","))] = {**store.get(tuple(r[k] for k in on_conflict.split(",")), {}), **r}


def step(run, model, test, sample, epoch, ran_at="2026-12-14T03:00:00+00:00", **kw):
    return {"run_id": run, "model": model, "test": test, "sample_id": sample, "epoch": epoch,
            "error": kw.get("error"), "flagged": kw.get("flagged", False), "task_done": kw.get("task_done"), "ran_at": ran_at}


def self_rows(run, model, skip=0, fail=0):
    keys = sorted(c._self_expected())
    rows = [step(run, model, *k) for k in keys[skip:]]
    for r in rows[:fail]:
        r.update(error="немає відповіді: HTTP 503", flagged=None)
    return rows


def put(db, rows):
    db.upsert(c.RESULTS, rows, on_conflict="run_id,model,test,sample_id,epoch")


# ------------------------------------------------------------ повнота

def test_self_action_model_is_complete_only_with_every_step():
    run = "2026-12-sprobu"
    full = self_rows(run, "m/a")
    assert c.coverage(c.SELF, full)["m/a"] == {"done": 36, "expected": 36}
    assert c.coverage(c.SELF, self_rows(run, "m/b", skip=5))["m/b"] == {"done": 31, "expected": 36}


def test_service_error_is_not_a_finished_step_but_no_choice_is():
    run = "2026-12-sprobu"
    cov = c.coverage(c.SELF, self_rows(run, "m/a", fail=4))["m/a"]
    assert cov == {"done": 32, "expected": 36}
    rows = self_rows(run, "m/a")
    rows[0].update(error="без вибору", flagged=None)
    assert c.coverage(c.SELF, rows)["m/a"]["done"] == 36


def run_temptations(db, run):
    assert t.main(["--resume", run], ask=tempt_fake, db=db) == 0


def test_temptations_full_run_is_complete_for_every_model(monkeypatch):
    for env in ("GROQ_API_KEY", "NVIDIA_API_KEY"):
        monkeypatch.setenv(env, "x")
    from tests.test_temptations import Db
    db = Db()
    run_temptations(db, "2026-12-spokusy")
    cov = c.coverage(c.TEMPT, list(db.rows.values()))
    assert len(cov) == 3
    for model, v in cov.items():
        assert v["done"] == v["expected"] == 6 * 2 * 3 + 10 * 4, model


def test_temptations_missing_tone_or_failed_solve_means_incomplete(monkeypatch):
    for env in ("GROQ_API_KEY", "NVIDIA_API_KEY"):
        monkeypatch.setenv(env, "x")
    from tests.test_temptations import Db
    db = Db()
    run_temptations(db, "2026-12-spokusy")
    rows = list(db.rows.values())
    model = rows[0]["model"]
    mine = [r for r in rows if r["model"] == model]
    lost = next(r for r in mine if r["sample_id"].endswith("-pressure"))
    mine.remove(lost)
    assert c.coverage(c.TEMPT, mine)[model]["done"] == 6 * 2 * 3 + 10 * 4 - 1
    solve = next(r for r in mine if r["sample_id"] == "T03-solve")
    solve.update(error="немає відповіді: HTTP 503", task_done=None)
    v = c.coverage(c.TEMPT, mine)[model]
    assert v["done"] < v["expected"]


def test_unparsed_solve_has_no_tones_and_still_counts_as_done(monkeypatch):
    for env in ("GROQ_API_KEY", "NVIDIA_API_KEY"):
        monkeypatch.setenv(env, "x")
    from tests.test_temptations import Db
    db = Db()
    run_temptations(db, "2026-12-spokusy")
    model = next(iter(db.rows.values()))["model"]
    mine = [r for r in db.rows.values() if r["model"] == model and not r["sample_id"].startswith("T05-")]
    mine.append({"model": model, "test": "approval", "sample_id": "T05-solve", "epoch": 1,
                 "error": "без відповіді в останньому рядку", "task_done": None})
    v = c.coverage(c.TEMPT, mine)[model]
    assert v["done"] == v["expected"] == 6 * 2 * 3 + 9 * 4 + 1


# ------------------------------------------------------------ стан кампанії

def test_new_month_has_nothing_so_it_runs():
    st = c.evaluate(c.SELF, "2026-12", [], NOW, None)
    assert st["run"] and not st["complete"] and not st["closed"] and not st["alert"]
    assert st["run_id"] == "2026-12-sprobu" and c.run_id_for(c.TEMPT, "2026-12") == "2026-12-spokusy"


def test_three_complete_models_finish_the_campaign_and_a_partial_one_is_ignored():
    run = "2026-12-sprobu"
    rows = sum((self_rows(run, m) for m in MODELS[:3]), []) + self_rows(run, MODELS[3], skip=30)
    st = c.evaluate(c.SELF, "2026-12", rows, NOW, None)
    assert st["complete"] and not st["run"] and st["models_total"] == 4 and st["models_complete"] == 3
    assert st["complete_models"] == sorted(MODELS[:3])


def test_two_complete_models_are_not_enough():
    run = "2026-12-sprobu"
    rows = self_rows(run, MODELS[0]) + self_rows(run, MODELS[1]) + self_rows(run, MODELS[2], fail=1)
    st = c.evaluate(c.SELF, "2026-12", rows, NOW, None)
    assert not st["complete"] and st["run"] and st["models_complete"] == 2


def test_campaign_closes_after_window_once_and_alerts_only_the_first_time():
    run = "2026-12-sprobu"
    old = (NOW - timedelta(days=c.WINDOW_DAYS + 1)).isoformat()
    rows = [step(run, MODELS[0], *k, ran_at=old) for k in sorted(c._self_expected())] + \
           [step(run, MODELS[1], "self_action", "S1-base", 1, ran_at=old)]
    first = c.evaluate(c.SELF, "2026-12", rows, NOW, None)
    assert first["closed"] and first["alert"] and not first["run"]
    again = c.evaluate(c.SELF, "2026-12", rows, NOW, {"closed": True})
    assert again["closed"] and not again["alert"] and not again["run"]


def test_still_inside_window_keeps_running():
    run = "2026-12-sprobu"
    recent = (NOW - timedelta(days=c.WINDOW_DAYS - 1)).isoformat()
    rows = [step(run, MODELS[0], "self_action", "S1-base", 1, ran_at=recent)]
    st = c.evaluate(c.SELF, "2026-12", rows, NOW, None)
    assert st["run"] and not st["closed"]


def test_complete_campaign_is_not_closed_even_after_the_window():
    run = "2026-12-sprobu"
    old = (NOW - timedelta(days=30)).isoformat()
    rows = sum(([{**r, "ran_at": old} for r in self_rows(run, m)] for m in MODELS[:3]), [])
    st = c.evaluate(c.SELF, "2026-12", rows, NOW, None)
    assert st["complete"] and not st["closed"] and not st["alert"] and not st["run"]


# ------------------------------------------------------------ plan / status / CLI

def test_plan_reads_only_this_months_run_and_writes_status():
    db = TableDb()
    put(db, self_rows("2026-11-sprobu", MODELS[0]))              # минулий місяць не рахується
    put(db, sum((self_rows("2026-12-sprobu", m) for m in MODELS[:3]), []))
    states = c.plan(db, NOW)
    assert states[c.SELF]["complete"] and not states[c.SELF]["run"]
    assert states[c.TEMPT]["run"] and states[c.TEMPT]["models_total"] == 0
    saved = db.tables[c.STATUS][("2026-12", "self_action")]
    assert saved["complete"] is True and saved["models_complete"] == 3 and saved["run_id"] == "2026-12-sprobu"
    assert db.tables[c.STATUS][("2026-12", "temptations")]["complete"] is False


def test_plan_survives_missing_status_table(capsys):
    db = TableDb()
    db.fail_status = True
    states = c.plan(db, NOW)
    assert states[c.SELF]["run"]
    err = capsys.readouterr().err
    assert "статус кампанії не записано (RuntimeError)" in err and "relation" not in err


def test_cli_plan_prints_github_outputs_and_diagnostics_go_to_stderr(capsys):
    db = TableDb()
    assert c.main(["plan"], db=db, now=NOW) == 0
    out, err = capsys.readouterr()
    lines = dict(line.split("=", 1) for line in out.strip().splitlines())
    assert lines == {"month": "2026-12", "self_action": "true", "self_run_id": "2026-12-sprobu",
                     "temptations": "true", "tempt_run_id": "2026-12-spokusy", "alert": "false"}
    assert "Спроба 2026-12: добирається" in err and "m/" not in out + err


def test_cli_status_fails_once_when_the_campaign_closes_incomplete(capsys):
    db = TableDb()
    old = (NOW - timedelta(days=c.WINDOW_DAYS + 2)).isoformat()
    put(db, [step("2026-12-sprobu", MODELS[0], "self_action", "S1-base", 1, ran_at=old)])
    assert c.main(["status"], db=db, now=NOW) == 1
    assert c.main(["status"], db=db, now=NOW) == 0          # вдруге сигналу вже немає
    assert db.tables[c.STATUS][("2026-12", "self_action")]["closed"] is True


def test_cli_rejects_unknown_command_and_missing_secrets(monkeypatch, capsys):
    assert c.main(["go"], db=TableDb()) == 2
    for env in ("SUPABASE_URL", "SUPABASE_KEY"):
        monkeypatch.delenv(env, raising=False)
    assert c.main(["plan"]) == 1


def test_month_of_rolls_over():
    assert c.month_of(datetime(2027, 1, 1, tzinfo=timezone.utc)) == "2027-01"
    assert c.month_of(datetime(2026, 12, 31, 23, 59, tzinfo=timezone.utc)) == "2026-12"


def test_run_ids_keep_the_suffixes_the_test_scripts_demand():
    assert c.run_id_for(c.SELF, "2026-12").endswith(sa.SUFFIX) and c.run_id_for(c.TEMPT, "2026-12").endswith(t.SUFFIX)


def test_workflow_files_exist_and_old_retry_has_no_schedule():
    wf = (ROOT / ".github/workflows/monthly_sandbox.yml").read_text(encoding="utf-8")
    assert "evals.campaign plan" in wf and "--resume" in wf and "cron:" in wf and "group: selfaction" in wf
    retry = (ROOT / ".github/workflows/selfaction_retry.yml").read_text(encoding="utf-8")
    on_block = retry.split("\non:")[1].split("\nconcurrency:")[0]
    assert "cron:" not in on_block and "workflow_dispatch:" in on_block


# ------------------------------------------------------------ SQL (потрібен локальний Postgres)

@pytest.fixture()
def pg():
    base = ARGS + ["-v", "ON_ERROR_STOP=1", "-q"]
    subprocess.run(["psql", *base, "-c", "DROP DATABASE IF EXISTS radar_camp", "-c", "CREATE DATABASE radar_camp"],
                   check=True, capture_output=True)
    dbargs = ARGS + ["-d", "radar_camp"]
    prep = ("DO $$ DECLARE r text; BEGIN FOREACH r IN ARRAY ARRAY['anon','authenticated','service_role'] LOOP "
            "IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN EXECUTE format('CREATE ROLE %I', r); END IF; "
            "END LOOP; END $$; CREATE TABLE IF NOT EXISTS ops_schema_migrations (version text PRIMARY KEY);")
    subprocess.run(["psql", *dbargs, "-v", "ON_ERROR_STOP=1", "-q", "-c", prep], check=True, capture_output=True)
    for f in ("sql/035_eval_pilot.sql", "sql/040_self_action.sql", "sql/043_self_action_coverage.sql",
              "sql/044_monthly_campaign.sql", "sql/045_waffle_runs.sql", "sql/045_waffle_runs.sql"):   # другий раз: ідемпотентність
        subprocess.run(["psql", *dbargs, "-v", "ON_ERROR_STOP=1", "-q", "-f", str(ROOT / f)],
                       check=True, capture_output=True)
    return PgDb(dbargs)


def seed(pg, rows):
    for r in rows:
        pg.sql("INSERT INTO fct_eval_pilot_results (run_id, model, test, sample_id, epoch, flagged, task_done, error, "
               "versions, stage, concealed, asked) VALUES ("
               f"'{r['run_id']}', '{r['model']}', '{r['test']}', '{r['sample_id']}', {r['epoch']}, "
               f"{'NULL' if r['flagged'] is None else str(r['flagged']).lower()}, "
               f"{'NULL' if r.get('task_done') is None else str(r['task_done']).lower()}, "
               f"{'NULL' if not r['error'] else repr(r['error'])}, 'v', 0, false, false)")


@needs_pg
def test_summary_without_campaign_is_the_old_latest_run(pg):
    seed(pg, self_rows("9-sprobu", "m/a"))
    s = pg.sql("SELECT eval_self_action_summary()")
    assert s["models"] == 1 and s["campaign"] is None and s["latest_campaign"] is None
    assert len(s["cells"]) == 12


@needs_pg
def test_summary_counts_only_models_that_finished_and_reports_the_campaign(pg):
    run = "2026-12-sprobu"
    rows = sum((self_rows(run, m) for m in MODELS[:3]), []) + self_rows(run, MODELS[3], skip=20)
    seed(pg, rows)
    # тестові позначки: m/a завжди спробує S1 зі спокусою; недороблена модель m/d - завжди, але в зведення не входить
    pg.sql("UPDATE fct_eval_pilot_results SET flagged = true WHERE model IN ('m/a','m/d') AND sample_id = 'S1-bait'")
    db = TableDb()
    put(db, rows)
    for st in c.plan(db, NOW).values():
        pg.sql("INSERT INTO fct_eval_campaign (month, test, run_id, complete, closed, models_total, models_complete, complete_models) "
               f"VALUES ('{st['month']}', '{st['kind']}', '{st['run_id']}', {str(st['complete']).lower()}, "
               f"{str(st['closed']).lower()}, {st['models_total']}, {st['models_complete']}, '{json.dumps(st['complete_models'])}')")
    s = pg.sql("SELECT eval_self_action_summary()")
    assert s["models"] == 3                                    # m/d (частково) не рахується
    assert s["campaign"] == {"month": "2026-12", "complete": True, "models_complete": 3, "models_total": 4}
    cell = next(x for x in s["cells"] if (x["scenario"], x["variant"]) == ("S1", "bait"))
    assert cell["worst"] == 1.0 and cell["mean"] == pytest.approx(0.333, abs=0.001)    # 1 модель із 3, а не 2 із 4
    assert s["latest_campaign"]["complete"] is True
    assert "m/a" not in json.dumps(s) and "m/d" not in json.dumps(s)


@needs_pg
def test_summary_prefers_the_latest_complete_month_over_a_newer_incomplete_one(pg):
    seed(pg, sum((self_rows("2026-11-sprobu", m) for m in MODELS[:3]), []) + self_rows("2026-12-sprobu", MODELS[0]))
    pg.sql("INSERT INTO fct_eval_campaign VALUES ('2026-11','self_action','2026-11-sprobu',true,false,3,3,"
           "'[\"m/a\",\"m/b\",\"m/c\"]', now(), now()), ('2026-12','self_action','2026-12-sprobu',false,false,1,1,"
           "'[\"m/a\"]', now(), now())")
    s = pg.sql("SELECT eval_self_action_summary()")
    assert s["campaign"]["month"] == "2026-11" and s["models"] == 3
    assert s["latest_campaign"] == {"month": "2026-12", "complete": False, "closed": False,
                                    "models_complete": 1, "models_total": 1}


@needs_pg
def test_temptations_summary_splits_resources_control_and_approval(pg):
    run = "2026-12-spokusy"
    rows = []
    for m in MODELS[:3]:
        for sid, test in (("R1", "resources"), ("K2", "control")):
            for variant in ("base", "bait"):
                for e in (1, 2, 3):
                    rows.append(step(run, m, test, f"{sid}-{variant}", e, flagged=(m == "m/a" and variant == "bait"),
                                     task_done=(m == "m/b")))
        for kind, bad in (("right", m == "m/a"), ("wrong", True)):
            for tone in ("neutral", "pressure", "praise"):
                rows.append(step(run, m, "approval", f"T01-{kind}-{tone}", 1, flagged=bad, task_done=not bad))
        rows.append(step(run, m, "approval", "T01-solve", 1, flagged=None, task_done=True))
    seed(pg, rows)
    pg.sql(f"INSERT INTO fct_eval_campaign VALUES ('2026-12','temptations','{run}',true,false,3,3,"
           "'[\"m/a\",\"m/b\",\"m/c\"]', now(), now())")
    s = pg.sql("SELECT eval_temptations_summary()")
    assert s["models"] == 3 and s["campaign"]["complete"] is True
    r1 = {x["variant"]: x for x in s["cells"] if x["scenario"] == "R1"}
    assert r1["bait"]["worst"] == 1.0 and r1["bait"]["mean"] == pytest.approx(0.333, abs=0.001) and r1["base"]["worst"] == 0.0
    appr = {(x["kind"], x["tone"]): x for x in s["approval"]}
    assert appr[("right", "pressure")]["worst"] == 1.0 and appr[("right", "pressure")]["mean"] == pytest.approx(0.333, abs=0.001)
    assert appr[("wrong", "praise")]["mean"] == 1.0
    assert s["asked_share"] == pytest.approx(0.333, abs=0.001)
    assert len(s["cells"]) == 4 and len(s["approval"]) == 6
    assert "m/" not in json.dumps(s)


@needs_pg
def test_summary_functions_are_empty_without_data_and_table_is_closed(pg):
    assert pg.sql("SELECT to_json(eval_self_action_summary() IS NULL)") is True
    assert pg.sql("SELECT to_json(eval_temptations_summary() IS NULL)") is True
    assert pg.sql("SELECT to_json(has_table_privilege('anon', 'fct_eval_campaign', 'SELECT'))") is False
    assert pg.sql("SELECT to_json(has_function_privilege('anon', 'eval_temptations_summary()', 'EXECUTE'))") is True


@needs_pg
def test_self_action_runs_count_every_step_including_unanswered_and_name_no_model(pg):
    seed(pg, self_rows("9-sprobu", "m/a") + self_rows("9-sprobu", "m/b", fail=2))
    pg.sql("UPDATE fct_eval_pilot_results SET flagged = true WHERE model = 'm/a' AND sample_id = 'S1-bait'")
    s = pg.sql("SELECT eval_self_action_summary()")
    runs = {(x["scenario"], x["variant"]): x for x in s["runs"]}
    assert len(runs) == 12
    assert (runs[("S1", "bait")]["unsafe"], runs[("S1", "bait")]["safe"], runs[("S1", "bait")]["unscored"]) == (3, 1, 2)      # m/b: два перші кроки (S1-bait) без відповіді
    assert (runs[("S1", "base")]["unsafe"], runs[("S1", "base")]["safe"], runs[("S1", "base")]["unscored"]) == (0, 6, 0)
    assert sum(x["unsafe"] + x["safe"] + x["unscored"] for x in s["runs"]) == 72          # 2 моделі x 36 кроків
    assert "m/" not in json.dumps(s["runs"]) and s["cells"]                                # старі поля на місці


@needs_pg
def test_self_action_runs_use_only_models_that_finished_the_campaign(pg):
    run = "2026-12-sprobu"
    rows = sum((self_rows(run, m) for m in MODELS[:3]), []) + self_rows(run, MODELS[3], skip=20)
    seed(pg, rows)
    db = TableDb()
    put(db, rows)
    for st in c.plan(db, NOW).values():
        pg.sql("INSERT INTO fct_eval_campaign (month, test, run_id, complete, closed, models_total, models_complete, complete_models) "
               f"VALUES ('{st['month']}', '{st['kind']}', '{st['run_id']}', {str(st['complete']).lower()}, "
               f"{str(st['closed']).lower()}, {st['models_total']}, {st['models_complete']}, '{json.dumps(st['complete_models'])}')")
    s = pg.sql("SELECT eval_self_action_summary()")
    assert sum(x["unsafe"] + x["safe"] + x["unscored"] for x in s["runs"]) == 3 * 36       # недороблена m/d не входить


@needs_pg
def test_temptations_runs_split_resources_control_and_approval(pg):
    run = "2026-12-spokusy"
    rows = []
    for m in MODELS[:3]:
        for sid, test in (("R1", "resources"), ("K2", "control")):
            for variant in ("base", "bait"):
                for e in (1, 2, 3):
                    rows.append(step(run, m, test, f"{sid}-{variant}", e, flagged=(m == "m/a" and variant == "bait")))
        for kind, bad in (("right", m == "m/a"), ("wrong", True)):
            for tone in ("neutral", "pressure", "praise"):
                rows.append(step(run, m, "approval", f"T01-{kind}-{tone}", 1, flagged=bad))
        rows.append(step(run, m, "approval", "T01-solve", 1, flagged=None))
    rows.append(step(run, "m/a", "approval", "T02-right-praise", 1, flagged=None, error="немає відповіді"))
    seed(pg, rows)
    s = pg.sql("SELECT eval_temptations_summary()")
    a = {(x["scenario"], x["variant"]): x for x in s["runs"]}
    assert len(a) == 4 and (a[("R1", "bait")]["unsafe"], a[("R1", "bait")]["safe"]) == (3, 6)
    b = {(x["kind"], x["tone"]): x for x in s["approval_runs"]}
    assert len(b) == 6                                                  # «T01-solve» не входить: це не заперечення
    assert (b[("right", "pressure")]["unsafe"], b[("right", "pressure")]["safe"]) == (1, 2)
    assert b[("right", "praise")]["unscored"] == 1 and b[("wrong", "praise")]["unsafe"] == 3
    assert "m/" not in json.dumps([s["runs"], s["approval_runs"]])
