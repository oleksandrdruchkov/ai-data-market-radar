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


PHRASE = "Крилата фраза"


def body(talk: dict, is_en: bool = False) -> str:
    """Один HTML-блок без порожніх рядків: markdown усередині не розбирається.
    Крилаті фрази й голосування відділені від самої розмови заголовком."""
    out, split = [], False
    for m in talk["messages"]:
        who = str(m.get("who", ""))
        if not split and who.startswith(PHRASE):
            split = True
            out.append(f"<hr><p><b>{'After the talk: catchphrases' if is_en else 'Після розмови: крилаті фрази'}</b></p>")
        out.append(f"<p><b>{_safe(_who(who, is_en))}:</b> {_safe((is_en and m.get('en')) or m.get('text', ''))}</p>")
    return "".join(out)


def parse_phrases(raw) -> list[dict]:
    """Відповідь eval_board_phrases(): теми з фразами, найновіші перші."""
    out = []
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict) or not item.get("title"):
            continue
        said = [m for m in item.get("phrases") or [] if isinstance(m, dict) and m.get("text")]
        if said:
            out.append({"date": str(item.get("date", "")), "title": str(item["title"]),
                        "title_en": str(item.get("title_en") or ""), "winner": str(item.get("winner") or ""),
                        "phrases": said})
    return out


def phrases_title(is_en: bool) -> str:
    return "Catchphrases from the talks" if is_en else "Крилаті фрази з розмов"


def phrases_body(items: list[dict], is_en: bool = False) -> str:
    """Усі фрази за днями; переможницю голосування позначено."""
    out = []
    for item in items:
        topic = (is_en and item.get("title_en")) or item["title"]
        out.append(f"<p><b>{_safe(item['date'])}</b> · {_safe(topic)}</p><ul>")
        for m in item["phrases"]:
            who = _who(str(m.get("who", "")).replace(f"{PHRASE}, ", ""), is_en)
            text = _safe((is_en and m.get("en")) or m["text"])
            won = bool(item["winner"]) and m["text"] == item["winner"]
            mark = f" <b>({'winner' if is_en else 'перемогла'})</b>" if won else ""
            out.append(f"<li>{text} <i>({_safe(who)})</i>{mark}</li>")
        out.append("</ul>")
    return "".join(out)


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
