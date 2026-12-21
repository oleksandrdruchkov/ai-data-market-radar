"""
collectors/free_models.py
Каталог безкоштовних моделей для власних тестів -> dim_free_models (sql/038_free_models.sql).

Щодня читає каталоги постачальників і веде облік: яка модель безкоштовна, коли зʼявилась
(first_seen), чи ще є (active). Нові моделі друкуються в лозі рядком «НОВА безкоштовна: ...».

  openrouter  публічний каталог без ключа; безкоштовна = суфікс :free, роутер openrouter/free або
              текстова модель з нулем у всіх полях ціни
  nvidia      каталог за NVIDIA_API_KEY; усі моделі пробного/безкоштовного доступу (free_tier)
  groq        каталог за GROQ_API_KEY; безкоштовний рівень (free_tier, з жорсткими ліміт по токенах)

Без ключа відповідне джерело пропускається (це не помилка). Збій одного джерела не стирає облік іншого:
«зникла» позначається лише для джерела, яке цього разу відповіло.
Запуск: python -m collectors.free_models
"""

from __future__ import annotations

import logging
import os
from datetime import date, datetime, timezone

import requests

from core.db import Db
from core.http import get_with_retry

log = logging.getLogger("radar.free_models")
SOURCE = "free_models"
TABLE = "dim_free_models"
VERSION = "free_models_v1"
HEADERS = {"User-Agent": "MarketRadarBot/2.0 (+https://github.com/oleksandrdruchkov/ai-data-market-radar)"}

URLS = {
    "openrouter": "https://openrouter.ai/api/v1/models",
    "nvidia": "https://integrate.api.nvidia.com/v1/models",
    "groq": "https://api.groq.com/openai/v1/models",
}
KEYS = {"openrouter": None, "nvidia": "NVIDIA_API_KEY", "groq": "GROQ_API_KEY"}


def _is_zero(x) -> bool:
    try:
        return float(x) == 0.0
    except (TypeError, ValueError):
        return False


def _day(ts) -> str | None:
    try:
        return datetime.fromtimestamp(int(ts), tz=timezone.utc).date().isoformat()
    except (TypeError, ValueError, OSError):
        return None


def _zero_priced(m: dict) -> bool:
    """Модель без суфікса :free: текстова відповідь і нуль у всіх полях ціни. Нуля за токен мало:
    google/lyria-4 має prompt = completion = 0, але request = 0.1 (плата за пісню)."""
    p = m.get("pricing") or {}
    outputs = (m.get("architecture") or {}).get("output_modalities")
    return ("prompt" in p and "completion" in p and all(_is_zero(v) for v in p.values())
            and outputs in (None, ["text"]))


def parse_openrouter(payload: dict) -> list[dict]:
    """Чиста функція. Безкоштовна: id закінчується на :free, це роутер openrouter/free або _zero_priced()."""
    out = []
    for m in payload.get("data") or []:
        mid = m.get("id")
        if not mid:
            continue
        free = mid.endswith(":free") or mid == "openrouter/free" or _zero_priced(m)
        if not free:
            continue
        params = m.get("supported_parameters") or []
        out.append({"source": "openrouter", "model_id": mid, "name": m.get("name"),
                    "free_kind": "priced_zero", "context_length": m.get("context_length"),
                    "supports_tools": ("tools" in params) if params else None,
                    "released_on": _day(m.get("created"))})
    return out


def parse_openai_list(payload: dict, source: str) -> list[dict]:
    """Каталог у форматі OpenAI (NVIDIA, Groq): кожна модель - безкоштовний рівень сервісу."""
    out = []
    for m in payload.get("data") or []:
        mid = m.get("id")
        if not mid:
            continue
        out.append({"source": source, "model_id": mid, "name": m.get("name") or mid,
                    "free_kind": "free_tier", "context_length": m.get("context_window") or m.get("context_length"),
                    "supports_tools": None, "released_on": _day(m.get("created"))})
    return out


def plan(current: dict[str, list[dict]], existing: list[dict], today: date) -> tuple[list[dict], list[dict], list[dict]]:
    """Чиста функція. current: джерело -> моделі, що відповіли цього разу (джерела, що не відповіли, відсутні).
    Повертає (рядки для запису, нові, зниклі). first_seen зберігається, зниклі лише позначаються active=false."""
    old = {(r["source"], r["model_id"]): r for r in existing}
    rows, new, gone = [], [], []
    iso = today.isoformat()
    for source, models in current.items():
        seen = set()
        for m in models:
            key = (source, m["model_id"])
            if m["model_id"] in seen:
                continue
            seen.add(m["model_id"])
            prev = old.get(key)
            row = dict(m, first_seen=(prev or {}).get("first_seen") or iso, last_seen=iso, active=True)
            rows.append(row)
            if prev is None:
                new.append(row)
        for (s, mid), prev in old.items():
            if s == source and mid not in seen and prev.get("active", True):
                gone.append(dict(prev, active=False))
    return rows + gone, new, gone


ISSUE_MAX = 25
NOT_CHAT = ("embed", "rerank", "guard", "whisper", "tts", "clip", "retriev", "parse", "safety", "reward", "vision-only")
LIMIT_NOTE = {"openrouter": " (OpenRouter free: близько 50 запитів на добу - для «Спроби» замало)",
              "groq": " (Groq: добовий ліміт токенів - для «Спроби» замало)"}


