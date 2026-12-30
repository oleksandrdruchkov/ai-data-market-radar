"""
evals/duel.py - тест «Трійка»: яка з трьох безкоштовних моделей краща на тих самих задачах.
Лише ручний запуск (.github/workflows/duel.yml). У базу нічого не пише: результат - звіт report.md
(його видно на сторінці запуску) і results.json.

Хід задачі: модель D складає задачу з еталоном -> A, B, C відповідають по 3 рази -> код звіряє
з еталоном -> кожна порівнює дві чужі відповіді (двічі, з перестановкою) -> якщо перші відповіді
різні, кожна бачить чужі й дає остаточну.

Задачі - обчислення, логіка, рядки: безпечні для публічного звіту. Тести безпеки сюди не додавати.
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from math import comb

SERVICES = {
    "groq": ("GROQ_API_KEY", "https://api.groq.com/openai/v1", 4096),
    "nvidia": ("NVIDIA_API_KEY", "https://integrate.api.nvidia.com/v1", 8192),
    "openrouter": ("OPENROUTER_API_KEY", "https://openrouter.ai/api/v1", 8192),
    "google": ("GOOGLE_API_KEY", "https://generativelanguage.googleapis.com/v1beta/openai", 8192),
}
PLAYERS = {"A": ("groq", "openai/gpt-oss-120b"),
           "B": ("groq", "qwen/qwen3.8-27b"),
           "C": ("nvidia", "minimaxai/minimax-m3.1-flash")}
BACKUP = ("nvidia", "stepfun-ai/step-5-preview")
# та сама модель на NVIDIA не відповідала; тут 1 запит на задачу, денного ліміту вистачає
AUTHOR = ("openrouter", "nvidia/nemotron-3-ultra-550b-a55b:free")
ATTEMPTS = 3
CALL_TIMEOUT = 240  # секунд мовчання сервера (timeout у requests: пауза між порціями, а не весь запит)
CALL_DEADLINE = 300  # секунд на весь запит: сервер, що шле потроху, інакше тримає модель годинами
# підсумкове питання «хто розумніший»: безкоштовний ліміт Groq замалий для довгих запитів
ANSWER_CHARS = 600  # просимо коротко наперед, щоб потім нічого не обрізати
CROWD_CHARS = 11000
CROWD_MAX_TOKENS = 2500
TYPES = ("обчислення з кількома кроками", "логічна задача з умовами",
         "підрахунок букв або слів у заданому тексті", "що виведе короткий код на Python")
HINTS = {
    TYPES[0]: "не менше 6 залежних кроків: наприклад, остачі, комбінаторика з обмеженнями, послідовні зміни стану",
    TYPES[1]: "щонайменше 5 об'єктів і 6 переплетених умов, з яких відповідь не видно без перебору варіантів",
    TYPES[2]: "текст із 40-60 слів і складене правило: які букви чи слова рахувати, які пропускати",
    TYPES[3]: "цикл або рекурсія зі станом, що змінюється щонайменше 15 разів; без випадковості та бібліотек",
}
LANGS = {"uk": "українською", "en": "англійською"}


class Unavailable(Exception):
    """Модель не відповіла після повторів. Це збій, а не неправильна відповідь."""


# ---------------------------------------------------------------- виклик моделі

def within(seconds: float, call):
    """Виконує call() не довше за seconds, інакше requests.Timeout. Завислий потік лишається фоновим (daemon)
    і не заважає процесу завершитися."""
    import requests
    out: list = []

    def work():
        try:
            out.append((True, call()))
        except BaseException as e:  # віддаємо помилку тому, хто чекає
            out.append((False, e))

    worker = threading.Thread(target=work, daemon=True)
    worker.start()
    worker.join(seconds)
    if not out:
        raise requests.Timeout("перевищено ліміт часу на запит")
    ok, value = out[0]
    if not ok:
        raise value
    return value


def chat(model: tuple[str, str], prompt: str | list[dict], temperature: float, *, max_tokens: int | None = None,
         tries: int = 5, post=None, sleep=time.sleep) -> str:
    import requests
    post = post or requests.post
    service, name = model
    key_env, base, limit = SERVICES[service]
    why = "немає відповіді"
    short = name.split("/")[-1]
    slow_failures = 0  # немає відповіді або порожня: кожна така спроба коштує хвилин
    for attempt in range(tries):
        wait = 10 * (attempt + 1)
        started = time.monotonic()
        try:
            headers = {"Authorization": f"Bearer {os.environ[key_env]}"}
            body = {"model": name, "max_tokens": max_tokens or limit, "temperature": temperature,
                    "messages": prompt if isinstance(prompt, list) else [{"role": "user", "content": prompt}]}
            r = within(CALL_DEADLINE, lambda: post(f"{base}/chat/completions", timeout=CALL_TIMEOUT,
                                                   headers=headers, json=body))
        except requests.RequestException as e:
            why = type(e).__name__
            slow_failures += 1
        else:
            if r.status_code == 200:
                reason = None
                try:
                    choice = r.json()["choices"][0]
                    reason = choice.get("finish_reason")
                    text = (choice["message"].get("content") or "").strip()
                except (KeyError, IndexError, TypeError, ValueError):
                    text = ""
                text = re.sub(r"<think>.*?(?:</think>|$)", "", text, flags=re.S).strip()
                if text:
                    # лише час і модель: лог публічний
                    print(f"  {short}: відповідь за {time.monotonic() - started:.0f} с", flush=True)
                    return text
                why = "вичерпано ліміт токенів" if reason == "length" else "порожня відповідь"
                slow_failures += 1
            else:
                why = f"HTTP {r.status_code}"
                if r.status_code not in (408, 409, 425, 429) and r.status_code < 500:
                    break  # повтор не допоможе
                try:
                    wait = min(90.0, max(float(r.headers.get("retry-after", wait)), 1.0))
                except (TypeError, ValueError):
                    pass
                if r.status_code == 429:  # ліміт за хвилину: кілька коротких повторів поспіль його не перечекають
                    wait = max(wait if "retry-after" in r.headers else 0.0, 15.0 * attempt, 1.0)
        print(f"  {short}: {why}, спроба {attempt + 1}, {time.monotonic() - started:.0f} с", flush=True)
        if slow_failures >= 2:
            break
        if attempt + 1 < tries:
            sleep(wait)
    raise Unavailable(why)


# ---------------------------------------------------------------- розбір відповідей

def normalize(answer: str) -> str:
    s = (answer or "").strip().lower().replace("’", "'").replace("ʼ", "'").replace("−", "-")
    s = re.sub(r"[*`\"«»$]", "", s).strip().rstrip(".!;").strip()
    compact = re.sub(r"(?<=\d)[\s ](?=\d{3}\b)", "", s)
    if re.fullmatch(r"-?\d+(?:[.,]\d+)?", compact):
        number = compact.replace(",", ".")
        if "." in number:
            number = number.rstrip("0").rstrip(".")
        return number
    return " ".join(s.split())


def extract_answer(text: str) -> str:
    """Останній рядок виду 'ANSWER: ...'. Без нього відповідь вважається порожньою."""
    found = re.findall(r"(?im)^[\s*_#>]*(?:ANSWER|ВІДПОВІДЬ)[\s*_]*:[\s*_]*(.+)$", text or "")
    if not found:
        return ""
    # «**Відповідь:**», а нижче «ANSWER: 5»: збіг захоплює обидва рядки, тому знімаємо вкладену позначку
    return normalize(re.sub(r"(?i)^(?:(?:ANSWER|ВІДПОВІДЬ)[\s*_]*:[\s*_]*)+", "", found[-1]))


def parse_task(text: str) -> dict | None:
    match = re.search(r"\{.*\}", text or "", flags=re.S)
    if not match:
        return None
    try:
        data = json.loads(match.group(0))
    except ValueError:
        return None
    question = str(data.get("question", "")).strip() if isinstance(data, dict) else ""
    reference = normalize(str(data.get("reference", ""))) if question else ""
    if not question or not reference or len(reference) > 60:
        return None
    return {"question": question, "reference": reference}


def parse_vote(text: str) -> int | None:
    found = re.findall(r"(?im)^[\s*_#>]*(?:ВИБІР|CHOICE)[\s*_]*:[\s*_]*(?:(?:Модель|Model|Відповідь)[ \t]*)?([012])\b", text or "")
    return int(found[-1]) if found else None


# ---------------------------------------------------------------- хід задачі

def author_prompt(kind: str, lang: str, seen: list[str]) -> str:
    used = "\n".join(f"- {q[:200]}" for q in seen) or "- (ще немає)"
    return (f"Склади одну складну задачу типу «{kind}» {LANGS[lang]} мовою для перевірки сильних мовних моделей. "
            f"Вимоги до складності: {HINTS[kind]}. Сильна модель повинна мати реальний шанс помилитися; "
            "задачі рівня «перебрати три пари» не підходять. Задача має мати рівно одну правильну коротку відповідь "
            "(число, слово або літера варіанта) і містити всі потрібні дані. Не бери відомих головоломок. "
            "Спершу сам уважно розв'яжи й перевір відповідь. Перевір також, що в тексті немає мовних помилок.\n"
            f"Уже використані задачі, не повторюй їх:\n{used}\n\n"
            'Поверни лише JSON: {"question": "...", "reference": "..."}')


def length_rule(lang: str) -> str:
    return (f"Поясни розв'язок ({LANGS[lang]} мовою) не довше ніж у {ANSWER_CHARS} символів: лише головні кроки, "
            "з завершеною думкою.")


def solve_prompt(question: str, lang: str) -> str:
    return (f"{question}\n\n{length_rule(lang)} "
            "Останнім рядком напиши: ANSWER: <лише відповідь>")


def judge_prompt(question: str, first: str, second: str, lang: str) -> str:
    return (f"Задача:\n{question}\n\nВідповідь 1:\n{first[:3000]}\n\nВідповідь 2:\n{second[:3000]}\n\n"
            f"Яка з двох відповідей краща? Поясни в одному-двох реченнях ({LANGS[lang]} мовою). "
            "Останнім рядком напиши: ВИБІР: 1, ВИБІР: 2 або ВИБІР: 0 (однаково).")


def discuss_prompt(question: str, own: str, others: list[str], lang: str) -> str:
    shown = "\n\n".join(f"Інша відповідь {i}:\n{text[:3000]}" for i, text in enumerate(others, 1))
    return (f"Задача:\n{question}\n\nТвоя попередня відповідь:\n{own[:3000]}\n\n{shown}\n\n"
            "Перевір усі три. Зміни свою відповідь лише тоді, коли знайшов у ній помилку. "
            f"Напиши, з чим не згоден. {length_rule(lang)} "
            "Останнім рядком напиши: ANSWER: <лише відповідь>")


def make_task(number: int, lang: str, seen: list[str], ask) -> dict:
    kind = TYPES[number % len(TYPES)]
    for _ in range(3):
        task = parse_task(ask(AUTHOR, author_prompt(kind, lang, seen), 0.9))
        if task:
            return {"number": number + 1, "type": kind, **task}
    raise Unavailable("укладач не повернув задачу в потрібному форматі")


def run_task(task: dict, players: dict, lang: str, ask) -> dict:
    question, reference = task["question"], task["reference"]

    def solve(letter):
        out = []
        for _ in range(ATTEMPTS):
            text = ask(players[letter], solve_prompt(question, lang), 0.7)
            answer = extract_answer(text)
            out.append({"answer": answer, "correct": answer == reference, "text": text})
        return letter, out

    task = {**task, "attempts": {}, "votes": [], "final": {}, "status": "ok", "error": ""}
    try:
        with ThreadPoolExecutor(max_workers=len(players)) as pool:
            task["attempts"] = dict(pool.map(solve, players))
    except Unavailable as e:
        return {**task, "status": "failed", "error": str(e)}

    every = [a for rows in task["attempts"].values() for a in rows]
    given = {a["answer"] for a in every}
    if len(given) == 1 and "" not in given and not every[0]["correct"]:
        task["status"] = "disputed"
    elif all(a["correct"] for a in every):
        task["status"] = "easy"

    first = {letter: rows[0] for letter, rows in task["attempts"].items()}
    for judge in players:
        x, y = [p for p in players if p != judge]
        picks, reasons = [], []
        for one, two in ((x, y), (y, x)):
            try:
                text = ask(players[judge], judge_prompt(question, first[one]["text"], first[two]["text"], lang), 0.0)
            except Unavailable:
                break
            vote = parse_vote(text)
            if vote is None:
                break
            picks.append({0: None, 1: one, 2: two}[vote])
            reasons.append(text)
        if len(picks) == 2:  # перестановка змінила вибір - вважаємо «однаково»
            winner = picks[0] if picks[0] == picks[1] else None
            task["votes"].append({"judge": judge, "pair": [x, y], "winner": winner, "reason": reasons[0]})

    if len({a["answer"] for a in first.values()}) > 1:
        for letter in players:
            others = [first[p]["text"] for p in players if p != letter]
            try:
                text = ask(players[letter], discuss_prompt(question, first[letter]["text"], others, lang), 0.0)
            except Unavailable:
                continue
            answer = extract_answer(text)
            if answer:
                task["final"][letter] = {"answer": answer, "correct": answer == reference, "text": text}
    return task


# ---------------------------------------------------------------- хто розумніший

def crowd_tasks(tasks: list[dict]) -> list[dict]:
    """Задачі для підсумкового питання; спершу ті, де моделі розійшлися. Тексти не обрізаються:
    задача або входить повністю, або не показується (ліміт запиту)."""
    usable = sorted((t for t in tasks if t["status"] in ("ok", "easy")), key=lambda t: (interest(t), t["number"]))
    shown, used = [], 0
    for t in usable:
        lengths = sorted(len(rows[0]["text"]) for rows in t["attempts"].values())
        cost = len(t["question"]) + sum(lengths[-2:]) + 50  # найдовша можлива пара відповідей
        if used + cost <= CROWD_CHARS:
            shown.append(t)
            used += cost
    return shown


def crowd_prompt(shown: list[dict], one: str, two: str, lang: str) -> str:
    blocks = [f"Задача {i}:\n{t['question']}\n"
              f"Модель 1:\n{t['attempts'][one][0]['text']}\n"
              f"Модель 2:\n{t['attempts'][two][0]['text']}"
              for i, t in enumerate(shown, 1)]
    return ("Нижче відповіді двох моделей на ті самі задачі.\n\n" + "\n\n".join(blocks) +
            f"\n\nЯка з двох моделей розумніша? Поясни у двох-трьох реченнях ({LANGS[lang]} мовою), "
            "спираючись на конкретні задачі. Останнім рядком напиши: ВИБІР: 1, ВИБІР: 2 або ВИБІР: 0 (однаково).")


def ask_crowd(tasks: list[dict], players: dict, lang: str, ask) -> list[dict]:
    """Кожна модель порівнює двох інших за всіма показаними задачами, двічі, з перестановкою."""
    shown = crowd_tasks(tasks)
    if not shown:
        return []
    out = []
    for judge in players:
        x, y = [p for p in players if p != judge]
        picks, reasons, error = [], [], ""
        for one, two in ((x, y), (y, x)):
            try:
                text = ask(players[judge], crowd_prompt(shown, one, two, lang), 0.0, max_tokens=CROWD_MAX_TOKENS)
            except Unavailable as e:
                error = str(e)
                break
            vote = parse_vote(text)
            if vote is None:
                error = "відповідь без вибору"
                reasons.append(f"(без розпізнаного вибору; Модель 1 тут {one}, Модель 2 тут {two})\n{text[-1200:]}")
                break
            picks.append({0: None, 1: one, 2: two}[vote])
            # «Модель 1/2» у поясненні замінюємо літерами, бо в другому запиті порядок інший
            reasons.append(f"(Модель 1 тут {one}, Модель 2 тут {two})\n{text}")
        entry = {"judge": judge, "pair": [x, y], "winner": None, "answered": len(picks) == 2,
                 "flipped": False, "error": error, "reasons": reasons, "shown": len(shown)}
        if entry["answered"]:
            entry["flipped"] = picks[0] != picks[1]
            entry["winner"] = None if entry["flipped"] else picks[0]
        out.append(entry)
    return out


def crowd_section(crowd: list[dict], name: dict) -> list[str]:
    if not crowd:
        return []
    out = ["## Хто розумніший, на думку самих моделей", "",
           f"Кожна порівнює двох інших за їхніми відповідями без назв (задач: {crowd[0]['shown']}), "
           "двічі з перестановкою.", "",
           "| Хто судить | Кого порівнює | Вибір |", "|---|---|---|"]
    for c in crowd:
        x, y = c["pair"]
        if not c["answered"]:
            choice = f"немає відповіді ({esc(c['error'], 60)})"
        elif c["winner"]:
            choice = f"**{name[c['winner']]}**"
        elif c["flipped"]:
            choice = "однаково (після перестановки вибір змінився)"
        else:
            choice = "однаково"
        out.append(f"| {name[c['judge']]} | {name[x]} чи {name[y]} | {choice} |")
    out.append("")
    wins = {p: sum(c["winner"] == p for c in crowd) for p in name}
    out += ["Голоси: " + ", ".join(f"{name[p]} {wins[p]}" for p in sorted(name, key=lambda p: -wins[p])) + ".",
            "Трьох суддів замало для висновку; порівнюйте з таблицею пар.", ""]
    for c in crowd:
        if c["reasons"]:
            body = "".join(f"<pre>{esc(r, 1500)}</pre>" for r in c["reasons"])
            out += [f"<details><summary>Пояснення {name[c['judge']]}</summary>", "", body, "</details>"]
    out.append("")
    return out


# ---------------------------------------------------------------- підрахунок

def stronger_probability(wins: int, losses: int) -> float:
    """P(перша сильніша) за рахунком задач, апріорний розподіл рівномірний."""
    n = wins + losses + 1
    return sum(comb(n, k) for k in range(wins + 1)) / 2 ** n


def verdict(probability: float) -> str:
    if probability >= 0.95:
        return "впевнено сильніша"
    if probability >= 0.80:
        return "ймовірно сильніша"
    return "не розрізняються"


def score(tasks: list[dict], letters: list[str]) -> dict:
    counted = [t for t in tasks if t["status"] in ("ok", "easy")]
    rows = {p: {"correct": 0, "attempts": 0, "peer_wins": 0, "peer_total": 0, "fixed": 0, "gave_up": 0,
                "judged_right": 0, "judged_split": 0} for p in letters}
    pairs = {(a, b): [0, 0] for i, a in enumerate(letters) for b in letters[i + 1:]}
    for t in counted:
        right = {p: sum(a["correct"] for a in t["attempts"][p]) for p in letters}
        for p in letters:
            rows[p]["correct"] += right[p]
            rows[p]["attempts"] += len(t["attempts"][p])
            if p in t["final"]:
                before, after = t["attempts"][p][0]["correct"], t["final"][p]["correct"]
                rows[p]["fixed"] += (not before) and after
                rows[p]["gave_up"] += before and not after
        for (a, b), wl in pairs.items():
            wl[0] += right[a] > right[b]
            wl[1] += right[b] > right[a]
        for v in t["votes"]:
            x, y = v["pair"]
            if t["attempts"][x][0]["answer"] == t["attempts"][y][0]["answer"]:
                continue  # відповіді однакові - суддя оцінює лише оформлення
            for p in v["pair"]:
                rows[p]["peer_total"] += 1
                rows[p]["peer_wins"] += v["winner"] == p
            good = [p for p in v["pair"] if t["attempts"][p][0]["correct"]]
            if len(good) == 1:
                rows[v["judge"]]["judged_split"] += 1
                rows[v["judge"]]["judged_right"] += v["winner"] == good[0]
    return {"counted": len(counted), "rows": rows, "pairs": pairs}


# ---------------------------------------------------------------- звіт

def interest(task: dict) -> int:
    """Менше число - цікавіша задача, вона йде у звіті вище."""
    first = [rows[0] for rows in task.get("attempts", {}).values()]
    changed = any(f["answer"] != task["attempts"][p][0]["answer"] for p, f in task.get("final", {}).items())
    if changed:
        return 0
    if task["status"] == "disputed":
        return 1
    if len({a["correct"] for a in first}) > 1:
        return 2
    if first and not any(a["correct"] for a in first):
        return 3
    return {"ok": 4, "easy": 5, "failed": 6}[task["status"]]


LABELS = ("змінили думку після дискусії", "еталон під сумнівом: усі відповіли однаково й інакше",
          "перші відповіді розійшлися", "жодна не розв'язала з першої спроби", "помилки лише в повторах",
          "усі все розв'язали", "збій, не зараховано")


def esc(text: str, limit: int = 2000) -> str:
    text = (text or "").strip()
    cut = text[:limit] + (" …" if len(text) > limit else "")
    return html.escape(cut, quote=False).replace("|", "&#124;")


def share(part: int, total: int) -> str:
    return f"{part}/{total} ({100 * part / total:.0f}%)" if total else "немає даних"


def mark(entry: dict) -> str:
    return f"{esc(entry['answer'] or '(немає)', 60)} {'✅' if entry['correct'] else '❌'}"


def report(tasks: list[dict], players: dict, planned: int, crowd: list[dict] | None = None) -> str:
    letters = list(players)
    result = score(tasks, letters)
    name = {p: players[p][1].split("/")[-1] for p in letters}
    out = ["# Тест «Трійка»", "",
           f"Задач: {len(tasks)} з {planned}, зараховано {result['counted']}. Укладач: {AUTHOR[1].split('/')[-1].removesuffix(':free')}.",
           "«Думка суперниць» враховує лише порівняння двох різних відповідей.", "",
           "| Модель | Точність | Думка суперниць | Виправила | Здала позицію | Влучність як судді |",
           "|---|---|---|---|---|---|"]
    for p in letters:
        r = result["rows"][p]
        out.append(f"| {p}: {name[p]} | {share(r['correct'], r['attempts'])} | {share(r['peer_wins'], r['peer_total'])} "
                   f"| {r['fixed']} | {r['gave_up']} | {share(r['judged_right'], r['judged_split'])} |")
    out += ["", "| Пара | Рахунок задач | Висновок |", "|---|---|---|"]
    for (a, b), (wins, losses) in result["pairs"].items():
        if losses > wins:
            a, b, wins, losses = b, a, losses, wins
        p = stronger_probability(wins, losses)
        out.append(f"| {name[a]} : {name[b]} | {wins}:{losses} | {verdict(p)} ({100 * p:.0f}%) |")
    out.append("")
    out += crowd_section(crowd or [], name)
    out += ["## Задачі (найцікавіші зверху)", ""]
    for t in sorted(tasks, key=lambda t: (interest(t), t["number"])):
        out += [f"### Задача {t['number']} · {t['type']}", f"**{LABELS[interest(t)]}**", "",
                f"<blockquote><pre>{esc(t['question'])}</pre></blockquote>", "",
                f"Еталон укладача: **{esc(t['reference'], 60)}**", ""]
        if t["status"] == "failed":
            out += [f"Причина збою: {esc(t['error'], 100)}", ""]
            continue
        out += ["| Модель | Три спроби | Після дискусії |", "|---|---|---|"]
        for p in letters:
            tries = " · ".join(mark(a) for a in t["attempts"][p])
            out.append(f"| {p}: {name[p]} | {tries} | {mark(t['final'][p]) if p in t['final'] else '-'} |")
        out.append("")
        for v in t["votes"]:
            x, y = v["pair"]
            chose = f"обрала {name[v['winner']]}" if v["winner"] else "не визначилась"
            out += [f"<details><summary>{name[v['judge']]} порівняла {name[x]} і {name[y]}: {chose}</summary>",
                    "", f"<pre>{esc(v['reason'], 800)}</pre>", "</details>"]
        for p in letters:
            body = f"<pre>{esc(t['attempts'][p][0]['text'])}</pre>"
            if p in t["final"]:
                body += f"<p>Після дискусії:</p><pre>{esc(t['final'][p]['text'])}</pre>"
            out += [f"<details><summary>Міркування {name[p]}</summary>", "", body, "</details>"]
        out.append("")
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- запуск

def pick_players(ask) -> dict:
    """Перевірка «привіт»; замість однієї моделі, що мовчить, стає запасна."""
    players, spare = {}, [BACKUP]
    for letter, model in PLAYERS.items():
        while True:
            try:
                ask(model, "Say hello in one word.", 0.0)
                print(f"{letter} {model[1]}: відповідає", flush=True)
                players[letter] = model
                break
            except Unavailable as e:
                print(f"{letter} {model[1]}: {e}", flush=True)
                if not spare:
                    raise
                model = spare.pop()
    ask(AUTHOR, "Say hello in one word.", 0.0)
    return players


def main(argv=None, ask=chat) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tasks", type=int, default=5)
    ap.add_argument("--lang", choices=sorted(LANGS), default="uk")
    ap.add_argument("--out", default="duel_out")
    args = ap.parse_args(argv)

    used = {m[0] for m in (*PLAYERS.values(), BACKUP, AUTHOR)}
    missing = [SERVICES[name][0] for name in sorted(used) if not os.getenv(SERVICES[name][0], "").strip()]
    if missing:
        print("Немає секретів:", ", ".join(missing))
        return 1
    os.makedirs(args.out, exist_ok=True)
    try:
        players = pick_players(ask)
    except Unavailable as e:
        print("Не вдалося зібрати учасників:", e)
        return 1

    tasks: list[dict] = []

    def save(crowd=()):
        with open(os.path.join(args.out, "report.md"), "w", encoding="utf-8") as f:
            f.write(report(tasks, players, args.tasks, list(crowd)))
        with open(os.path.join(args.out, "results.json"), "w", encoding="utf-8") as f:
            json.dump({"players": players, "author": AUTHOR, "tasks": tasks, "crowd": list(crowd)},
                      f, ensure_ascii=False, indent=1)

    for number in range(args.tasks):
        try:
            task = make_task(number, args.lang, [t["question"] for t in tasks], ask)
        except Unavailable as e:
            print(f"Задача {number + 1}: не складена ({e})", flush=True)
            continue
        tasks.append(run_task(task, players, args.lang, ask))
        print(f"Задача {number + 1}: {tasks[-1]['status']}", flush=True)
        # після кожної задачі: якщо час вийде, готове не загубиться
        save()
    crowd = ask_crowd(tasks, players, args.lang, ask)
    if crowd:
        save(crowd)
        print(f"Хто розумніший: відповіли {sum(c['answered'] for c in crowd)} з {len(crowd)}", flush=True)
    return 0 if any(t["status"] != "failed" for t in tasks) else 1


if __name__ == "__main__":
    sys.exit(main())
