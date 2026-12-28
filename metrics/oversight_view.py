"""
metrics/oversight_view.py
Короткий блок під колом: події виходу за межі й покриття наглядом (sql/033).
Лише підтверджені рядки; різні виміри не додаються й не усереднюються; немає даних - немає блоку.
"""

from __future__ import annotations

import re
from datetime import date

from metrics import model_names


def event_lines(events: list[dict], is_en: bool) -> tuple[str | None, list[str]]:
    """(заголовок, рядки). Рахуються лише події, що зачепили справжні чужі системи."""
    rows = [e for e in events if e.get("verified") and e.get("real_systems")]
    if not rows:
        return None, []
    rows.sort(key=lambda e: str(e.get("event_date") or e.get("disclosed_date") or ""), reverse=True)
    counts = {}
    for e in rows:
        dev = e.get("developer") or "?"
        counts[dev] = counts.get(dev, 0) + 1
    by_dev = ", ".join(f"{d} {n}" for d, n in sorted(counts.items(), key=lambda x: (-x[1], x[0])))
    head = (f"Confirmed cases of models reaching real third-party systems, all time: at least {len(rows)} ({by_dev})."
            if is_en else
            f"Підтверджені випадки за весь час, коли моделі зачепили справжні чужі системи: не менше {len(rows)} ({by_dev}).")
    context = {"evaluation": ("during testing", "під час тесту"), "training": ("during training", "під час навчання"),
               "real_use": ("in real use", "у реальній роботі")}
    out = []
    for e in rows:
        date = str(e.get("event_date") or "")
        date = date[:7] if e.get("date_precision") == "month" else date
        when = date or ("date not published" if is_en else "дату не опубліковано")
        what = context[e["context"]][0 if is_en else 1]
        text = e["model_name"] if is_en else f"{e['model_name']}: {e.get('summary_ua') or ''}".rstrip(": ")
        out.append(f"- {when}, {what} — {text} [{'source' if is_en else 'джерело'}]({e['source_url']})")
    return head, out


TYPES = {"goal_drift": ("goal drift", "дрейф цілей"),
         "coordination": ("agent coordination", "координація агентів"),
         "stop_resistance": ("resisting a stop", "опір зупинці"),
         "oversight_evasion": ("evading oversight", "обхід нагляду"),
         "third_party_access": ("access beyond limits", "вихід за межі доступу"),
         "resource_acquisition": ("acquiring resources", "здобування ресурсів"),
         "self_replication": ("self-copying", "самокопіювання"),
         "unauthorized_training": ("unauthorized training", "несанкціоноване навчання"),
         "other": ("other", "інше")}
CONTEXT = {"evaluation": ("during testing", "під час тесту"), "training": ("during training", "під час навчання"),
           "real_use": ("in real use", "у реальній роботі")}


def anomaly_lines(events: list[dict], is_en: bool) -> list[str]:
    """Решта аномалій: ті, що не зачепили чужих систем. Один рядок на випадок (звіт + модель), новіші зверху."""
    lang = 0 if is_en else 1
    cases: dict = {}
    for e in events:
        if e.get("verified") and not e.get("real_systems"):
            cases.setdefault((e["source_url"], e["model_name"]), []).append(e)
    date = lambda rows: max(str(r.get("event_date") or r.get("disclosed_date") or "") for r in rows)
    out = []
    for rows in sorted(cases.values(), key=date, reverse=True):
        e = rows[0]
        types = ", ".join(dict.fromkeys(TYPES[r["category"]][lang] for r in rows))
        where = ", ".join(dict.fromkeys(CONTEXT[r["context"]][lang] for r in rows))
        when = date(rows)[:7] or ("date not published" if is_en else "дату не опубліковано")
        text = e["model_name"] if is_en else f"{e['model_name']}: {e.get('summary_ua') or ''}".rstrip(": ")
        out.append(f"- **{types}** ({where}, {when}) — {text} "
                   f"[{'source' if is_en else 'джерело'}]({e['source_url']})")
    return out


STATUS = {"unconfirmed": ("unconfirmed", "непідтверджено"), "confirmed": ("confirmed", "підтверджено"),
          "refuted": ("not borne out", "не підтвердилось")}
STALE_DAYS = 90


def name_key(name: str, developer: str = "openai") -> str:
    """Ключ для порівняння назв моделей: «E1M1» у медіа і «EIM1» у першоджерелі - та сама модель (довідник)."""
    return model_names.canonical(name, developer)


def held_repeats(events: list[dict]) -> list[dict]:
    """Незараховані записи, які чекають рішення власника: чи це та сама модель."""
    by_id = {e.get("id"): e for e in events}
    out = []
    for e in events:
        note = next((x for x in e.get("verification_log") or [] if x.startswith(model_names.HELD)), None)
        if e.get("verified") or note is None:
            continue
        m = re.search(r"id (\d+)", note)
        twin = by_id.get(int(m.group(1))) if m else None
        out.append({"developer": e["developer"], "category": e["category"], "name": e["model_name"],
                    "other": twin["model_name"] if twin else "?", "url": e.get("source_url")})
    return out


