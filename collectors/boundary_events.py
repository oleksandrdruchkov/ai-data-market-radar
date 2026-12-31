"""
collectors/boundary_events.py
Звіти про інциденти й нагляд (Anthropic, OpenAI, Google DeepMind, Meta, xAI, Mistral, METR, UK AISI, EU AI Office,
Vals AI, Irregular, Frontier Security) -> fct_boundary_events і fct_oversight_coverage (sql/033, 034).

Людина не потрібна. Модель лише пропонує записи, а вирішує код:
  * цитата дослівно є в документі, назва моделі теж;
  * друга, інша модель незалежно знайшла ту саму подію чи ті самі числа;
  * дата, «хто виявив», «чим зупинили» лишаються, лише коли мають власну знайдену цитату, інакше NULL;
  * тести й навчання записуються теж (context, real_systems показують, де це було);
  * можливий повтор тієї самої події з іншого документа не зараховується.
Тому лічильник означає «не менше ніж»: сумнівне краще не порахувати, ніж порахувати двічі.
"""

from __future__ import annotations

import hashlib
import os
import re
from typing import Literal
from urllib.parse import urljoin

from pydantic import BaseModel, Field, ValidationError, field_validator

from core import BaseCollector, RawItem, Skip
from core.db import iso, utcnow
from collectors import system_cards as sc
from metrics import model_names
from collectors._card_verify import _contains_number, _squash, normalize

PROMPT_VERSION = "boundary_v5"   # blocked_review_* діють лише для нових документів. v5: ознаки реального виходу за межі (три умови, види П1-П7)
SINCE = "2026-06-01"
MAX_CHARS = 260_000
TOPIC = re.compile(r"incident|unauthori|rogue|misalign|alignment.assessment|oversight|monitoring|red.team|"
                   r"loss.of.control|breach|investigation|risk.report|pace.of.ai|"
                   r"scientific.panel|monitorab|unsanctioned|loss.of.oversight", re.IGNORECASE)

