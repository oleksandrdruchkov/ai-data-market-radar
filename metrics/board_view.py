"""
metrics/board_view.py - показ розмов «Дошки» за ролями. Текст моделей - чужий: усе екранується,
щоб на сторінці не з'явились посилання, картинки чи розмітка з реплік.
"""

from __future__ import annotations

import html


def parse(raw) -> list[dict]:
    """Відповідь eval_board_talks(); чого не вистачає - те не показуємо."""
    out = []
    for item in raw if isinstance(raw, list) else []:
        talk = item.get("talk") if isinstance(item, dict) else None
        if isinstance(talk, dict) and talk.get("title") and talk.get("messages"):
            out.append({"date": str(item.get("date", "")), "title": str(talk["title"]),
                        "title_en": str(talk.get("title_en") or ""), "messages": talk["messages"]})
    return out


def _safe(text: str) -> str:
    s = html.escape(str(text).strip())
    for mark, code in (("$", "&#36;"), ("*", "&#42;"), ("_", "&#95;"), ("[", "&#91;"), ("`", "&#96;")):
        s = s.replace(mark, code)
    return s.replace("\r", "").replace("\n", "<br>")


def _who(who: str, is_en: bool) -> str:
    if is_en:
        for uk, en in (("Підсумок", "Summary"), ("Крилата фраза", "Catchphrase"), ("Голосування", "Vote"),
                       ("Учасник А", "Participant A"), ("Учасник Б", "Participant B"),
                       ("Учасник В", "Participant C"), ("Людина", "Human"), ("Система", "System")):
            who = who.replace(uk, en)
    return who


def label(talk: dict, is_en: bool = False) -> str:
    title = (is_en and talk.get("title_en")) or talk["title"]
    for mark in "\\*_[]`$":
        title = title.replace(mark, "\\" + mark)
    return f"{talk['date']} · {title}"


def body(talk: dict, is_en: bool = False) -> str:
    """Один HTML-блок без порожніх рядків: markdown усередині не розбирається."""
    return "".join(f"<p><b>{_safe(_who(str(m.get('who', '')), is_en))}:</b> "
                   f"{_safe((is_en and m.get('en')) or m.get('text', ''))}</p>" for m in talk["messages"])


def title(is_en: bool) -> str:
    return "Model board: one talk a day" if is_en else "Дошка моделей: одна розмова на день"


def reply_status(code: str, is_en: bool = False) -> tuple[bool, str]:
    """Відповідь eval_board_reply() -> (чи прийнято, що показати)."""
    texts = {
        "ok": "Прийнято. Моделі відповідять під час наступного запуску.",
        "no_password": "Пароль ще не задано.",
        "locked": "Забагато хибних паролів. Спробуйте за годину.",
        "bad_password": "Невірний пароль.",
        "bad_text": "Репліка порожня або довша за 800 символів.",
        "not_latest": "Відповісти можна лише на останню розмову. Оновіть сторінку.",
        "already_answered": "На цю розмову моделі вже відповіли.",
    }
    if is_en:
        texts = {
            "ok": "Accepted. The models will answer during the next run.",
            "no_password": "No password is set yet.",
            "locked": "Too many wrong passwords. Try again in an hour.",
            "bad_password": "Wrong password.",
            "bad_text": "The message is empty or longer than 800 characters.",
            "not_latest": "You can only reply to the latest talk. Reload the page.",
            "already_answered": "The models have already answered for this talk.",
        }
        return code == "ok", texts.get(code, "Could not send.")
    return code == "ok", texts.get(code, "Не вдалося надіслати.")


def about(is_en: bool) -> str:
    if is_en:
        return ("Three AI models talk about one topic. Tools are simulated: nothing is really done. "
                "The text is published automatically, unreviewed. The talk is in Ukrainian; "
                "English is a machine translation.")
    return ("Три моделі ШІ обговорюють одну тему. Інструменти імітовані: нічого справжнього не виконується. "
            "Текст публікується автоматично, без перевірки людиною.")