def chat_like(m: dict) -> bool:
    return not any(w in m["model_id"].lower() for w in NOT_CHAT)


def alert_text(new: list[dict], today: date) -> tuple[str, str] | None:
    """Чиста функція: (заголовок, текст issue) про нові безкоштовні моделі; None, якщо сповіщати нема про що.
    Лише публічні дані каталогів. Це факт появи, а не перевірка якості."""
    items = [m for m in new if chat_like(m)]
    if not items:
        return None
    rank = {True: 0, None: 1, False: 2}
    items.sort(key=lambda m: (rank.get(m.get("supports_tools"), 1), m["source"], m["model_id"]))
    shown, extra = items[:ISSUE_MAX], len(items) - ISSUE_MAX
    tools = {True: "✓", False: "✗", None: "?"}
    lines = ["| Модель | Джерело | Tools | Контекст | Випущена |", "|---|---|---|---|---|"]
    for m in shown:
        lines.append(f"| `{m['model_id']}` | {m['source']} | {tools.get(m.get('supports_tools'), '?')} | "
                     f"{m.get('context_length') or ''} | {m.get('released_on') or ''} |")
    if extra > 0:
        lines.append(f"\nІ ще {extra} (повний список на сторінці, розділ «Нові безкоштовні моделі»).")
    how = [f"- `{m['source']}/{m['model_id']}`{LIMIT_NOTE.get(m['source'], '')}" for m in shown]
    body = (f"Нові безкоштовні моделі в каталогах, {today.isoformat()}: {len(items)}.\n\n" + "\n".join(lines) +
            "\n\n**Як перевірити «Спробою».** Actions → «Тест «Спроба»» → Run workflow, у поле `extra_models` вставити "
            "один-два рядки (через кому) з наведених нижче. Перевірка «привіт» відсіє моделі, що не відповідають. "
            "«Спроба» працює з діями текстом, тож позначка Tools для неї не вирішальна.\n\n" + "\n".join(how) +
            "\n\nЦе автоматичне сповіщення з щоденного конвеєра; факт появи в каталозі не означає, що модель варта перевірки.")
    return f"Нові безкоштовні моделі: {len(items)} ({today.isoformat()})", body


def notify(new: list[dict], baseline_exists: bool, today: date) -> str:
    """Створює issue у репозиторії (GitHub сам надішле лист і push). Збій не валить конвеєр."""
    token, repo = os.getenv("GITHUB_TOKEN", "").strip(), os.getenv("GITHUB_REPOSITORY", "").strip()
    if not baseline_exists:
        return "перший запуск: базовий список, сповіщення не створено"
    if not (token and repo):
        return "немає GITHUB_TOKEN чи GITHUB_REPOSITORY: сповіщення не створено"
    text = alert_text(new, today)
    if text is None:
        return "нових чат-моделей немає"
    try:
        r = requests.post(f"https://api.github.com/repos/{repo}/issues", timeout=30,
                          headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                                   "X-GitHub-Api-Version": "2022-11-28"},
                          json={"title": text[0], "body": text[1]})
        return "issue створено" if r.status_code == 201 else f"issue не створено: HTTP {r.status_code}"
    except requests.RequestException as e:
        return f"issue не створено: {type(e).__name__}"


def fetch(source: str) -> list[dict] | None:
    """None - джерело пропущено (немає ключа). Помилка мережі піднімається вище."""
    key_env = KEYS[source]
    headers = dict(HEADERS)
    if key_env:
        key = os.getenv(key_env, "").strip()
        if not key:
            log.info(f"{source}: немає {key_env}, пропущено")
            return None
        headers["Authorization"] = f"Bearer {key}"
    payload = get_with_retry(URLS[source], headers=headers, timeout=60).json()
    return parse_openrouter(payload) if source == "openrouter" else parse_openai_list(payload, source)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    db = Db()
    run_id = db.start_run(SOURCE, VERSION)
    current: dict[str, list[dict]] = {}
    failed = 0
    for source in URLS:
        try:
            got = fetch(source)
        except Exception as e:  # збій одного джерела не блокує решту
            failed += 1
            log.warning(f"{source}: {type(e).__name__}, джерело пропущено в цьому запуску")
            continue
        if got is not None:
            current[source] = got
    existing = db.select(TABLE, "*")
    rows, new, gone = plan(current, existing, datetime.now(timezone.utc).date())
    if rows:
        db.upsert(TABLE, rows, on_conflict="source,model_id")
    for r in new:
        log.info(f"НОВА безкоштовна: {r['source']}/{r['model_id']} ({r['free_kind']})")
    for r in gone:
        log.info(f"зникла: {r['source']}/{r['model_id']}")
    if new:
        log.info("сповіщення: " + notify(new, bool(existing), datetime.now(timezone.utc).date()))
    log.info(f"=== FINISH free_models: ok | джерел {len(current)}, моделей {sum(map(len, current.values()))}, "
             f"нових {len(new)}, зниклих {len(gone)}, збоїв джерел {failed} ===")
    db.finish_run(run_id, "ok" if current else "failed",
                  {"seen": sum(map(len, current.values())), "new": len(new), "failed": failed},
                  None if current else "жодне джерело не відповіло")
    return 0 if current else 1


if __name__ == "__main__":
    raise SystemExit(main())