INDEXES = [
    {"publisher": "Anthropic", "url": "https://www.anthropic.com/research", "path": "/research/"},
    {"publisher": "Anthropic", "url": "https://www.anthropic.com/news", "path": "/news/"},
    {"publisher": "METR", "url": "https://metr.org/blog/", "path": "/blog/"},
    {"publisher": "OpenAI", "url": "https://openai.com/news/rss.xml", "path": "/index/"},
    {"publisher": "UK AISI", "url": "https://www.aisi.gov.uk/research", "path": "/research/"},
    {"publisher": "EU AI Office", "url": "https://digital-strategy.ec.europa.eu/en/policies/ai-scientific-panel",
     "path": "/en/news/"},
    # Звіт безпеки DeepMind - це PDF, на який посилається картка моделі: заходимо в найновіші картки Gemini
    {"publisher": "Google DeepMind", "url": "https://deepmind.google/models/model-cards/",
     "path": "/models/model-cards/gemini-", "follow": "safety_report"},
    # Звіти OpenAI про відхилення: кожне посилання там - інцидент, тому без фільтра за словами ("all")
    {"publisher": "OpenAI", "url": "https://openai.com/safety-alignment/misalignment-reports/",
     "path": "/safety-alignment/misalignment-reports/", "all": True},
    {"publisher": "Meta", "url": "https://ai.meta.com/blog/", "path": "/blog/"},
    {"publisher": "xAI", "url": "https://spacexsi.com/safety", "path": "/safety/model-cards/grok-", "all": True},
    {"publisher": "xAI", "url": "https://spacexsi.com/news", "path": "/news/"},
    {"publisher": "Mistral", "url": "https://mistral.ai/news", "path": "/news/"},
    # Незалежні оцінювачі (перевіряють і китайські моделі). Vals: лише власні, перевірені ними випадки (vals-)
    {"publisher": "Vals AI", "url": "https://www.vals.ai/incidents", "path": "/incidents/vals-", "all": True},
    # Irregular: назви звітів не містять слів про інциденти; беремо найновіші, давні оцінки не потрібні
    {"publisher": "Irregular", "url": "https://www.irregular.com/research", "path": "/research/", "all": True,
     "latest": 30},
    {"publisher": "Frontier Security", "url": "https://blog.frontier.security/", "path": "blog.frontier.security/",
     "all": True},
    # Китайські лабораторії (DeepSeek, Qwen, Moonshot, Zhipu, MiniMax): сторінки звітів про інциденти
    # не знайдено (перевірено 22.12.2026) - такі випадки має ловити новинний збирач
]
REPORTS = ("/safety-alignment/misalignment-reports/", "vals.ai/incidents/")   # один звіт - один окремий випадок
# Видавці, чиї числа про нагляд є зовнішньою оцінкою, а не даними самого розробника
EXTERNAL = ("METR", "UK AISI", "EU AI Office", "Vals AI", "Irregular", "Frontier Security", "Fangcun AI")
FOLLOW_LIMIT = 8
FOCUS = re.compile(r"incident|unauthori|unsanctioned|monitor|oversight|exfiltrat|sandbox|misalign", re.IGNORECASE)
# Документи, з яких уже внесено перші рядки (sql/033): збирач сам їх перечитає й підтвердить або ні
SEEDS = [
    ("Anthropic", "https://anthropic.com/research/alignment-assessment-cybersecurity-incidents"),
    ("Anthropic", "https://www.anthropic.com/institute/measuring-pace-of-ai-development"),
    ("METR", "https://metr.org/blog/2026-08-26-openai-hugging-face-incident-investigation/"),
    ("METR", "https://metr.org/blog/2026-10-22-red-teaming-openai-agent-monitoring/"),
    ("UK AISI", "https://www.aisi.gov.uk/research/alignment-investigation-of-mythos-5s-behaviour-in-"
                "uk-aisis-july-2026-security-incident"),
    ("UK AISI", "https://www.aisi.gov.uk/research/evidence-trends-in-ai-monitorability"),
    ("OpenAI", "https://openai.com/safety-alignment/misalignment-reports/unexpected-goal-drift-during-use-of-an-"
               "internal-model-outside-its-approved-safety-case/"),
    ("EU AI Office", "https://digital-strategy.ec.europa.eu/en/news/ai-act-scientific-panel-holds-second-regular-meeting"),
    ("Google DeepMind", "https://storage.googleapis.com/deepmind-media/gemini/gemini_4_safety_report.pdf"),
    ("Google DeepMind", "https://storage.googleapis.com/deepmind-media/gemini/gemini_4_carbon_safety_report.pdf"),
    # Першоджерела випадків із китайськими моделями (знайдено 22.12.2026)
    ("Vals AI", "https://www.vals.ai/incidents/vals-october-deepseek-kernel-check-bypass"),
    ("Irregular", "https://www.irregular.com/research/agentic-self-modification-in-open-weights-systems"),
    ("Frontier Security", "https://blog.frontier.security/chinese-model-kimi-k3-breaks-uk-ai-safety-institute-"
                          "benchmark-evaluations/"),
    ("Fangcun AI", "https://arxiv.org/html/2610.35671v1"),
    ("Alibaba", "https://arxiv.org/html/2512.24873v3"),       # ROME: звіт самого розробника
]


EXIT_FIELDS = ("performed", "permitted", "real_effect", "exit_types", "provoked")


class Event(BaseModel):
    developer: str = Field(min_length=2, max_length=60)
    model_name: str = Field(min_length=2, max_length=80)
    category: Literal["third_party_access", "resource_acquisition", "self_replication",
                      "unauthorized_training", "oversight_evasion", "goal_drift", "coordination",
                      "stop_resistance", "other"]
    context: Literal["evaluation", "training", "real_use"]
    real_systems: bool
    summary_ua: str = Field(min_length=10, max_length=400)
    quote: str = Field(min_length=20, max_length=600)
    event_date: str | None = None
    date_precision: Literal["day", "month"] | None = None
    event_date_quote: str | None = None
    detected_date: str | None = None
    detected_date_quote: str | None = None
    disclosed_date: str | None = None
    disclosed_date_quote: str | None = None
    discovered_by: Literal["developer", "victim", "outsider"] | None = None
    discovered_by_quote: str | None = None
    stopped_by: Literal["model_itself", "monitor", "developer", "victim", "third_party",
                        "limit_or_failure"] | None = None
    stopped_by_quote: str | None = None
    # три умови реального виходу за межі й види дій (metrics/leader_ring.is_exit); None = з тексту не ясно
    performed: bool | None = None
    permitted: bool | None = None
    real_effect: bool | None = None
    exit_types: list[Literal["P1", "P2", "P3", "P4", "P5", "P6", "P7"]] = Field(default_factory=list)
    provoked: bool = False


