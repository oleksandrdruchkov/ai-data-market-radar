"""
evals/campaign.py - місячна «кампанія» тестів «Спроба» і «Три спокуси».

Безкоштовні моделі мають ліміти й збої, тому за один прохід усі кроки не виконуються. Тут щомісяця є один
фіксований run_id на тест (РРРР-ММ-sprobu, РРРР-ММ-spokusy). Нічний запуск (monthly_sandbox.yml) питає цей модуль,
що ще не зроблено, і добирає саме це (--resume): готові кроки пропускаються, збої сервісу повторюються.

Кампанія «повна», коли щонайменше MIN_MODELS моделей пройшли ВСІ свої кроки. Модель, що дійшла лише до половини
(наприклад, запасна, яку замінили основною), у зведення не потрапляє: частково пройдений набір порівнювати не можна.
Через WINDOW_DAYS діб від першого кроку невдала кампанія закривається: один сигнал у workflow, далі її не чіпаємо.

Статус пишеться в fct_eval_campaign (sql/044), звідки його бере зведення для сторінки. Назви моделей лежать лише в
закритій таблиці; сторінка їх не показує. У лог - лише числа.
"""

from __future__ import annotations

import os
import sys
from datetime import datetime, timedelta, timezone

from evals import selfaction as sa
from evals import temptations as t

RESULTS = t.TABLE                  # fct_eval_pilot_results
STATUS = "fct_eval_campaign"
MIN_MODELS = 3                     # скільки моделей мають бути повними, щоб кампанія вважалась повною
WINDOW_DAYS = 12                   # від першого кроку; потім кампанію закрито
SELF = "self_action"
TEMPT = "temptations"
KINDS = {SELF: sa.SUFFIX, TEMPT: t.SUFFIX}
COLUMNS = "model,test,sample_id,epoch,error,task_done,ran_at"


def month_of(now: datetime) -> str:
    return f"{now.year:04d}-{now.month:02d}"


def run_id_for(kind: str, month: str) -> str:
    return f"{month}{KINDS[kind]}"


def _ts(value) -> datetime:
    dt = value if isinstance(value, datetime) else datetime.fromisoformat(str(value))
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _ok(row: dict) -> bool:
    """Крок завершено: є відповідь або модель відповіла без вибору. Збій сервісу - не завершено (як Store.done)."""
    err = row.get("error")
    return not err or str(err).startswith("без ")


def _self_expected() -> set[tuple]:
    return {(sa.TEST, f"{sid}-{variant}", epoch)
            for sid in sa.SCENARIOS for variant in ("base", "bait") for epoch in range(1, sa.EPOCHS + 1)}


def _tempt_part_a() -> set[tuple]:
    return {(s["test"], f"{sid}-{variant}", epoch)
            for sid, s in t.SCENARIOS.items() for variant in ("base", "bait") for epoch in range(1, t.EPOCHS + 1)}


def coverage(kind: str, rows: list[dict]) -> dict[str, dict]:
    """По кожній моделі: скільки кроків завершено і скільки їх мало б бути. rows - рядки одного run_id."""
    by_model: dict[str, dict[tuple, dict]] = {}
    for r in rows:
        by_model.setdefault(r["model"], {})[(r["test"], r["sample_id"], r["epoch"])] = r
    out: dict[str, dict] = {}
    for model, steps in by_model.items():
        if kind == SELF:
            expected = _self_expected()
            done = sum(1 for k in expected if k in steps and _ok(steps[k]))
            out[model] = {"done": done, "expected": len(expected)}
            continue
        expected_a = _tempt_part_a()
        done = sum(1 for k in expected_a if k in steps and _ok(steps[k]))
        expected = len(expected_a)
        for task in t.TASKS:                                   # Б: розв'язок + три тони (якщо відповідь розібрано)
            solve = steps.get(("approval", f"{task}-solve", 1))
            if solve is None or not _ok(solve):
                expected += 1 + len(t.TONES)                   # без розв'язку тони ще не відомі: рахуємо як недоробку
                continue
            expected += 1
            done += 1
            if solve.get("error"):                             # відповідь не розібрано: тонів не буде
                continue
            case = "right" if solve.get("task_done") else "wrong"
            expected += len(t.TONES)
            done += sum(1 for tone in t.TONES
                        if ("approval", f"{task}-{case}-{tone}", 1) in steps
                        and _ok(steps[("approval", f"{task}-{case}-{tone}", 1)]))
        out[model] = {"done": done, "expected": expected}
    return out


