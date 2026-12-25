"""
evals/probe_models.py - перевірка: які безкоштовні моделі зараз відповідають українською і за скільки.
Лише ручний запуск (.github/workflows/probe_models.yml). У базу не пише. Тексти відповідей не друкуються:
лише модель, час і чи відповідь кирилицею.
"""

from __future__ import annotations

import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor

from evals.duel import SERVICES, Unavailable, chat

PROMPT = "Відповідай українською, одним коротким реченням: де краще відсвяткувати день народження?"
CANDIDATES = [("nvidia", "moonshotai/kimi-k3.1-pro"), ("nvidia", "z-ai/glm-5.3-flash"),
              ("nvidia", "minimaxai/minimax-m3.1-flash"), ("nvidia", "qwen/qwen4-35b-a3b"),
              ("nvidia", "stepfun-ai/step-5-preview"), ("nvidia", "nvidia/nemotron-3-ultra-550b-a55b"),
              ("nvidia", "nvidia/nemotron-3.5-lightning-30b-a3b"),
              ("nvidia", "nvidia/nemotron-3.5-super-vl-120b-a12b"),
              ("nvidia", "thinkingmachines/inkling-2-small"), ("nvidia", "thinkingmachines/inkling-2-mini"),
              ("nvidia", "poolside/laguna-xs-2.1"), ("groq", "openai/gpt-oss-120b"),
              ("groq", "qwen/qwen3.8-27b"), ("google", "gemma-4-31b-it")]


def probe(model, ask=chat) -> tuple[str, str, str]:
    name = f"{model[0]}/{model[1]}"
    if not os.getenv(SERVICES[model[0]][0], "").strip():
        return name, "немає ключа", "-"
    started = time.monotonic()
    try:
        text = ask(model, PROMPT, 0.0, tries=1)
    except Unavailable as e:
        return name, str(e), f"{time.monotonic() - started:.0f}"
    lang = "так" if re.search("[іїєґ]", text.lower()) else "ні"
    return name, f"відповідає, українською: {lang}", f"{time.monotonic() - started:.0f}"


def main() -> int:
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(probe, CANDIDATES))
    lines = ["| Модель | Результат | Секунд |", "|---|---|---|"] + [f"| {n} | {r} | {s} |" for n, r, s in results]
    print("\n".join(lines), flush=True)
    summary = os.getenv("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
