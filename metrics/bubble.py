"""
metrics/bubble.py
Індекс крихкості інвестиційної бульбашки ШІ, версія v2 -> fct_metric_values (щодня, region='US').

Складники (бал 0-100 кожен, більше = напруженіше):
  bubble_score_credit   fred_baa10y                           вищий спред = кредитори нервують
  bubble_score_hy       fred_hy_oas                           вищий спред = апетит до ризику падає
  bubble_score_rate10y  fred_ust10y                           дорожчі довгі гроші
  bubble_score_policy   fred_fed_funds                        дорожчі короткі гроші
  bubble_score_devjobs  indeed_softdev / indeed_total (US)    розробників шукають менше, ніж ринок загалом
  bubble_score_capex    bubble_capex_ocf                      капвидатки випереджають заробіток (з v1)
      bubble_capex_ocf = сума капвидаток / сума операційного грошового потоку MSFT, GOOGL, META, AMZN
      за 4 квартали, лише зі звітів SEC, поданих до цієї дати (грошові капвидатки, без фінансового лізингу).
      Бал з'являється з жовтня 2021, тож перші роки його історія дуже коротка.
Зведений:
  bubble_fragility      середнє наявних балів (рівні ваги), якщо балів >= MIN_COMPONENTS

Бал = процентиль сьогоднішнього значення серед УСІХ попередніх значень цього ряду
(розширюване вікно, від початку історії до цього дня). Тож для кожного дня в минулому
бал рахується лише з того, що було відомо на той день - без «знання майбутнього».
Це дозволяє чесно подивитися, чи піднімався б індекс перед корекцією 2022 року.

Чесність:
  * бал з'являється лише після MIN_HISTORY днів історії ряду;
  * пропуски (вихідні, запізнення Indeed) заповнюються останнім значенням не довше MAX_FFILL_DAYS
    (Indeed - не довше SLOW_FFILL_DAYS, на сторінці видно дату його останніх даних);
  * спреди ICE і Moody's на табло показуються лише як бали, не сирими значеннями (ліцензії);
  * v0: ваги й склад - перша версія, не перевірені; змінюйте METHOD_VERSION при будь-якій зміні.

Запуск: python -m metrics.bubble   (після collectors.fred_series)
"""

from __future__ import annotations

import sys
import logging

import pandas as pd

from core.db import Db
from metrics.funding_ladder import ttm_asof, _load

log = logging.getLogger("radar.metrics.bubble")

RUN_LABEL = "metrics_bubble"
METHOD_VERSION = "v2"
REGION = "US"
MIN_HISTORY = 250          # ~рік робочих днів
MAX_FFILL_DAYS = 14
# Indeed виходить із запізненням у кілька тижнів: інакше складник випадає й індекс стрибає без змін на ринку (v2)
SLOW_FFILL_DAYS = {"indeed_softdev_postings": 35, "indeed_total_postings": 35}
MIN_COMPONENTS = 2
REWRITE_DAYS = 60          # після першого повного запису щодня переписуються лише останні 60 днів

# id балу -> (вхідні ряди, напрям: +1 більше = напруженіше, -1 менше = напруженіше)
COMPONENTS = {
    "bubble_score_credit": (("fred_baa10y",), +1),
    "bubble_score_hy": (("fred_hy_oas",), +1),
    "bubble_score_rate10y": (("fred_ust10y",), +1),
    "bubble_score_policy": (("fred_fed_funds",), +1),
    "bubble_score_devjobs": (("indeed_softdev_postings", "indeed_total_postings"), -1),   # відношення
    "bubble_score_capex": (("bubble_capex_ocf",), +1),
}
INPUTS = sorted({m for ins, _ in COMPONENTS.values() for m in ins})

CAPEX_METRIC = "bubble_capex_ocf"          # рахується тут зі звітів SEC, а не збирається
BUYERS = ("MSFT", "GOOGL", "META", "AMZN")  # найбільші покупці обчислень
MAX_REPORT_AGE_DAYS = 200                   # якщо звіт компанії старіший, ряд обривається