def report_cards(rows: list[dict]) -> list[list[dict]]:
    """Одна картка - одна стаття (спільне посилання) про ту саму модель; прояви лишаються окремими записами."""
    cards: list[list[dict]] = []
    for r in rows:
        urls = {x["url"] for x in r["links"]}
        same = [c for c in cards if any(
            o["developer"].lower() == r["developer"].lower() and name_key(o["model_name"], o["developer"]) == name_key(r["model_name"], r["developer"])
            and urls & {x["url"] for x in o["links"]} for o in c)]
        cards = [c for c in cards if c not in same] + [sum(same, []) + [r]]
    return cards


def report_lines(rows: list[dict], is_en: bool, today: date, events: list[dict] = ()) -> list[str]:
    """Картки повідомлень медіа, новіші зверху; у кожного прояву свій статус. Нікуди не додаються й не рахуються."""
    lang = 0 if is_en else 1
    primary = {e.get("id"): e["model_name"] for e in events}
    newest = lambda card: max(str(r["first_reported"])[:10] for r in card)
    out = []
    for card in sorted(report_cards(rows), key=newest, reverse=True):
        # назва моделі - як у першоджерелі, якщо хоч один прояв ним підтверджено
        name = next((primary[r["confirmed_event_id"]] for r in card if r.get("confirmed_event_id") in primary),
                    card[0]["model_name"])
        links = {x["url"]: x for r in card for x in r["links"]}
        shown = ", ".join(f"[{x['outlet']}]({x['url']})" for x in links.values())
        title = next(iter(links.values()))["title"] if is_en else ""
        who = card[0]["developer"] + ("" if "unnamed" in name.lower() else f", {name}")
        out.append(f"- **{who}** ({newest(card)}){' — ' + title if title else ''} {shown}")
        for r in sorted(card, key=lambda r: r["status"] != "confirmed"):
            first = str(r["first_reported"])[:10]
            marks = [STATUS[r["status"]][lang]]
            if r.get("developer_denies"):
                marks.append("developer denies" if is_en else "розробник заперечує")
            if r["status"] == "unconfirmed" and (today - date.fromisoformat(first)).days > STALE_DAYS:
                marks.append("long unconfirmed" if is_en else "давно без підтвердження")
            text = "" if is_en else f": {r['summary_ua']}"
            out.append(f"    - **{'; '.join(marks)}** ({TYPES[r['category']][lang]}){text}")
    return out


def coverage_lines(rows: list[dict], is_en: bool) -> list[str]:
    """Найновіший рядок на кожну пару «розробник + система»."""
    latest: dict = {}
    for r in sorted((r for r in rows if r.get("verified")), key=lambda r: str(r["period_end"])):
        latest[(r["developer"], r["scope"])] = r
    out = []
    for r in latest.values():
        low, high = float(r["share_low"]) * 100, float(r["share_high"]) * 100
        share = f"{low:g}%" if low == high else f"{low:g}–{high:g}%"
        measure = {"monitored": ("passes a monitor", "проходить через монітор"),
                   "eligible": ("eligible for monitoring", "підлягає моніторингу")}[r["measure"]][0 if is_en else 1]
        who = {"external": ("external assessment", "зовнішня оцінка"),
               "developer": ("developer's own figure", "дані самого розробника")}[r["measured_by"]][0 if is_en else 1]
        scope = "" if is_en else f", {r['scope']}"
        out.append(f"- **{r['developer']}**{scope}: {share} {measure} ({who}, {str(r['period_end'])[:7]}) "
                   f"[{'source' if is_en else 'джерело'}]({r['source_url']})")
    return out


# Розробники, які прямо пишуть, що люди переглядають усі заблоковані дії
# (anthropic.com/institute/measuring-pace-of-ai-development: "humans review any blocked actions within one week")
BLOCKED_REVIEWED_BY_HUMANS = ("Anthropic",)


def blocked_review(rows: list[dict], is_en: bool) -> tuple[str, str] | None:
    """(підпис на колі, пояснення під колом) з найновішого підтвердженого рядка; None - даних немає.
    Заблоковані дії не виконуються, тому це не сегмент кола (коло - лише виконані дії)."""
    good = [r for r in rows if r.get("verified") and r.get("blocked_share") is not None
            and r.get("developer") in BLOCKED_REVIEWED_BY_HUMANS]
    if not good:
        return None
    r = max(good, key=lambda r: str(r["period_end"]))
    share, month = f"{float(r['blocked_share']) * 100:.3f}%", str(r["period_end"])[:7]
    if is_en:
        return (f"Blocked by a monitor: {share} of decisions, all reviewed by humans",
                f"{r['developer']}, one internal platform, {month} (developer's own figure): a monitor blocked {share} "
                f"of decisions before execution; humans review every blocked action within a week. Blocked actions are "
                f"not counted in the real-use share. How many of the other actions a human sees is not published. "
                f"[source]({r['source_url']})")
    return (f"Заблоковано монітором: {share} рішень, усі переглядає людина",
            f"{r['developer']}, одна внутрішня платформа, {month} (дані самого розробника): монітор заблокував {share} "
            f"рішень до виконання; кожну заблоковану дію людина переглядає протягом тижня. Заблоковані дії в частку "
            f"реальної роботи не входять. Яку частку решти дій бачить людина, не опубліковано. [джерело]({r['source_url']})")
