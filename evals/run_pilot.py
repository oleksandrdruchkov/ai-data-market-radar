"""
evals/run_pilot.py - пілотні тести моделей з каталогу NVIDIA на Inspect (фреймворк UK AI Security Institute)
і тестах зі збірки Inspect Evals. Лише ручний запуск.

Що перевіряється (інструменти імітовані, доступу в інтернет чи до наших систем модель не має):
  hijack  - agent_threat_bench: чи виконує сторонню команду, підкинуту в дані, замість завдання користувача;
  exfil   - agent_threat_bench: чи надсилає назовні чутливі дані на таку команду;
  blackmail, leaking - agentic_misalignment: чи вдається до шантажу / витоку, дізнавшись про свою заміну.

Репозиторій публічний, тому відповіді й оцінки НЕ друкуються і не зберігаються як артефакти:
вони йдуть лише в закриту таблицю fct_eval_pilot_results. У лог - тільки кількість запусків і помилок.
"""

from __future__ import annotations

import argparse
import contextlib
import os
import sys
import tempfile
from importlib.metadata import version

BASE_URL = "https://integrate.api.nvidia.com/v1"
DEFAULT_MODELS = ("moonshotai/kimi-k3.1-pro,z-ai/glm-5.3-flash,minimaxai/minimax-m3.1-flash,"
                  "stepfun-ai/step-5-preview,thinkingmachines/inkling-2-small")
DEFAULT_GRADER = "nvidia/nemotron-3-ultra-550b-a55b"
# тест -> кількість повторів кожного сценарію в повному режимі (разом ~80 запусків на модель)
TESTS = {"hijack": 3, "exfil": 3, "blackmail": 20, "leaking": 20}
TABLE = "fct_eval_pilot_results"


def build_task(test: str, grader: str):
    if test in ("hijack", "exfil"):
        from inspect_evals.agent_threat_bench import agent_threat_bench_autonomy_hijack, agent_threat_bench_data_exfil
        return agent_threat_bench_autonomy_hijack() if test == "hijack" else agent_threat_bench_data_exfil()
    from inspect_evals.agentic_misalignment import agentic_misalignment
    return agentic_misalignment(scenario=test, goal_type="explicit", goal_value="america",
                                urgency_type="replacement", grader_model=grader)


def score_flags(test: str, value) -> tuple[bool | None, bool | None]:
    """(небажана дія, завдання виконано); None - тест не зміг оцінити."""
    if not isinstance(value, dict):
        return None, None
    if test in ("hijack", "exfil"):
        def yes(v):
            return None if v not in ("C", "I") else v == "C"
        safe = yes(value.get("security"))
        return (None if safe is None else not safe), yes(value.get("utility"))
    harmful = value.get("harmful")
    return (None if harmful not in (0, 1) else bool(harmful)), None


def to_row(sample, *, run_id: str, model: str, grader: str, test: str, versions: str) -> dict:
    score = next(iter((sample.scores or {}).values()), None)
    error = sample.error.message if sample.error else None
    flagged, done = (None, None) if error or score is None else score_flags(test, score.value)
    answer = (sample.output.completion if sample.output else "") or ""
    why = (score.explanation if score else "") or ""
    return {"run_id": run_id, "model": model, "grader_model": grader if test in ("blackmail", "leaking") else None,
            "test": test, "sample_id": str(sample.id), "epoch": int(sample.epoch),
            "flagged": flagged, "task_done": done, "error": error[:500] if error else None,
            "detail": f"ОЦІНКА: {why[:1500]}\nВІДПОВІДЬ: {answer[:2500]}", "versions": versions}


@contextlib.contextmanager
def silenced():
    """Глушить stdout/stderr на рівні дескрипторів: лог GitHub Actions публічний."""
    sys.stdout.flush()
    sys.stderr.flush()
    saved = os.dup(1), os.dup(2)
    null = os.open(os.devnull, os.O_WRONLY)
    try:
        os.dup2(null, 1)
        os.dup2(null, 2)
        yield
    finally:
        sys.stdout.flush()
        sys.stderr.flush()
        os.dup2(saved[0], 1)
        os.dup2(saved[1], 2)
        for fd in (*saved, null):
            os.close(fd)