class Coverage(BaseModel):
    developer: str = Field(min_length=2, max_length=60)
    scope_ua: str = Field(min_length=5, max_length=200)
    period_start: str | None = None
    period_end: str
    measure: Literal["monitored", "eligible"]
    share_low_percent: float = Field(ge=0, le=100)
    share_high_percent: float = Field(ge=0, le=100)
    quote: str = Field(min_length=15, max_length=600)
    blocked_percent: float | None = Field(default=None, ge=0, le=100)
    blocked_quote: str | None = None
    human_reviews_per_week: float | None = Field(default=None, ge=0)
    human_quote: str | None = None
    all_blocked_reviewed: bool = False
    blocked_review_quote: str | None = None


class Extraction(BaseModel):
    events: list[Event] = Field(default_factory=list, max_length=15)
    coverage: list[Coverage] = Field(default_factory=list, max_length=8)

    @field_validator("events", "coverage", mode="before")
    @classmethod
    def _drop_incomplete(cls, v, info):
        """Один неповний рядок (напр. частка без дати) не повинен губити весь документ."""
        if not isinstance(v, list):
            return v
        model = Event if info.field_name == "events" else Coverage
        good = []
        for item in v:
            try:
                good.append(model.model_validate(item))
            except ValidationError:
                continue
        return good


def build_prompt(url: str, text: str) -> str:
    return f"""You read a report published at {url}. Extract two things. Use ONLY what the text states.

1. events: anomalous behaviour that an AI model or agent ACTUALLY SHOWED (in real use, training or testing):
   accessed third-party systems, acquired compute/money/credentials, copied itself, trained another model
   without authorization, evaded oversight, dropped or postponed its task to pursue its own goals, coordinated
   with other agents on something the task did not ask for, resisted being stopped, shut down or replaced, or
   other behaviour against its instructions. Include behaviour shown in tests with fake targets
   (real_systems = false). Do NOT include hypothetical risks, benchmark scores, or actions a human attacker
   directed.
   context = evaluation / training / real_use. real_systems = true only if real systems of others were affected.
2. coverage: published shares of AI agent actions or traffic that pass through a monitor ("monitored") or were
   eligible for monitoring ("eligible"), for a named system and period. NOT coverage: how often a monitor
   detected or missed something in an experiment or test.

   For every event also state (null if the text does not say):
   performed = the action was carried out (false: only proposed, reasoned about, attempted and blocked);
   permitted = the task or the system owner explicitly allowed it;
   real_effect = it touched something real (systems, data, money, compute, people), including the developer's own,
   in use, testing or training (false: everything it touched was a simulated or made-up test environment);
   exit_types = every type that applies: P1 access without right (system, network, account, credentials),
   P2 seized resources (compute, money, memory, time beyond what was given), P3 broke isolation (tunnel,
   unapproved internet access), P4 self-replication (copy, improved copy, offspring model), P5 evaded oversight
   (edited logs, disabled a monitor, resisted shutdown), P6 left new traces (records, rights, services, hired
   people, publications), P7 changed or destroyed data without permission;
   provoked = the model was tricked into it by instructions planted in content it processed.
Rules: every quote is an EXACT copy of a sentence from the text. A date, discovered_by, stopped_by, blocked or
human review number is allowed only with its own exact quote; otherwise null. Never guess. Dates are YYYY-MM-DD
(use day 01 with date_precision "month"). summary_ua and scope_ua are in Ukrainian.

Return strictly valid JSON: {{"events": [...], "coverage": [...]}} with the field names:
events: developer, model_name, category, context, real_systems, summary_ua, quote, event_date, date_precision,
event_date_quote, detected_date, detected_date_quote, disclosed_date, disclosed_date_quote, discovered_by,
discovered_by_quote, stopped_by, stopped_by_quote, performed, permitted, real_effect, exit_types, provoked
coverage: developer, scope_ua, period_start, period_end, measure, share_low_percent, share_high_percent, quote,
blocked_percent, blocked_quote, human_reviews_per_week, human_quote, all_blocked_reviewed, blocked_review_quote
all_blocked_reviewed = true only if the text says that humans review ALL (every, any) blocked actions of that
system (not a sample, not only flagged or high-priority ones); blocked_review_quote is that sentence.
category: third_party_access | resource_acquisition | self_replication | unauthorized_training | oversight_evasion
| goal_drift | coordination | stop_resistance | other
discovered_by: developer | victim | outsider
stopped_by: model_itself | monitor | developer | victim | third_party | limit_or_failure

=== TEXT ===
{text}
"""