def capex_ocf_series(fin: pd.DataFrame, today) -> pd.Series:
    """Чиста функція: щоденне відношення капвидаток до грошового потоку, відоме на кожну дату.
    Значення є лише тоді, коли всі BUYERS мають 4 свіжі квартали."""
    if fin.empty:
        return pd.Series(dtype=float)
    fin = fin[fin["ticker"].isin(BUYERS) & fin["metric"].isin(["capex", "ocf"])]
    if fin.empty:
        return pd.Series(dtype=float)
    changes, values = sorted(set(fin["filed_date"])), {}
    for d in changes:                       # значення змінюється лише в дні подання звітів
        capex = ocf = 0.0
        for t in BUYERS:
            ttm = ttm_asof(fin, t, d)
            if ttm is None or not {"capex", "ocf"} <= ttm.values.keys():
                break
            if (d - pd.Timestamp(ttm.asof_period).date()).days > MAX_REPORT_AGE_DAYS:
                break
            capex += abs(ttm.values["capex"])
            ocf += ttm.values["ocf"]
        else:
            if ocf > 0:
                values[pd.Timestamp(d)] = round(capex / ocf, 4)
    if not values:
        return pd.Series(dtype=float)
    s = pd.Series(values)
    end = min(pd.Timestamp(today), s.index.max() + pd.Timedelta(days=MAX_REPORT_AGE_DAYS))
    return s.reindex(pd.date_range(s.index.min(), end, freq="D")).ffill()


def expanding_score(s: pd.Series, direction: int, min_history: int = MIN_HISTORY) -> pd.Series:
    """Частка попередніх і поточного значень, що НЕ більші (або не менші) за поточне, x100.
    Чиста функція; s - щоденний ряд без пропусків у межах власної історії."""
    s = s.dropna()
    vals = s.to_numpy()
    out = []
    for i, v in enumerate(vals):
        if i + 1 < min_history:
            out.append(float("nan"))
            continue
        hist = vals[: i + 1]
        share = (hist <= v).mean() if direction > 0 else (hist >= v).mean()
        out.append(round(100.0 * share, 2))
    return pd.Series(out, index=s.index)


def build_scores(raw: dict[str, pd.Series], min_history: int = MIN_HISTORY) -> pd.DataFrame:
    """raw: metric_id -> ряд значень з DatetimeIndex. Повертає DataFrame балів (стовпці = id балів
    і bubble_fragility) на щоденному календарі."""
    if not raw:
        return pd.DataFrame()
    start = min(s.index.min() for s in raw.values() if len(s))
    end = max(s.index.max() for s in raw.values() if len(s))
    cal = pd.date_range(start, end, freq="D")
    daily = {k: s.sort_index().reindex(cal).ffill(limit=SLOW_FFILL_DAYS.get(k, MAX_FFILL_DAYS)) for k, s in raw.items() if len(s)}

    scores = {}
    for sid, (inputs, direction) in COMPONENTS.items():
        if not all(i in daily for i in inputs):
            continue
        x = daily[inputs[0]] if len(inputs) == 1 else daily[inputs[0]] / daily[inputs[1]]
        first, last = x.first_valid_index(), x.last_valid_index()
        if first is None:
            continue
        x = x.loc[first:last]
        if x.isna().any():           # дірка довша за MAX_FFILL_DAYS - бал лише з безперервного хвоста
            x = x.loc[x[x.isna()].index.max() + pd.Timedelta(days=1):]
        scores[sid] = expanding_score(x, direction, min_history).reindex(cal)

    df = pd.DataFrame(scores, index=cal)
    if df.empty:
        return df
    n = df.notna().sum(axis=1)
    df["bubble_fragility"] = df.mean(axis=1, skipna=True).where(n >= MIN_COMPONENTS).round(2)
    df["_n"] = n
    return df.dropna(how="all", subset=[c for c in df.columns if c != "_n"])


