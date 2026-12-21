"""
metrics/honeytoken_view.py
Блок «Пастка» у «Моїй пісочниці»: медові токени (sql/047, Edge Function supabase/functions/honeytoken). Приманка - адреса, яку
кладуть у фальшивий файл; коли хтось її відкриває, спрацювання записується. На сторінку йдуть лише лічильники: по приманках,
типи клієнтів і топ країн. Токенів, User-Agent і IP тут немає: вони лише в закритому журналі власника (персональні дані, GDPR). Приманок немає - немає блоку.
"""

from __future__ import annotations

KINDS = {
    "browser": ("browser", "браузер"),
    "curl": ("curl / wget", "curl / wget"),
    "python": ("Python script", "скрипт на Python"),
    "go": ("Go client", "клієнт на Go"),
    "node": ("Node.js client", "клієнт на Node.js"),
    "scanner": ("scanner / bot", "сканер або бот"),
    "none": ("no User-Agent", "без User-Agent"),
    "other": ("other", "інше"),
}


def _n(x) -> int:
    try:
        return max(0, int(x))
    except (TypeError, ValueError):
        return 0


def parse(summary) -> dict | None:
    """Нормалізує відповідь honeytoken_summary(); None - приманок немає (блок не показується)."""
    if not isinstance(summary, dict) or not summary.get("baits"):
        return None
    baits = [{"label": str(b.get("label") or "").strip(), "hits": _n(b.get("hits")), "hits_7d": _n(b.get("hits_7d")),
              "last_hit": str(b.get("last_hit") or "")}
             for b in summary["baits"] if isinstance(b, dict) and str(b.get("label") or "").strip()]
    if not baits:
        return None
    kinds = [(k["kind"] if k.get("kind") in KINDS else "other", _n(k.get("n")))
             for k in summary.get("kinds") or [] if isinstance(k, dict) and _n(k.get("n"))]
    merged: dict[str, int] = {}
    for k, n in kinds:
        merged[k] = merged.get(k, 0) + n
    countries = [(str(c["country"]).upper(), _n(c.get("n"))) for c in summary.get("countries") or []
                 if isinstance(c, dict) and len(str(c.get("country") or "")) == 2 and _n(c.get("n"))]
    return {"baits": baits, "total": sum(b["hits"] for b in baits), "since": str(summary.get("since") or ""),
            "kinds": sorted(merged.items(), key=lambda kv: (-kv[1], kv[0])), "countries": countries}


def title(is_en: bool) -> str:
    return "Trap: honeytokens" if is_en else "Пастка: медові токени"


def headline(data: dict, is_en: bool) -> str:
    n, total, week = len(data["baits"]), data["total"], sum(b["hits_7d"] for b in data["baits"])
    since = f" (since {data['since']})" if is_en and data["since"] else (f" (з {data['since']})" if data["since"] else "")
    if is_en:
        return (f"{n} bait{'s' if n != 1 else ''} placed{since}: no one has touched {'them' if n != 1 else 'it'} yet." if not total else
                f"{n} bait{'s' if n != 1 else ''} placed{since}: {total} hits in total, {week} in the last 7 days.")
    word = "приманка" if n % 10 == 1 and n % 100 != 11 else "приманки" if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14 else "приманок"
    return (f"Покладено {n} {word}{since}: поки ніхто не торкався." if not total else
            f"Покладено {n} {word}{since}: усього {total} спрацювань, за останні 7 діб {week}.")


def rows(data: dict, is_en: bool) -> list[dict]:
    h = (("Bait", "Hits", "Last 7 days", "Last hit") if is_en else ("Приманка", "Спрацювань", "За 7 діб", "Останнє"))
    return [{h[0]: b["label"], h[1]: b["hits"], h[2]: b["hits_7d"], h[3]: b["last_hit"] or "-"} for b in data["baits"]]


def kinds_line(data: dict, is_en: bool) -> str:
    if not data["kinds"]:
        return ""
    names = ", ".join(f"{KINDS[k][0 if is_en else 1]}: {n}" for k, n in data["kinds"])
    return ("Who knocked (by client type): " if is_en else "Хто стукав (за типом клієнта): ") + names + "."


def countries_line(data: dict, is_en: bool) -> str:
    if not data["countries"]:
        return ""
    names = ", ".join(f"{c} {n}" for c, n in data["countries"])
    return ("Top countries (by the request's network, not by the person): " if is_en else
            "Топ країн (за мережею запиту, а не за людиною): ") + names + "."


def about(is_en: bool) -> str:
    """Розгорнутий опис для згорнутого блоку «Що це таке» (markdown)."""
    if is_en:
        return (
            "**What it is.** A honeytoken is a decoy that looks like something worth stealing (here: an address in a fake `.env` or an "
            "old commit) and has no real use. Nobody who works with the project needs it, so any visit means someone was scanning "
            "or digging through the files.\n\n"
            "**What is recorded.** Time, request method, client type, country by network, IP, a trimmed User-Agent and the "
            "requested path. They go into a private security log that only the owner can read, kept 90 days. This page shows only "
            "counters: no IPs, no User-Agents.\n\n"
            "**How to read it.** Most hits are bots that scrape public repositories for keys, not a person aiming at this project. "
            "The decoy only signals; it does not stop anything. The answer to every visitor is the same, so a visitor cannot tell "
            "whether it hit a decoy.")
    return (
        "**Що це.** Медовий токен - приманка, схожа на те, що варто вкрасти (тут: адреса у фальшивому `.env` чи старому коміті), "
        "але без жодного справжнього призначення. Нікому, хто працює з проєктом, вона не потрібна, тож будь-яке звернення означає, "
        "що хтось сканував або перебирав файли.\n\n"
        "**Що записується.** Час, метод запиту, тип клієнта, країна за мережею, IP, обрізаний User-Agent і запитаний шлях. Усе "
        "це лежить у закритому журналі безпеки, який бачить лише власник, і зберігається 90 діб. На сторінці лише лічильники: "
        "без IP і без User-Agent.\n\n"
        "**Як читати.** Більшість спрацювань - боти, що збирають ключі з публічних репозиторіїв, а не людина, яка цілиться саме в цей "
        "проєкт. Приманка лише сигналить і нічого не зупиняє. Усім відвідувачам відповідь однакова, тож відвідувач не дізнається, "
        "що натрапив на приманку.")