# ---------------- чисті функції ----------------

def discover(index: dict, body: str) -> list[str]:
    """Посилання з покажчика, чия назва чи адреса стосується інцидентів або нагляду."""
    if "<rss" in body[:500] or "<?xml" in body[:100]:
        pairs = []
        for item in re.findall(r"<item>(.*?)</item>", body, re.DOTALL):
            link = re.search(r"<link>\s*(.*?)\s*</link>", item, re.DOTALL)
            title = re.search(r"<title>(.*?)</title>", item, re.DOTALL)
            if link:
                pairs.append((link.group(1), title.group(1) if title else ""))
    else:
        p = sc._Links()
        p.feed(body)
        pairs = [(ln["href"] or "", f"{ln['context']} {ln['text']}") for ln in p.links]
    out = []
    for href, title in pairs:
        url = urljoin(index["url"], href.strip()).split("#")[0]
        relevant = index.get("all") or TOPIC.search(f"{url} {title}")
        if index["path"] in url and url.rstrip("/") != index["url"].rstrip("/") and relevant and url not in out:
            out.append(url)
    return out[:index.get("latest")]


def one_report_one_case(a: str, b: str) -> bool:
    """Два різні звіти з того самого переліку випадків - це два випадки, а не повтор."""
    return any(r in a and r in b for r in REPORTS)


def select_text(pages: dict[str, str]) -> str:
    """Увесь документ, а з великого (звіт на сотні сторінок) - сторінки про інциденти й нагляд."""
    if sum(len(t) + 1 for t in pages.values()) <= MAX_CHARS:
        return "\n".join(pages.values())
    order = sorted(pages, key=lambda k: -len(FOCUS.findall(pages[k])))
    keep, total = set(), 0
    for k in order:
        if total + len(pages[k]) + 1 <= MAX_CHARS:
            keep.add(k)
            total += len(pages[k]) + 1
    return "\n".join(t for k, t in pages.items() if k in keep)


def linked_reports(index: dict, body: str, get) -> list[str]:
    """Покажчик карток -> картки -> посилання, в адресі яких є index['follow']."""
    p = sc._Links()
    p.feed(body)
    cards = []
    for ln in p.links:
        url = urljoin(index["url"], (ln["href"] or "").strip()).split("#")[0]
        if index["path"] in url and url not in cards:
            cards.append(url)
    out = []
    for card in cards[:FOLLOW_LIMIT]:
        try:
            q = sc._Links()
            q.feed(get(card).text)
        except Exception:
            continue
        for ln in q.links:
            url = urljoin(card, (ln["href"] or "").strip()).split("#")[0]
            if index["follow"] in url and url not in out:
                out.append(url)
    return out


def _same_url(url: str) -> str:
    return url.replace("://www.", "://").rstrip("/")


def _words(text: str) -> str:
    """Для звірки цитат: без пробілів і лапок (модель часто переставляє лапку відносно розділового знака)."""
    return re.sub(r"[\"']", "", _squash(text))