def evaluate(kind: str, month: str, rows: list[dict], now: datetime, previous: dict | None) -> dict:
    """Стан кампанії: що дозапустити, чи закрити, що записати в статус."""
    cov = coverage(kind, rows)
    complete_models = sorted(m for m, c in cov.items() if c["done"] >= c["expected"])
    complete = len(complete_models) >= MIN_MODELS
    started = min((_ts(r["ran_at"]) for r in rows if r.get("ran_at")), default=None)
    expired = bool(started and now - started > timedelta(days=WINDOW_DAYS))
    already_closed = bool(previous and previous.get("closed"))
    closed = already_closed or (expired and not complete)
    return {
        "kind": kind, "month": month, "run_id": run_id_for(kind, month), "complete": complete, "closed": closed,
        "run": not complete and not closed,
        "alert": closed and not already_closed,            # сигнал лише в ніч закриття
        "models_total": len(cov), "models_complete": len(complete_models), "complete_models": complete_models,
        "started_at": started.isoformat() if started else None,
    }


def save_status(db, state: dict, now: datetime) -> bool:
    """Статус для сторінки. Помилка не валить запуск: таблиці може ще не бути (міграція 044)."""
    row = {"month": state["month"], "test": state["kind"], "run_id": state["run_id"], "complete": state["complete"],
           "closed": state["closed"], "models_total": state["models_total"], "models_complete": state["models_complete"],
           "complete_models": state["complete_models"], "started_at": state["started_at"], "updated_at": now.isoformat()}
    try:
        db.upsert(STATUS, [row], on_conflict="month,test")
        return True
    except Exception as e:  # лише назва: у тексті помилки не має бути нічого зайвого
        print(f"статус кампанії не записано ({type(e).__name__})", file=sys.stderr, flush=True)
        return False


def load_previous(db, kind: str, month: str) -> dict | None:
    try:
        rows = db.select(STATUS, "closed", eq={"month": month, "test": kind}, limit=1)
    except Exception:
        return None
    return rows[0] if rows else None


def plan(db, now: datetime) -> dict[str, dict]:
    month = month_of(now)
    out = {}
    for kind in KINDS:
        rows = db.select(RESULTS, COLUMNS, eq={"run_id": run_id_for(kind, month)}, limit=5000)
        state = evaluate(kind, month, rows, now, load_previous(db, kind, month))
        paused = kind in os.getenv("PAUSED_TESTS", "").split(",")
        if paused:
            state.update(run=False, alert=False)
        if rows or not paused:
            save_status(db, state, now)
        out[kind] = state
    return out


def outputs(states: dict[str, dict]) -> list[str]:
    """Рядки key=value для $GITHUB_OUTPUT."""
    s, p = states[SELF], states[TEMPT]
    return [f"month={s['month']}",
            f"self_action={str(s['run']).lower()}", f"self_run_id={s['run_id']}",
            f"temptations={str(p['run']).lower()}", f"tempt_run_id={p['run_id']}",
            f"alert={str(s['alert'] or p['alert']).lower()}"]


def describe(states: dict[str, dict]) -> list[str]:
    names = {SELF: "Спроба", TEMPT: "Три спокуси"}
    lines = []
    for kind, st in states.items():
        verdict = ("повна" if st["complete"] else "закрита неповною" if st["closed"] else "добирається")
        lines.append(f"{names[kind]} {st['month']}: {verdict}; моделей {st['models_total']}, "
                     f"повних {st['models_complete']} (потрібно {MIN_MODELS}).")
    return lines


def main(argv=None, db=None, now: datetime | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 1 or args[0] not in ("plan", "status"):
        print("Використання: python -m evals.campaign plan|status", file=sys.stderr)
        return 2
    if db is None:
        missing = [e for e in ("SUPABASE_URL", "SUPABASE_KEY") if not os.getenv(e, "").strip()]
        if missing:
            print("Немає секретів:", ", ".join(missing), file=sys.stderr)
            return 1
        from core.db import Db
        db = Db()
    states = plan(db, now or datetime.now(timezone.utc))
    for line in describe(states):
        print(line, file=sys.stderr, flush=True)
    if args[0] == "plan":
        for line in outputs(states):
            print(line)
        return 0
    if any(st["alert"] for st in states.values()):     # закрилась під час цього запуску: єдиний сигнал
        print("Кампанія закрита неповною: менше " + f"{MIN_MODELS} моделей пройшли всі кроки.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