def to_rows(df: pd.DataFrame, run_id) -> list[dict]:
    rows = []
    for d, rec in df.iterrows():
        day = d.date().isoformat()
        for col, v in rec.items():
            if col == "_n" or pd.isna(v):
                continue
            row = {"metric_id": col, "period_start": day, "period_end": day, "region": REGION,
                   "value": float(v), "is_estimate": False, "method_version": METHOD_VERSION, "run_id": run_id}
            if col == "bubble_fragility":
                row["numerator"] = int(rec["_n"])               # скільки складників у середньому
                row["denominator"] = len(COMPONENTS)
            rows.append(row)
    return rows


def load_inputs(db: Db) -> dict[str, pd.Series]:
    raw = {}
    for mid in INPUTS:
        data, offset = [], 0
        while True:     # PostgREST віддає до 1000 рядків за раз
            page = db.table("fct_metric_values").select("period_start,value").eq("metric_id", mid) \
                .eq("region", REGION).order("period_start").range(offset, offset + 999).execute().data or []
            data.extend(page)
            if len(page) < 1000:
                break
            offset += 1000
        if data:
            raw[mid] = pd.Series([float(r["value"]) for r in data],
                                 index=pd.to_datetime([r["period_start"] for r in data]))
    return raw


def load_capex(db: Db) -> pd.Series:
    fin = _load(db, "fct_lab_financials", "id,ticker,metric,period_type,period_end,value,filed_date")
    return capex_ocf_series(fin, pd.Timestamp.today().normalize())


def run(db: Db | None = None, raw: dict[str, pd.Series] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    db = db or Db()
    run_id = db.start_run(RUN_LABEL, METHOD_VERSION)
    try:
        if raw is None:
            raw = load_inputs(db)
            raw.pop(CAPEX_METRIC, None)      # завжди перераховується зі звітів
            capex = load_capex(db)
            if len(capex):
                raw[CAPEX_METRIC] = capex
        df = build_scores(raw)
        rows = to_rows(df, run_id)
        if CAPEX_METRIC in raw:
            rows += [{"metric_id": CAPEX_METRIC, "period_start": d.date().isoformat(), "period_end": d.date().isoformat(),
                      "region": REGION, "value": float(v), "is_estimate": False,
                      "method_version": METHOD_VERSION, "run_id": run_id} for d, v in raw[CAPEX_METRIC].items()]
        prev = db.select("fct_metric_values", "period_start,method_version", eq={"metric_id": "bubble_fragility", "region": REGION},
                         order="period_start", desc=True, limit=1)
        # нова версія методу - переписуємо всю лінію, щоб не змішувати v0 і v1
        if prev and prev[0].get("method_version") == METHOD_VERSION:   # історія вже записана: бали минулих днів не змінюються, оновлюємо хвіст
            cutoff = (pd.Timestamp(str(prev[0]["period_start"])[:10]) - pd.Timedelta(days=REWRITE_DAYS)).date().isoformat()
            rows = [r for r in rows if r["period_start"] >= cutoff]
        if rows:
            db.upsert("fct_metric_values", rows, on_conflict="metric_id,period_start,region")
        missing = [m for m in INPUTS if m not in raw]
        status = "ok" if rows and not missing else ("partial" if rows else "failed")
        err = (f"Немає вхідних рядів: {missing}" if missing else None) if rows else "Немає даних для балів"
        db.finish_run(run_id, status, {"seen": len(raw), "new": len(rows)}, err)
        last = df["bubble_fragility"].dropna() if "bubble_fragility" in df else pd.Series(dtype=float)
        log.info(f"Записано {len(rows)} значень; індекс крихкості на "
                 f"{last.index[-1].date() if len(last) else '—'} = {last.iloc[-1] if len(last) else '—'}")
        return 0 if rows else 1
    except Exception as e:
        log.exception("Розрахунок індексу крихкості впав")
        db.finish_run(run_id, "failed", {}, f"{type(e).__name__}: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(run())