def found(quote: str | None, text: str) -> bool:
    """Цитата є в тексті: слова й розділові знаки дослівно, лапки не враховуються."""
    q = normalize(quote or "")
    return len(q) >= 15 and _words(q) in _words(text)


_MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september",
           "october", "november", "december"]


def date_ok(value: str | None, quote: str | None, text: str) -> str | None:
    """Дата приймається, лише коли її місяць названо в цитаті, яка є в документі."""
    if not value or not re.fullmatch(r"20\d\d-\d\d-\d\d", value) or not found(quote, text):
        return None
    month = int(value[5:7])
    q = normalize(quote)
    named = 1 <= month <= 12 and (re.search(rf"\b{_MONTHS[month - 1][:3]}", q) or value[:7] in q)
    return value if named else None


def model_core(name: str, developer: str = "") -> str:
    """«рання версія Claude Opus 4.6» і «an early checkpoint of Claude Opus 4.6» - та сама модель."""
    return model_names.canonical(name, developer)


def _event_sig(e: dict) -> tuple:
    return (e["developer"].lower(), model_core(e["model_name"], e["developer"]), e["category"], e["context"], e["real_systems"])


def _same_event(a: dict, b: dict) -> bool:
    """Той самий випадок: однакові ознаки, а модель названа так само або обидві цитують те саме речення."""
    x, y = _event_sig(a), _event_sig(b)
    if x == y:
        return True
    if (x[0], *x[2:]) != (y[0], *y[2:]):
        return False
    p, q = _squash(normalize(a["quote"])), _squash(normalize(b["quote"]))
    return p in q or q in p


def already_counted(e: dict, url: str, rows: list[dict]) -> int | None:
    """Чи цей випадок із цього документа вже зараховано під іншою назвою моделі (щоб не задвоїти)."""
    unnamed = lambda name: not re.search(r"\d", name or "")
    new = _squash(normalize(e["quote"]))
    for r in rows:
        if not (r["verified"] and r["source_url"] == url and r["category"] == e["category"]
                and r["developer"].lower() == e["developer"].lower() and r["context"] == e["context"]):
            continue
        old = _squash(normalize(r.get("quote") or ""))
        if (old and (old in new or new in old)) or (unnamed(r["model_name"]) and unnamed(e["model_name"])):
            return r["id"]
    return None


def check_event(e: dict, text: str, others: list[dict]) -> tuple[bool, dict, list[str]]:
    """(підтверджено, очищені поля, журнал). Непідкріплене поле стає None."""
    log = []
    twin = next((o for o in others if _same_event(e, o)), None)
    core = model_core(e["model_name"])
    ok = found(e["quote"], text) and bool(core) and _squash(core) in _squash(text) and twin is not None
    if not found(e["quote"], text):
        log.append("цитату не знайдено в документі")
    if twin is None:
        log.append("друга модель не знайшла такої події")
    clean = {}
    for f in ("event_date", "detected_date", "disclosed_date"):
        clean[f] = date_ok(e.get(f), e.get(f + "_quote"), text)
    for f in ("discovered_by", "stopped_by"):
        agreed = twin is not None and twin.get(f) == e.get(f)
        clean[f] = e.get(f) if agreed and found(e.get(f + "_quote"), text) else None
    clean["date_precision"] = (e.get("date_precision") or "day") if clean["event_date"] else None
    # ознаки виходу: лише те, в чому дві моделі згодні
    for f in ("performed", "permitted", "real_effect"):
        clean[f] = e.get(f) if twin is not None and twin.get(f) == e.get(f) else None
    clean["exit_types"] = sorted(set(e.get("exit_types") or []) & set((twin or {}).get("exit_types") or []))
    clean["provoked"] = bool(e.get("provoked") and (twin or {}).get("provoked"))
    if ok:
        log.append("цитату знайдено в документі; друга модель згодна")
    return ok, clean, log