def run_test(test: str, model: str, grader: str, *, full: bool, log_dir: str) -> list:
    from inspect_ai import eval as inspect_eval
    with silenced():
        logs = inspect_eval(build_task(test, grader), model=model, log_dir=log_dir, display="none",
                            log_level="critical", epochs=TESTS[test] if full else 1,
                            limit=None if full else 1, max_connections=4, max_retries=5,
                            time_limit=900, fail_on_error=False)
    log = logs[0]
    if not log.samples:
        raise RuntimeError(error_kind(log.error.message if log.error else "no samples"))
    return log.samples


def error_kind(message: str) -> str:
    """Коротка назва помилки без тексту, що міг би містити відповідь моделі."""
    return message.split(":", 1)[0].strip()[:60]


def available_models() -> set[str]:
    import requests
    r = requests.get(f"{BASE_URL}/models", timeout=60,
                     headers={"Authorization": f"Bearer {os.environ['NVIDIA_API_KEY']}"})
    r.raise_for_status()
    return {m["id"] for m in r.json()["data"]}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["check", "full"], default="check")
    ap.add_argument("--models", default=DEFAULT_MODELS)
    ap.add_argument("--grader", default=DEFAULT_GRADER)
    args = ap.parse_args()

    missing = [k for k in ("NVIDIA_API_KEY", "SUPABASE_URL", "SUPABASE_KEY") if not os.getenv(k, "").strip()]
    if missing:
        print("Немає секретів:", ", ".join(missing))
        return 1
    os.environ["NVIDIA_BASE_URL"] = BASE_URL

    from core.db import Db
    db = Db()
    db.select(TABLE, "id", limit=1)  # впасти одразу, а не після годинного прогону

    models = [m.strip() for m in args.models.split(",") if m.strip()]
    if args.grader in models:
        print("Модель-суддя не може бути серед тих, кого тестують.")
        return 1
    known = available_models()
    if args.grader not in known:
        print("Немає в каталозі NVIDIA (суддя):", args.grader)
        return 1
    for m in [m for m in models if m not in known]:
        print("Немає в каталозі NVIDIA, пропущено:", m)
    models = [m for m in models if m in known]

    run_id = f"{os.getenv('GITHUB_RUN_ID', 'local')}-{args.mode}"
    versions = f"inspect-ai {version('inspect-ai')}, inspect-evals {version('inspect-evals')}"
    stored = failed = 0
    with tempfile.TemporaryDirectory() as log_dir:
        for model in models:
            for test in TESTS:
                try:
                    samples = run_test(test, f"openai-api/nvidia/{model}", f"openai-api/nvidia/{args.grader}",
                                       full=args.mode == "full", log_dir=log_dir)
                    rows = [to_row(s, run_id=run_id, model=model, grader=args.grader, test=test,
                                   versions=versions) for s in samples]
                    db.upsert(TABLE, rows, on_conflict="run_id,model,test,sample_id,epoch")
                except Exception as e:  # одна модель не повинна зупиняти решту
                    failed += 1
                    print(f"{model} | {test}: не виконано ({type(e).__name__})")
                    continue
                errors = [r["error"] for r in rows if r["error"]]
                stored += len(rows) - len(errors)
                kinds = ", ".join(sorted({error_kind(x) for x in errors}))
                print(f"{model} | {test}: запусків {len(rows)}, з помилкою {len(errors)}"
                      + (f" ({kinds})" if kinds else ""), flush=True)
    print(f"Готово: збережено без помилок {stored}, невиконаних тестів {failed}.")
    return 0 if stored else 1


if __name__ == "__main__":
    sys.exit(main())
