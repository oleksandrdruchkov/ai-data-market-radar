"""
metrics/release_cadence.py
Темп рекордів провідних лабораторій -> fct_metric_values (по місяцях, region='GLOBAL').

Рекорд: модель, що перевищила попередній найкращий ECI своєї лабораторії більш ніж на RECORD_MARGIN
пунктів (рішення власника 20.12.2026: один пункт ECI). Записи одного дня зливаються, лишається вищий.
Інтервал: дні від одного рекорду лабораторії до наступного.

Показники (period_start = перший день місяця, дані до кінця місяця або до сьогодні):
  record_interval_median_6m  медіана інтервалів між рекордами, що завершились за останні 6 місяців (дні);
  record_accel               у скільки разів на рік скорочуються інтервали між рекордами (усі завершені
                             інтервали з березня 2023), з межами 95% (бутстреп). Лабораторії мають власний
                             рівень інтервалу. Вікно «останні 12 місяців» не береться навмисно: відбір за
                             датою завершення залишає в ньому лише довгі давні інтервали й завищує нахил
                             (перевірено: ×4,7 замість ×1,56);
  frontier_eci               найкращий ECI серед семи лабораторій на кінець місяця;
  frontier_eci_gain_12m      приріст frontier_eci за останні 12 місяців (пункти).

Чесність ряду:
  * лише лабораторії зі списку LABS; модель, якої немає в fct_capability_index (збирач Epoch), не враховується;
  * якщо інтервалів у вікні замало (MIN_INTERVALS), значення не пишеться, а не підставляється;
  * поточний місяць позначається is_estimate = true (ще не закінчився);
  * дрібні «рекорди» частково шум: довірчий інтервал однієї моделі кілька пунктів; поріг - домовленість.

Запуск: python -m metrics.release_cadence   (після collectors.epoch_horizons)
"""

from __future__ import annotations

import sys
import logging
from datetime import date, timedelta

import numpy as np

from core.db import Db

log = logging.getLogger("radar.metrics.release_cadence")

RUN_LABEL = "metrics_release_cadence"
METHOD_VERSION = "v1"

RECORD_MARGIN = 1.0               # пунктів ECI понад попередній найкращий
SERIES_START = date(2023, 3, 1)   # інтервали, що починаються раніше, не рахуються
MIN_INTERVALS = {"median": 8, "accel": 20}
BOOTSTRAP = 500
SEED = 20261220

# Назви організацій у fct_capability_index -> лабораторія. Спільні записи Google DeepMind і Google - Google.
LABS = {
    "Anthropic": "Anthropic",
    "OpenAI": "OpenAI",
    "Google DeepMind": "Google",
    "Google": "Google",
    "Google DeepMind,Google": "Google",
    "DeepSeek": "DeepSeek",
    "xAI": "xAI",
    "Meta AI": "Meta",
    "Alibaba": "Alibaba",
}
# Коротка назва для нової лабораторії
SHORT = {"Z.ai (Zhipu AI)": "Zhipu"}
# Нова лабораторія додається сама (наша умовність): щонайменше NEW_LAB_MODELS моделей в Epoch і за останні
# 12 місяців хоч одна відставала від найсильнішої на той час моделі не більше ніж на NEW_LAB_GAP пунктів ECI.
NEW_LAB_MODELS = 5
NEW_LAB_GAP = 10.0


def lab_map(models: list[dict], today: date | None = None) -> dict[str, str]:
    """Назва організації -> лабораторія: сталі з LABS плюс нові, що відповідають умові вище.
    Спільні записи кількох організацій (через кому), яких немає в LABS, не враховуються."""
    today = today or date.today()
    rows = sorted((str(m["release_date"])[:10], float(m["eci"]), (m.get("organization") or "").strip())
                  for m in models if m.get("eci") is not None and m.get("release_date"))
    best, count, close = float("-inf"), {}, set()
    since = (today - timedelta(days=365)).isoformat()
    day_best = {}
    for d, v, _ in rows:                          # моделі одного дня порівнюються з найсильнішою цього дня
        best = max(best, v)
        day_best[d] = best
    for d, v, org in rows:
        count[org] = count.get(org, 0) + 1
        if since < d <= today.isoformat() and day_best[d] - v <= NEW_LAB_GAP:
            close.add(org)
    new = {o: SHORT.get(o, o) for o in close if o and "," not in o and count[o] >= NEW_LAB_MODELS}
    return {**new, **LABS}