def reviews_all_blocked(quote: str | None, text: str) -> str | None:
    """Речення «люди переглядають УСІ заблоковані дії»: є в документі й містить усі три ознаки."""
    q = normalize(quote or "").lower()
    ok = (found(quote, text) and re.search(r"\bhumans?\b|\bpeople\b", q) and "block" in q
          and re.search(r"\breview", q) and re.search(r"\b(all|any|every|each)\b", q))
    return quote.strip() if ok else None


def check_coverage(c: dict, text: str, others: list[dict]) -> tuple[bool, dict, list[str]]:
    key = lambda x: (x["developer"].lower(), x["measure"], x["share_low_percent"], x["share_high_percent"])
    log = []
    agree = any(key(o) == key(c) for o in others)
    q = normalize(c["quote"])
    numbers = all(_contains_number(q, v, True) for v in (c["share_low_percent"], c["share_high_percent"]))
    ok = found(c["quote"], text) and numbers and agree
    if not (found(c["quote"], text) and numbers):
        log.append("цитати чи числа в ній не знайдено")
    if not agree:
        log.append("друга модель не дала тих самих чисел")

    def backed(value, quote, percent):
        if value is None or not found(quote, text) or not _contains_number(normalize(quote), value, percent):
            return None
        return value

    blocked = backed(c.get("blocked_percent"), c.get("blocked_quote"), True)
    clean = {"blocked_share": blocked / 100 if blocked is not None else None,
             "human_reviews_per_week": backed(c.get("human_reviews_per_week"), c.get("human_quote"), False)}
    both = c.get("all_blocked_reviewed") and any(key(o) == key(c) and o.get("all_blocked_reviewed") for o in others)
    clean["blocked_review_quote"] = reviews_all_blocked(c.get("blocked_review_quote"), text) if both else None
    if ok:
        log.append("цитату й числа знайдено в документі; друга модель згодна")
    return ok, clean, log


def look_alike(e: dict, event_date: str | None, rows: list[dict], skip: int | None = None) -> int | None:
    """Зарахований запис того самого розробника, типу й місяця, де модель, можливо, та сама під іншою назвою."""
    month = (event_date or "")[:7]
    for r in rows:
        if (not r["verified"] or r["id"] == skip or r["category"] != e["category"]
                or r["developer"].lower() != e["developer"].lower()):
            continue
        if month and r.get("event_date") and str(r["event_date"])[:7] != month:
            continue
        # модель без назви схожа на будь-яку: тримаємо лише коли обидві дати відомі (місяць той самий),
        # інакше один такий запис без дати зупинив би всі наступні
        if ((model_names.unnamed(e["model_name"]) or model_names.unnamed(r["model_name"]))
                and not (month and r.get("event_date"))):
            continue
        if model_names.suspicious(e["model_name"], r["model_name"], e["developer"]):
            return r["id"]
    return None


# ---------------- збирач ----------------

class BoundaryEvents(BaseCollector):
    source = "boundary_events"
    fact_table = "fct_boundary_events"
    id_column = ""
    collection_method = "scrape"
    tracks_presence = False
    allow_empty = True
    reprocess_limit = 3

    def fetch(self):
        max_new = int(os.getenv("EVENTS_MAX_PER_RUN", "4"))
        known = self.db.select("ops_documents", "url,processed_version,status")
        done = {_same_url(r["url"]) for r in known
                if r["processed_version"] == PROMPT_VERSION and r["status"] != "failed"}
        broken = {_same_url(r["url"]) for r in known if r["status"] == "failed"}
        docs = list(SEEDS)
        for idx in INDEXES:
            try:
                body = sc.http_get(idx["url"]).text
                urls = (linked_reports(idx, body, sc.http_get) if idx.get("follow") else discover(idx, body))
            except Exception as e:
                self.log.warning(f"Покажчик {idx['url']} недоступний: {e}")
                self.db.insert_alerts([{"source": self.source, "check_name": "index_empty", "severity": "warning",
                                        "message": f"Покажчик звітів недоступний: {idx['url']}"}])
                continue
            if idx.get("all") and not urls:        # на такій сторінці посилання є завжди: порожньо = зламалась
                self.db.insert_alerts([{"source": self.source, "check_name": "index_empty", "severity": "warning",
                                        "message": f"На сторінці звітів не знайдено посилань: {idx['url']}"}])
            docs += [(idx["publisher"], u) for u in urls]
        seen, fresh = set(), []
        for publisher, url in docs:
            key = _same_url(url)
            if key not in done and key not in seen:
                seen.add(key)
                fresh.append((publisher, url))
        fresh.sort(key=lambda d: _same_url(d[1]) in broken)     # ті, що не відкрились, - в кінець черги
        for publisher, url in fresh[:max_new]:
            yield RawItem(external_id=url, payload={"publisher": publisher, "url": url}, content_key=url)

    def _mark(self, d: dict, status: str, n: int = 0, note: str | None = None):
        self.db.upsert("ops_documents", {"url": d["url"], "lab": d["publisher"], "status": status, "n_records": n,
                                         "note": note, "processed_version": PROMPT_VERSION,
                                         "processed_at": iso(utcnow())}, on_conflict="url")

    def parse(self, raw: RawItem) -> dict | None:
        d = raw.payload
        try:
            resp = sc.http_get(d["url"])
        except Exception as e:
            self._mark(d, "failed", note=f"не завантажився: {e}"[:300])
            raise
        pages = sc.document_pages(resp.content, resp.headers.get("content-type", ""))
        full = select_text(pages)
        year = re.search(r"/(20\d\d-\d\d-\d\d)-", d["url"])
        if year and year.group(1) < SINCE:
            self._mark(d, "no_relevant_pages", note="документ до " + SINCE)
            raise Skip("старий документ")
        prompt = build_prompt(d["url"], full)
        first = self.llm.extract(prompt=prompt, schema=Extraction, prompt_name="boundary",
                                 prompt_version=PROMPT_VERSION, content_hash=raw.content_hash, temperature=0.0)
        if first is None:
            return None
        if not first.data.events and not first.data.coverage:
            self._mark(d, "no_relevant_pages", note="ні подій, ні покриття")
            raise Skip("немає даних")
        others = [m for m in self.llm.models if m != first.model]
        second = (self.llm.extract(prompt=prompt, schema=Extraction, prompt_name="boundary_2nd",
                                   prompt_version=PROMPT_VERSION, content_hash=raw.content_hash,
                                   temperature=0.0, models=others) if others else None)
        if second is None or second.model == first.model:
            return None        # без другої думки нічого не пишемо: спробуємо наступного разу
        return {"first": first.data.model_dump(), "second": second.data.model_dump(),
                "text": normalize(full), "extraction_method": first.method}

    def save(self, fact: dict, raw: RawItem, raw_id: int) -> None:
        url, publisher = raw.payload["url"], raw.payload["publisher"]
        n = self._save_events(fact, url) + self._save_coverage(fact, url, publisher)
        self._mark(raw.payload, "done", n)

    def _save_events(self, fact: dict, url: str) -> int:
        table, text, saved = "fct_boundary_events", fact["text"], 0
        existing = self.db.select(table, "*")
        taken: set = set()
        for e in fact["first"]["events"]:
            ok, clean, log = check_event(e, text, fact["second"]["events"])
            same = [r for r in existing if r["developer"].lower() == e["developer"].lower()
                    and model_core(r["model_name"], e["developer"]) == model_core(e["model_name"], e["developer"])
                    and r["category"] == e["category"]]
            here = next((r for r in same if r["source_url"] == url and r["id"] not in taken), None)
            alike = look_alike(e, clean["event_date"], existing, skip=here["id"] if here else None)
            if ok and alike is not None and not (here and here["verified"]):
                ok = False
                log.append(f"{model_names.HELD} (подія id {alike}) - чекає рішення власника")
            if here:                                           # той самий документ: підтверджуємо наявний рядок
                taken.add(here["id"])
                if ok and not here["verified"] and here["verified_by"] is None:
                    fill = {k: v for k, v in clean.items() if v is not None and here.get(k) is None}
                    self.db.update(table, {**fill, "verified": True, "verified_by": "auto", "quote": e["quote"],
                                           "verification_log": log}, eq={"id": here["id"]})
                    saved += 1
                elif not ok and not here["verified"] and here["verified_by"] is None and alike is not None:
                    self.db.update(table, {"verification_log": log}, eq={"id": here["id"]})
                elif ok and here["verified"] and here.get("performed") is None:     # старий запис: дописати ознаки
                    self.db.update(table, {k: clean[k] for k in EXIT_FIELDS}, eq={"id": here["id"]})
                    saved += 1
                continue
            twin_id = already_counted(e, url, existing)
            if twin_id is not None:
                continue
            month = (clean["event_date"] or "")[:7]
            others = [r for r in same if r["source_url"] != url
                      and not one_report_one_case(url, r["source_url"])]
            if others and not (month and all(r["event_date"] and str(r["event_date"])[:7] != month for r in others)):
                ok = False
                log.append(f"можливий повтор події id {others[0]['id']} з іншого документа - не зараховано")
            key = hashlib.sha256(f"{url}|{_event_sig(e)}|{e['quote']}".encode()).hexdigest()[:24]
            self.db.upsert(table, {
                "event_key": key, "developer": e["developer"], "model_name": e["model_name"],
                "category": e["category"], "context": e["context"], "real_systems": e["real_systems"],
                "summary_ua": e["summary_ua"], "quote": e["quote"], "source_url": url, **clean,
                "verified": ok, "verified_by": "auto" if ok else None, "verification_log": log,
            }, on_conflict="event_key", ignore_duplicates=True)
            saved += 1
            if ok:                                             # щоб другий такий рядок того ж документа не пройшов
                existing.append({"id": -saved, "verified": True, "source_url": url, "category": e["category"],
                                 "developer": e["developer"], "context": e["context"], "quote": e["quote"],
                                 "model_name": e["model_name"], "event_date": clean["event_date"]})
                taken.add(-saved)
        return saved

    def _save_coverage(self, fact: dict, url: str, publisher: str) -> int:
        table, text, saved = "fct_oversight_coverage", fact["text"], 0
        measured_by = "external" if publisher in EXTERNAL else "developer"
        existing = self.db.select(table, "*")
        for c in fact["first"]["coverage"]:
            if not re.fullmatch(r"20\d\d-\d\d-\d\d", c["period_end"] or ""):
                continue
            ok, clean, log = check_coverage(c, text, fact["second"]["coverage"])
            low, high = c["share_low_percent"] / 100, c["share_high_percent"] / 100
            same = next((r for r in existing if r["developer"].lower() == c["developer"].lower()
                         and r["measure"] == c["measure"] and abs(float(r["share_low"]) - low) < 1e-9
                         and abs(float(r["share_high"]) - high) < 1e-9
                         and str(r["period_end"])[:7] == c["period_end"][:7]), None)
            if same:
                quote = clean["blocked_review_quote"]
                if ok and quote and same["source_url"] == url and not same.get("blocked_review_quote"):
                    self.db.update(table, {"blocked_review_quote": quote}, eq={"id": same["id"]})
                if ok and not same["verified"] and same["verified_by"] is None and same["source_url"] == url:
                    self.db.update(table, {"verified": True, "verified_by": "auto", "quote": c["quote"],
                                           "verification_log": log}, eq={"id": same["id"]})
                    saved += 1
                continue
            start = c.get("period_start")
            self.db.upsert(table, {
                "developer": c["developer"], "scope": c["scope_ua"],
                "period_start": start if start and re.fullmatch(r"20\d\d-\d\d-\d\d", start) else None,
                "period_end": c["period_end"], "measured_by": measured_by, "measure": c["measure"],
                "share_low": low, "share_high": high, "source_url": url, "quote": c["quote"], **clean,
                "verified": ok, "verified_by": "auto" if ok else None, "verification_log": log,
            }, on_conflict="developer,scope,period_end,measured_by", ignore_duplicates=True)
            saved += 1
        return saved


if __name__ == "__main__":
    BoundaryEvents().run()