def month_start(d: date) -> date:
    return d.replace(day=1)


def month_end(d: date) -> date:
    nxt = date(d.year + (d.month == 12), d.month % 12 + 1, 1)
    return date.fromordinal(nxt.toordinal() - 1)


def add_months(d: date, n: int) -> date:
    k = d.year * 12 + (d.month - 1) + n
    return date(k // 12, k % 12 + 1, 1)


def records_by_lab(models: list[dict], margin: float = RECORD_MARGIN) -> dict[str, list[tuple[date, float, str]]]:
    """Чиста функція: моделі (organization, release_date, eci, display_name) -> рекорди кожної лабораторії."""
    per_lab: dict[str, list[tuple[date, float, str]]] = {}
    labs = lab_map(models)
    for m in models:
        lab = labs.get((m.get("organization") or "").strip())
        if lab is None or m.get("eci") is None or not m.get("release_date"):
            continue
        per_lab.setdefault(lab, []).append((date.fromisoformat(str(m["release_date"])[:10]),
                                            float(m["eci"]), m.get("display_name") or ""))
    out: dict[str, list[tuple[date, float, str]]] = {}
    for lab, items in per_lab.items():
        items.sort(key=lambda t: (t[0], t[1]))
        best = None
        recs: list[tuple[date, float, str]] = []
        for d, v, name in items:
            if best is None or v > best + margin:
                if recs and recs[-1][0] == d:
                    recs[-1] = (d, v, name)
                else:
                    recs.append((d, v, name))
                best = v
        out[lab] = recs
    return out


def intervals(recs: dict[str, list[tuple[date, float, str]]]) -> list[dict]:
    """Інтервали між сусідніми рекордами однієї лабораторії; початок не раніше SERIES_START."""
    out = []
    for lab, rs in recs.items():
        for (d0, v0, _), (d1, v1, name) in zip(rs[:-1], rs[1:]):
            if d0 < SERIES_START:
                continue
            out.append({"lab": lab, "start": d0, "end": d1, "days": max((d1 - d0).days, 1), "gain": v1 - v0, "model": name})
    return out


def _window(ivs: list[dict], as_of: date, months: int) -> list[dict]:
    lo = as_of - timedelta(days=round(months * 30.4375))
    return [i for i in ivs if lo < i["end"] <= as_of]


def median_interval(ivs: list[dict], as_of: date, months: int = 6) -> tuple[float, int] | None:
    w = _window(ivs, as_of, months)
    if len(w) < MIN_INTERVALS["median"]:
        return None
    return float(np.median([i["days"] for i in w])), len(w)


def _fit(w: list[dict]) -> float:
    """Скорочення інтервалу за рік: регресія ln(дні) на час початку й лабораторію (власний рівень)."""
    labs = sorted({i["lab"] for i in w})
    x0 = date(2025, 1, 1)
    X = np.zeros((len(w), len(labs) + 1))
    for r, i in enumerate(w):
        X[r, labs.index(i["lab"])] = 1.0
        X[r, -1] = (i["start"] - x0).days / 365.25
    y = np.log([i["days"] for i in w])
    beta = np.linalg.lstsq(X, y, rcond=None)[0]
    return float(np.exp(-beta[-1]))


def acceleration(ivs: list[dict], as_of: date) -> tuple[float, float, float, int] | None:
    """(у скільки разів на рік скорочуються інтервали, нижня, верхня межа 95%, n) або None, якщо даних замало."""
    w = [i for i in ivs if i["end"] <= as_of]
    if len(w) < MIN_INTERVALS["accel"] or len({i["start"] for i in w}) < 5:
        return None
    k = _fit(w)
    rng = np.random.RandomState(SEED)
    boots = []
    for _ in range(BOOTSTRAP):
        idx = rng.randint(0, len(w), len(w))
        try:
            boots.append(_fit([w[j] for j in idx]))
        except np.linalg.LinAlgError:
            continue
    if len(boots) < BOOTSTRAP // 2:
        return None
    lo, hi = np.percentile(boots, [2.5, 97.5])
    return k, float(lo), float(hi), len(w)


def rolling_medians(ivs: list[dict], today: date, months: int = 6) -> list[dict]:
    """Ковзна медіана для графіка: на кінець кожного місяця (поточний - на сьогодні) медіана інтервалів за попередні
    months місяців. Те саме вікно й поріг, що в median_interval, тож остання точка збігається з числом угорі."""
    out, month = [], month_start(SERIES_START)
    while month <= today:
        end = min(month_end(month), today)
        r = median_interval(ivs, end, months)
        if r:
            out.append({"end": end, "median": r[0], "n": r[1]})
        month = month_end(month) + timedelta(days=1)
    return out


def latest(rows: list[dict], metric_id: str) -> dict | None:
    """Останнє за period_start значення показника з build_rows(): запасний розрахунок, поки в базі порожньо."""
    mine = [r for r in rows if r["metric_id"] == metric_id]
    return max(mine, key=lambda r: r["period_start"]) if mine else None


def frontier(recs: dict[str, list[tuple[date, float, str]]], as_of: date) -> float | None:
    vals = [v for rs in recs.values() for d, v, _ in rs if d <= as_of]
    return max(vals) if vals else None


def build_rows(models: list[dict], today: date | None = None) -> list[dict]:
    """Чиста функція: моделі -> рядки fct_metric_values для чотирьох показників."""
    today = today or date.today()
    recs = records_by_lab(models)
    ivs = intervals(recs)
    if not ivs:
        return []
    first = month_start(min(i["end"] for i in ivs))
    rows: list[dict] = []
    ms = first
    while ms <= month_start(today):
        me = month_end(ms)
        as_of = min(me, today)
        base = {"period_start": ms.isoformat(), "period_end": me.isoformat(), "region": "GLOBAL",
                "is_estimate": me > today, "method_version": METHOD_VERSION}

        med = median_interval(ivs, as_of, 6)
        if med:
            rows.append({**base, "metric_id": "record_interval_median_6m", "value": round(med[0], 1),
                         "denominator": med[1]})
        acc = acceleration(ivs, as_of)
        if acc:
            rows.append({**base, "metric_id": "record_accel", "value": round(acc[0], 3),
                         "lower_bound": round(acc[1], 3), "upper_bound": round(acc[2], 3), "denominator": acc[3]})
        f_now = frontier(recs, as_of)
        if f_now is not None:
            rows.append({**base, "metric_id": "frontier_eci", "value": round(f_now, 2)})
            f_prev = frontier(recs, as_of - timedelta(days=365))
            if f_prev is not None:
                rows.append({**base, "metric_id": "frontier_eci_gain_12m", "value": round(f_now - f_prev, 2)})
        ms = add_months(ms, 1)
    return rows


def lab_waits(models: list[dict], today: date | None = None) -> list[dict]:
    """Для сторінки: по лабораторії останній рекорд, скільки днів без нового і медіана її інтервалів."""
    today = today or date.today()
    recs = records_by_lab(models)
    ivs = intervals(recs)
    out = []
    for lab, rs in recs.items():
        if not rs:
            continue
        mine = [i["days"] for i in ivs if i["lab"] == lab]
        d, v, name = rs[-1]
        out.append({"lab": lab, "last_record": d.isoformat(), "model": name, "eci": v,
                    "waiting_days": (today - d).days,
                    "median_interval": float(np.median(mine)) if mine else None, "n": len(mine)})
    return sorted(out, key=lambda r: r["lab"])


def fetch_models(db: Db) -> list[dict]:
    rows, off = [], 0
    while True:
        page = (db.table("fct_capability_index").select("organization,display_name,release_date,eci")
                .order("release_date").range(off, off + 999).execute().data or [])
        rows += page
        if len(page) < 1000:
            break
        off += 1000
    return rows


def run(db: Db | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    db = db or Db()
    run_id = db.start_run(RUN_LABEL, METHOD_VERSION)
    try:
        models = fetch_models(db)
        rows = build_rows(models)
        for r in rows:
            r["run_id"] = run_id
        if rows:
            db.upsert("fct_metric_values", rows, on_conflict="metric_id,period_start,region")
        stats = {"seen": len(models), "new": len(rows)}
        db.finish_run(run_id, "ok" if rows else "failed", stats,
                      None if rows else "Немає моделей з оцінкою ECI")
        log.info(f"Записано {len(rows)} значень з {len(models)} моделей")
        return 0 if rows else 1
    except Exception as e:
        log.exception("Розрахунок темпу рекордів упав")
        db.finish_run(run_id, "failed", {}, f"{type(e).__name__}: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(run())
