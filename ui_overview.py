"""
ui_overview.py
Два зведені графіки головної сторінки (app.py):

1) «У скільки разів більше, ніж у грудні 2023» - одна логарифмічна вісь разів:
   - автономність моделі-лідера: METR T50 (autonomy_t50_frontier); після останнього виміру -
     виміри METR об'єднаного набору (T50_combined) окремою лінією, не з'єднаною зі старою;
     якщо їх немає - оцінка за Epoch ECI (log10(1 + T50 хв) = a + b * ECI, з 2024-01), пунктир;
   - фахівці ШІ: частка вакансій зі згадкою ШІ, Indeed AI Tracker, усі країни трекера одною лінією -
     середнє геометричне зростання країн, рівна вага (indeed_ai_share, metrics/people.py);
   - гроші: квартальні капвитрати Amazon, Alphabet, Meta, Microsoft (SEC EDGAR), простір під
     лінією залито за джерелами: власний заробіток / борг / продаж акцій (частки надходжень
     кварталу, застосовані до капвитрат - компанії не розкривають, з чого оплачено будівництво).
   - обчислення на навчання: рекорди Epoch AI (train_compute_x_gpt2), перераховані від грудня 2023.
2) «На що спрямовані дослідження ШІ: на зростання автономності чи на людський нагляд» -
   щоквартально два стовпчики (arxiv_group_autonomy, arxiv_group_oversight); усередині - напрями
   (arxiv_share_*), поділені пропорційно, бо одна стаття може стосуватися кількох напрямів.
   Назви - з Регламенту ЄС про ШІ 2024/1689 (ст. 3(1), 14, 15).

Лише читання з бази; розрахунки рядів - у збирачах.
"""

from __future__ import annotations

import math
import re

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from collectors.arxiv_counts import DIRECTIONS, GROUPS
from metrics.people import people_growth
from metrics.people_hour import line as people_hour_line

from metrics.freshness import as_of_note

BASE_MONTH = pd.Timestamp("2023-12-01")
BASE_QUARTER_END = pd.Timestamp("2023-12-31")
HYPERSCALERS = ("AMZN", "GOOGL", "META", "MSFT")
FIT_FROM = pd.Timestamp("2024-01-01")
# дві моделі вважаються "нарівні", якщо T50 другої не менший за цю частку T50 першої (наша умовність)
TIE_SHARE = 0.9
# Стільки балів Epoch ECI відповідає подвоєнню T50 (METR): підгонка 24.12.2026 на 32 моделях
# з обома оцінками (R² 0,98; типове відхилення в 1,3 раза). Потрібно лише для моделей без вимірів METR.
ECI_PER_DOUBLING = 4.9                                  # запасне значення, якщо пар для підгонки замало
METR_COMBINED_AS_OF = "2026-11-20"     # дата звіту METR, з якого вручну внесено T50_combined (sql/032)
METR_RELIABLE_H = 16                                    # довші виміри METR називає ненадійними
FIT_MIN_PAIRS = 8
# Запасне джерело (Artificial Analysis) вмикається, коли найновіша модель в Epoch ECI на стільки днів
# старша за найновішу в AA; коефіцієнт AA -> ECI рахується щоразу з моделей, які є в обох (не менше AA_MIN_PAIRS).
ECI_STALE_DAYS = 90
AA_MIN_PAIRS = 8

C_AUTONOMY = "#7F77DD"
C_ESTIMATE = "#B3ADEB"
C_PEOPLE = "#1D9E75"
C_MONEY = "#854F0B"
C_COMPUTE = "#2563EB"
C_OWN, C_DEBT, C_EQUITY = "#B4B2A9", "#EF9F27", "#D85A30"

DIR_COLORS = {
    "agents": "#993C1D", "self_improvement": "#D4537E", "robots": "#EF9F27", "reasoning": "#B4B2A9",
    "ai_science": "#7F77DD",
    # нагляд: сині й бірюзові, що різняться світлотою, щоб не зливатися
    "oversight": "#1D9E75", "understanding": "#185FA5", "robustness": "#0C447C", "undesired": "#85B7EB",
    "risk": "#B5D4F4", "stop_resistance": "#04342C",
}


def _t(is_en: bool, en: str, ua: str) -> str:
    return en if is_en else ua


def show_chart(fig, **kwargs) -> None:
    """Графік без наближення пальцем: на телефоні провід по графіку інакше масштабує його."""
    fig.update_layout(dragmode=False)
    fig.update_xaxes(fixedrange=True)
    fig.update_yaxes(fixedrange=True)
    config = {"displayModeBar": False, "scrollZoom": False, **kwargs.pop("config", {})}
    kwargs.setdefault("use_container_width", True)
    kwargs.setdefault("theme", None)
    st.plotly_chart(fig, config=config, **kwargs)


def _fetch(sb, metric_id: str, region: str | None = "GLOBAL", cols: str = "period_start,value") -> pd.DataFrame:
    rows, off = [], 0
    while True:
        q = sb.table("fct_metric_values").select(cols).eq("metric_id", metric_id)
        if region:
            q = q.eq("region", region)
        page = q.order("period_start").range(off, off + 999).execute().data or []
        rows += page
        if len(page) < 1000:
            break
        off += 1000
    df = pd.DataFrame(rows)
    if not df.empty:
        df["period_start"] = pd.to_datetime(df["period_start"])
        for c in ("value", "numerator", "denominator"):
            if c in df.columns:
                df[c] = pd.to_numeric(df[c], errors="coerce")
    return df


# ---------------------------------------------------------------- дані головного графіка

def load_people_monthly(sb) -> pd.DataFrame:
    """Місячна частка вакансій зі згадкою ШІ за країнами: region, month, value.
    Основне джерело - представлення sql/028 (усі країни трекера); без нього - лише США, як раніше."""
    try:
        rows, off = [], 0
        while True:
            page = (sb.table("v_indeed_ai_share_monthly").select("region,month,value")
                    .gte("month", (BASE_MONTH - pd.DateOffset(months=1)).strftime("%Y-%m-%d"))
                    .order("region").order("month").range(off, off + 999).execute().data or [])
            rows += page
            if len(page) < 1000:
                break
            off += 1000
        df = pd.DataFrame(rows)
        if not df.empty:
            df["month"] = pd.to_datetime(df["month"])
            df["value"] = pd.to_numeric(df["value"], errors="coerce")
            return df
    except Exception:
        pass
    us = _fetch(sb, "indeed_ai_share", "US")
    if us.empty:
        return pd.DataFrame(columns=["region", "month", "value"])
    us = us.assign(month=us["period_start"].dt.to_period("M").dt.to_timestamp())
    return us.groupby("month", as_index=False)["value"].mean().assign(region="US")


CN_LAB_NAMES = {"deepseek": "DeepSeek", "moonshot": "Moonshot", "minimax": "MiniMax", "zhipu": "Zhipu"}   # як у collectors/cn_lab_jobs.py


def load_cn_labs(sb) -> dict:
    """Останній знімок відкритих вакансій китайських лабораторій (collectors/cn_lab_jobs.py):
    {"day": дата, "labs": {назва: кількість}}; лише лабораторії з даними за останню дату."""
    try:
        rows = (sb.table("fct_metric_values").select("metric_id,period_start,value")
                .like("metric_id", "cn_lab_jobs_%").eq("region", "CN")
                .order("period_start", desc=True).limit(30).execute().data or [])
    except Exception:
        rows = []
    if not rows:
        return {"day": None, "labs": {}}
    day = rows[0]["period_start"]
    labs = {}
    for r in rows:
        if r["period_start"] == day and r.get("value") is not None:
            key = r["metric_id"].removeprefix("cn_lab_jobs_")
            labs[CN_LAB_NAMES.get(key, key.title())] = int(float(r["value"]))
    return {"day": pd.Timestamp(day), "labs": labs}


def compute_growth(rows: pd.DataFrame | None, today: pd.Timestamp) -> pd.Series:
    """Рекорди обчислень на навчання (train_compute_x_gpt2) у разах від рекорду, чинного в базовому місяці.
    Перша точка - базовий місяць (×1); остання - сьогодні з чинним рекордом. Порожньо без бази."""
    if rows is None or rows.empty:
        return pd.Series(dtype=float)
    s = rows.set_index("period_start")["value"].dropna().sort_index()
    before = s[s.index < BASE_MONTH + pd.DateOffset(months=1)]
    if before.empty:
        return pd.Series(dtype=float)
    after = s[s.index >= BASE_MONTH + pd.DateOffset(months=1)] / before.iloc[-1]
    out = pd.concat([pd.Series([1.0], index=[BASE_MONTH]), after])
    if today > out.index[-1]:
        out.loc[today] = out.iloc[-1]
    return out


@st.cache_data(ttl=600, show_spinner=False)
def load_growth(_sb) -> tuple[dict | None, str | None]:
    try:
        t50 = _fetch(_sb, "autonomy_t50_frontier")
        eci = pd.DataFrame(_sb.table("fct_capability_index").select("release_date,eci,display_name,ci_low,ci_high").execute().data)
        ai = load_people_monthly(_sb)
        fin = pd.DataFrame(_sb.table("fct_lab_financials")
                           .select("ticker,metric,period_end,value,filed_date")
                           .eq("period_type", "quarter").in_("ticker", list(HYPERSCALERS))
                           .in_("metric", ["capex", "ocf", "debt_issued", "debt_repaid", "equity_issued"])
                           .gte("period_end", "2023-10-01").execute().data)
        combined = pd.DataFrame(_sb.table("fct_autonomy_horizons")
                                .select("model_name,release_date,value_hours,ci_low,ci_high")
                                .eq("source", "METR").eq("metric", "T50_combined")
                                .eq("is_synthetic", False).execute().data)
        try:                                             # запасне джерело: таблиці може ще не бути
            aa = pd.DataFrame(_sb.table("fct_aa_index")
                              .select("model_name,release_date,intelligence,index_version").execute().data)
        except Exception:
            aa = pd.DataFrame()
        try:                                             # лінія обчислень - не обов'язкова для графіка
            compute = _fetch(_sb, "train_compute_x_gpt2", None)
        except Exception:
            compute = pd.DataFrame()
        return {"t50": t50, "eci": eci, "ai": ai, "fin": fin, "combined": combined, "aa": aa, "compute": compute,
                "cn_labs": load_cn_labs(_sb)}, None
    except Exception as ex:
        return None, str(ex)[:300]


def autonomy_series(t50: pd.DataFrame, eci: pd.DataFrame) -> dict:
    """Помісячні години T50: виміряні й оцінка за ECI після останнього виміру."""
    t = t50.assign(m=t50["period_start"].dt.to_period("M").dt.to_timestamp())[["m", "value"]] \
           .groupby("m")["value"].max()
    eci = eci.dropna().copy()
    eci["release_date"] = pd.to_datetime(eci["release_date"])
    eci["eci"] = pd.to_numeric(eci["eci"], errors="coerce")
    months = pd.date_range(BASE_MONTH, pd.Timestamp.today().normalize().replace(day=1), freq="MS")
    frontier = pd.Series({m: eci.loc[eci["release_date"] < m + pd.offsets.MonthBegin(1), "eci"].max()
                          for m in pd.date_range("2023-01-01", months[-1], freq="MS")})
    fit = pd.DataFrame({"y": np.log10(1 + 60 * t), "x": frontier}).dropna()
    fit = fit[fit.index >= FIT_FROM]
    b, a = np.polyfit(fit["x"], fit["y"], 1)
    resid = fit["y"] - (a + b * fit["x"])
    se = float(np.sqrt((resid ** 2).sum() / max(1, len(fit) - 2)))
    r2 = float(1 - (resid ** 2).sum() / ((fit["y"] - fit["y"].mean()) ** 2).sum())
    last_measured = t.index.max()
    hours = lambda lg: (10 ** lg - 1) / 60
    est = {m: (hours(a + b * frontier[m]), hours(a + b * frontier[m] - 2 * se), hours(a + b * frontier[m] + 2 * se))
           for m in months if m > last_measured and not math.isnan(frontier.get(m, float("nan")))}
    return {"history": history_points(t), "measured": t[t.index >= BASE_MONTH], "estimate": est, "base": float(t.get(BASE_MONTH, np.nan)),
            "a": a, "b": b, "se": se, "r2": r2, "n": len(fit), "last_measured": last_measured}


def combined_frontier(rows: pd.DataFrame, after: pd.Timestamp) -> pd.DataFrame:
    """Помісячний лідер за вимірами METR об'єднаного набору: найбільший T50 серед моделей,
    випущених до кінця місяця. Лише місяці після `after` (останнього виміру старого набору)
    і не далі місяця останньої виміряної моделі - нічого не продовжується і не оцінюється."""
    cols = ["model_name", "value_hours", "ci_low", "ci_high"]
    if rows is None or rows.empty:
        return pd.DataFrame(columns=cols)
    r = rows.copy()
    r["release_date"] = pd.to_datetime(r["release_date"])
    for c in ("value_hours", "ci_low", "ci_high"):
        r[c] = pd.to_numeric(r[c], errors="coerce")
    r = r.dropna(subset=["release_date", "value_hours"])
    if r.empty:
        return pd.DataFrame(columns=cols)
    out = {}
    last = r["release_date"].max().to_period("M").to_timestamp()
    for m in pd.date_range(after + pd.offsets.MonthBegin(1), last, freq="MS"):
        known = r[r["release_date"] < m + pd.offsets.MonthBegin(1)]
        if not known.empty:
            out[m] = known.loc[known["value_hours"].idxmax(), cols]
    return pd.DataFrame.from_dict(out, orient="index", columns=cols)


def history_points(t: pd.Series) -> pd.Series:
    """Виміри до базового місяця: лише місяці, коли лідер змінився (ряд у базі повторює значення щомісяця,
    і суцільна "поличка" 2019-2023 показувала б виміри, яких не було)."""
    before = t[t.index < BASE_MONTH].sort_index()
    return before[before.ne(before.shift())]


def duration_text(hours: float, is_en: bool) -> str:
    if hours * 3600 < 60:
        return f"{hours * 3600:.0f} " + _t(is_en, "s", "с")
    if hours < 1:
        return f"{hours * 60:.0f} " + _t(is_en, "min", "хв")
    return f"{hours:.1f} " + _t(is_en, "h", "год")


def gpt2_series(aut: dict, new_set: pd.DataFrame) -> tuple[pd.Series, pd.Series, float]:
    """"Скільки GPT-2" вміщує лідер: T50 лідера / T50 першого виміру (GPT-2).
    Повертає (основна лінія, оновлений тест METR, години GPT-2)."""
    old = pd.concat([aut["history"], aut["measured"]]).sort_index()
    if old.empty:
        return pd.Series(dtype=float), pd.Series(dtype=float), float("nan")
    unit = float(old.iloc[0])
    new = new_set["value_hours"] / unit if not new_set.empty else pd.Series(dtype=float)
    return old / unit, new, unit


def count_text(n: float) -> str:
    """44744 -> "45 000": дві значущі цифри, бо точнішого виміри не дають."""
    if n >= 100:
        n = round(n, 1 - int(math.floor(math.log10(n))))
    return f"{n:,.0f}".replace(",", " ")


def model_key(name: str) -> str:
    """Назва моделі без рівня зусиль: "Claude Opus 5.6 (max)" і "claude opus 5.6" - одна модель."""
    n = re.sub(r"\([^)]*\)", "", str(name).lower())
    n = re.sub(r"\b(max|xhigh|high|medium|low)\b", "", n)
    return re.sub(r"[^a-z0-9.]+", "", n)


def aa_pairs(eci: pd.DataFrame, aa: pd.DataFrame | None):
    """Зіставляє AA з ECI за назвою (лише найновіша версія індексу).
    Повертає (AA, ECI, пари, нахил, зсув) або None, якщо пар замало для перерахунку."""
    if aa is None or aa.empty or eci.empty:
        return None
    a = aa.copy()
    a["release_date"] = pd.to_datetime(a["release_date"])
    a["intelligence"] = pd.to_numeric(a["intelligence"], errors="coerce")
    a = a.dropna(subset=["release_date", "intelligence", "model_name"])
    e = eci.copy()
    e["release_date"] = pd.to_datetime(e["release_date"])
    e["eci"] = pd.to_numeric(e["eci"], errors="coerce")
    e = e.dropna(subset=["release_date", "eci", "display_name"])
    if a.empty or e.empty:
        return None
    version = a.loc[a["release_date"].idxmax(), "index_version"]
    a = a[a["index_version"].fillna("") == ("" if pd.isna(version) else version)]
    a = a.assign(k=a["model_name"].map(model_key)).sort_values("intelligence").drop_duplicates("k", keep="last")
    pairs = a.merge(e.assign(k=e["display_name"].map(model_key)).sort_values("eci")
                    .drop_duplicates("k", keep="last")[["k", "eci"]], on="k")
    if len(pairs) < AA_MIN_PAIRS or pairs["intelligence"].nunique() < 2:
        return None
    slope, start = np.polyfit(pairs["intelligence"].astype(float), pairs["eci"].astype(float), 1)
    return (a, e, pairs, slope, start) if slope > 0 else None


def with_aa_correction(eci: pd.DataFrame, aa: pd.DataFrame | None) -> tuple[pd.DataFrame, int]:
    """Для моделей, які оцінили обидва, бал - середнє Epoch ECI та балу AA, переведеного в ECI.
    Повертає (таблиця ECI, скільки моделей скориговано)."""
    found = aa_pairs(eci, aa)
    if found is None:
        return eci, 0
    a, _, _, slope, start = found
    second = dict(zip(a["k"], start + slope * a["intelligence"]))
    out = eci.copy()
    other = out["display_name"].map(lambda n: second.get(model_key(n)) if pd.notna(n) else None)
    own = pd.to_numeric(out["eci"], errors="coerce")
    both = other.notna() & own.notna()
    out["eci"] = own.where(~both, (own + pd.to_numeric(other, errors="coerce")) / 2)
    return out, int(both.sum())


def eci_per_doubling(measured: pd.DataFrame | None, eci: pd.DataFrame) -> tuple[float, int]:
    """Скільки балів ECI відповідає подвоєнню T50: підгонка на моделях, які мають і вимір METR
    (не довший за METR_RELIABLE_H), і ECI. Повертає (бали, кількість пар); 0 пар - взято запасне значення."""
    if measured is None or measured.empty or eci.empty:
        return ECI_PER_DOUBLING, 0
    m = measured.assign(k=measured["model_name"].map(model_key),
                        h=pd.to_numeric(measured["value_hours"], errors="coerce"))
    m = m[(m["h"] > 0) & (m["h"] <= METR_RELIABLE_H)].drop_duplicates("k")
    e = eci.dropna(subset=["display_name"])
    e = e.assign(k=e["display_name"].map(model_key), x=pd.to_numeric(e["eci"], errors="coerce"))
    p = m.merge(e.dropna(subset=["x"]).sort_values("x").drop_duplicates("k", keep="last")[["k", "x"]], on="k")
    if len(p) < FIT_MIN_PAIRS or p["x"].nunique() < 2:
        return ECI_PER_DOUBLING, 0
    y = np.log2(p["h"].astype(float))
    slope, start = np.polyfit(p["x"].astype(float), y, 1)
    r2 = 1 - ((y - start - slope * p["x"]) ** 2).sum() / ((y - y.mean()) ** 2).sum()
    if slope <= 0 or r2 < 0.9 or not 3 <= 1 / slope <= 10:     # підгонці, що розсипалась, не віримо
        return ECI_PER_DOUBLING, 0
    return float(1 / slope), len(p)


def with_backup(eci: pd.DataFrame, aa: pd.DataFrame | None) -> tuple[pd.DataFrame, dict | None]:
    """Якщо Epoch ECI перестав оновлюватись, додає новіші моделі з Artificial Analysis, перераховані в ECI.
    Повертає (таблиця ECI, відомості про перерахунок або None, якщо запасне джерело не потрібне)."""
    found = aa_pairs(eci, aa)
    if found is None:
        return eci, None
    a, e, pairs, slope, start = found
    if (a["release_date"].max() - e["release_date"].max()).days <= ECI_STALE_DAYS:
        return eci, None
    later = a[a["release_date"] > e["release_date"].max()]
    add = pd.DataFrame({"display_name": later["model_name"], "release_date": later["release_date"],
                        "eci": start + slope * later["intelligence"]})
    info = {"since": e["release_date"].max(), "pairs": len(pairs), "names": set(later["model_name"])}
    return pd.concat([e, add], ignore_index=True), info


def trend_series(aut: dict, new_set: pd.DataFrame, measured: pd.DataFrame, eci: pd.DataFrame,
                 today: pd.Timestamp, per_doubling: float = ECI_PER_DOUBLING) -> tuple[pd.DataFrame, float]:
    """Одна лінія тенденції "скільки GPT-2": виміри METR, а після останнього виміру - перерахунок з ECI.
    Лідер не стає слабшим, тому береться найбільше значення на кожну дату.
    Повертає (таблиця з колонками units, estimate, name; години GPT-2)."""
    old, new, unit = gpt2_series(aut, new_set)
    pts = pd.concat([old, new[~new.index.isin(old.index)]]).sort_index()
    if pts.empty:
        return pd.DataFrame(columns=["units", "estimate", "name"]), unit
    out = pd.DataFrame({"units": pts, "estimate": False, "name": ""})
    tail = []
    lead = metr_leaders(measured)
    if not lead.empty:
        e = eci.copy()
        e["release_date"] = pd.to_datetime(e["release_date"])
        e["eci"] = pd.to_numeric(e["eci"], errors="coerce")
        e = e.dropna(subset=["release_date", "eci", "display_name"])
        anchor = e.loc[e["display_name"] == lead["model_name"].iloc[0], "eci"]
        if not anchor.empty:
            hours, best = float(lead["value_hours"].iloc[0]), float(anchor.max())
            since = pd.to_datetime(measured["release_date"]).max()
            later = e[(e["release_date"] > since) & (e["release_date"] <= today)].sort_values("release_date")
            base = best
            for _, r in later.iterrows():
                if r["eci"] > best:
                    best = float(r["eci"])
                    tail.append((r["release_date"], hours * 2 ** ((best - base) / per_doubling) / unit,
                                 True, r["display_name"]))
    if tail:
        t = pd.DataFrame(tail, columns=["date", "units", "estimate", "name"])
        t = t.drop_duplicates("date", keep="last").set_index("date")
        out = pd.concat([out, t[t.index > out.index.max()]])
    out["units"] = out["units"].astype(float).cummax()
    return out, unit


def estimated_trend(aut: dict, new_set: pd.DataFrame, data: dict, today: pd.Timestamp):
    """Тенденція з оцінкою за ECI, однакова для обох виглядів графіка.
    Повертає (таблиця trend_series, години GPT-2, балів ECI на подвоєння, пар, скориговано AA, запасне джерело)."""
    adjusted, corrected = with_aa_correction(data["eci"], data.get("aa"))
    per_doubling, pairs = eci_per_doubling(data.get("combined"), adjusted)
    filled, backup = with_backup(data["eci"], data.get("aa"))
    if backup:                                  # нові моделі з AA додаються до скоригованих балів
        adjusted = pd.concat([adjusted, filled[filled["display_name"].isin(backup["names"])]],
                             ignore_index=True)
    trend, unit = trend_series(aut, new_set, data.get("combined"), adjusted, today, per_doubling)
    return trend, unit, per_doubling, pairs, corrected, backup


def eci_tail(trend: pd.DataFrame, unit: float) -> pd.DataFrame:
    """Лише оцінена частина тенденції (після останнього виміру METR) у годинах: колонки hours, name."""
    if trend.empty:
        return pd.DataFrame(columns=["hours", "name"])
    t = trend[trend["estimate"].astype(bool)]
    return pd.DataFrame({"hours": t["units"] * unit, "name": t["name"]}, index=t.index)


def simple_figure(trend: pd.DataFrame, unit: float, is_en: bool) -> go.Figure:
    """Головний вигляд: одна суцільна лінія - у скільки разів більше завдання, ніж у GPT-2."""
    fig = go.Figure()
    if not trend.empty:
        hover = [f"{count_text(v)} × GPT-2 · " +
                 (_t(is_en, "estimate from test scores: ", "оцінка за балами тестів: ") + short_name(n) if est
                  else duration_text(v * unit, is_en) + " (METR)")
                 for v, est, n in zip(trend["units"], trend["estimate"], trend["name"])]
        fig.add_trace(go.Scatter(x=trend.index, y=trend["units"], mode="lines", showlegend=False,
                                 line=dict(color=C_AUTONOMY, width=3), text=hover,
                                 hovertemplate="%{x|%m.%Y}: %{text}<extra></extra>"))
        end = trend.iloc[-1]
        fig.add_trace(go.Scatter(x=[trend.index[-1]], y=[end["units"]], mode="markers", showlegend=False,
                                 marker=dict(size=9, color=C_AUTONOMY), hoverinfo="skip"))
        fig.add_annotation(x=trend.index[0], y=0, text="<b>GPT-2 = 1</b>", showarrow=False, yshift=-1, xshift=44)
        text = f"<b>≈ {count_text(end['units'])} × GPT-2</b><br>"
        text += (short_name(end["name"]) + _t(is_en, " (estimate)", " (оцінка)")) if end["estimate"] \
            else f"{trend.index[-1]:%m.%Y}"
        fig.add_annotation(x=trend.index[-1], y=math.log10(end["units"]), text=text, showarrow=True, arrowhead=0,
                           arrowwidth=1, arrowcolor=C_AUTONOMY, ax=-48, ay=0, xanchor="right", align="right",
                           font=dict(size=12, color="#0f172a"), bgcolor="rgba(255,255,255,0.9)")
    ticks = [1, 10, 100, 1000, 10000, 100000]
    start = trend.index[0] if not trend.empty else BASE_MONTH
    top = math.log10(trend["units"].iloc[-1]) if not trend.empty else 5
    fig.update_layout(height=400, paper_bgcolor="#ffffff", plot_bgcolor="#ffffff", hovermode="closest",
                      margin=dict(l=74, r=22, t=8, b=30),            # r - щоб не обрізався підпис року
                      font=dict(family="-apple-system, BlinkMacSystemFont, Segoe UI", color="#0f172a", size=11),
                      yaxis=dict(type="log", gridcolor="#f1f5f9", automargin=False,
                                 range=[-0.15, max(5.6, top + 0.4)],
                                 tickvals=ticks, ticktext=["×" + count_text(v) for v in ticks],
                                 title=dict(text=_t(is_en, "times more than GPT-2", "у скільки разів більше за GPT-2"),
                                            standoff=0, font=dict(size=12))),
                      xaxis=dict(gridcolor="#f8fafc", dtick="M12", tickformat="%Y",
                                 range=[start - pd.DateOffset(months=3),
                                        pd.Timestamp.today().normalize() + pd.DateOffset(months=3)]))
    return fig


def short_name(name: str) -> str:
    """"Claude Opus 5.5" -> "Opus 5.5", "GPT-6 Astra" -> "Astra"; "GPT-5.5" лишається як є."""
    return re.sub(r"^(Claude|GPT-[\d.]+)\s+", "", str(name).strip())


def metr_leaders(rows: pd.DataFrame) -> pd.DataFrame:
    """Лідер за останніми вимірами METR об'єднаного набору і, якщо є, друга модель "нарівні" з ним."""
    cols = ["model_name", "release_date", "value_hours", "ci_low", "ci_high"]
    if rows is None or rows.empty:
        return pd.DataFrame(columns=cols)
    r = rows.copy()
    r["release_date"] = pd.to_datetime(r["release_date"])
    for c in ("value_hours", "ci_low", "ci_high"):
        r[c] = pd.to_numeric(r[c], errors="coerce")
    r = r.dropna(subset=["release_date", "value_hours"]).sort_values("value_hours", ascending=False)
    if r.empty:
        return pd.DataFrame(columns=cols)
    return r[r["value_hours"] >= TIE_SHARE * r["value_hours"].iloc[0]].head(2)[cols]


def leader_label(leaders: pd.DataFrame, is_en: bool) -> str:
    if leaders.empty:
        return ""
    names = " ≈ ".join(short_name(n) for n in leaders["model_name"])
    return f"{names} · ~{leaders['value_hours'].iloc[0]:.0f} " + _t(is_en, "h", "год")


def chart_label(leaders: pd.DataFrame, top: dict | None, measured_at: pd.Timestamp, is_en: bool) -> str:
    """Підпис біля останньої точки METR. Лідер за ECI - перший рядок; якщо METR його ще не виміряв,
    нижче окремо, з місяцем, - останній виміряний результат."""
    measured = leader_label(leaders, is_en)
    if not top or top["name"] in set(leaders["model_name"]):
        return f"<b>{measured}</b>" if measured else ""
    head = (f"<b>" + _t(is_en, "Leader now: ", "Зараз лідер: ") + f"{short_name(top['name'])}</b> "
            + _t(is_en, "(no hours yet)", "(годин ще нема)"))
    return head + (f"<br>{measured_at:%m.%Y}: {measured}" if measured else "")


def eci_top(eci: pd.DataFrame, today: pd.Timestamp) -> dict | None:
    """Найсильніша за Epoch ECI модель з випущених на сьогодні."""
    e = eci.copy()
    e["release_date"] = pd.to_datetime(e["release_date"])
    e["eci"] = pd.to_numeric(e["eci"], errors="coerce")
    e = e.dropna(subset=["release_date", "eci", "display_name"])
    e = e[e["release_date"] <= today]
    if e.empty:
        return None
    top = e.loc[e["eci"].idxmax()]
    return {"name": top["display_name"], "eci": float(top["eci"]), "date": top["release_date"]}


def how_counted(leaders: pd.DataFrame, measured_to: pd.Timestamp, top: dict | None, is_en: bool,
                tie_note: bool = True) -> str:
    """Текст згортки "Як рахуємо"; усі числа й назви - з бази."""
    h = _t(is_en, "h", "год")
    lines = []
    if top:
        missing = top["name"] not in set(leaders["model_name"])
        lines += [_t(is_en,
                     f"**Leader now by Epoch ECI** (a composite score, not hours): {top['name']} ({top['eci']:.1f}, "
                     f"released {top['date']:%d.%m.%Y})" + ("; no METR hours yet." if missing else "."),
                     f"**Зараз лідер за Epoch ECI** (зведений бал, не години): {top['name']} ({top['eci']:.1f}, "
                     f"випуск {top['date']:%d.%m.%Y})" + ("; годин METR ще нема." if missing else ".")), ""]
    lines.append(_t(is_en, "**Longest tasks among models measured by METR (T50):**",
                    "**Найдовші завдання серед виміряних METR (T50):**"))
    for _, r in leaders.iterrows():
        line = f"- {r['model_name']}: {r['value_hours']:.1f} {h}"
        if pd.notna(r["ci_low"]) and pd.notna(r["ci_high"]):
            line += _t(is_en, ", 95% range ", ", межі 95%: ") + f"{r['ci_low']:.0f}–{r['ci_high']:.0f} {h}"
        lines.append(line)
    if tie_note:                                        # дві назви з ≈ є лише на детальному графіку
        lines.append("")
        lines.append(_t(is_en,
                        f"Two names with ≈ mean the second result is at least {TIE_SHARE:.0%} of the first "
                        f"(our convention): the difference is too small to call a single leader.",
                        f"Дві назви зі знаком ≈: другий результат не менший за {TIE_SHARE:.0%} першого (наша "
                        f"умовність), різниця замала, щоб називати одного лідера."))
    lines.append("")
    lines.append(_t(is_en,
                    f"**How fresh:** the newest model measured by METR was released on {measured_to:%d.%m.%Y}. "
                    f"METR does not measure every model, and does it irregularly.",
                    f"**Наскільки свіже:** найновіша виміряна METR модель вийшла {measured_to:%d.%m.%Y}. "
                    f"METR вимірює не всі моделі й нерегулярно."))
    return "\n".join(lines)


def money_quarters(fin: pd.DataFrame) -> pd.DataFrame:
    """Квартали з даними всіх чотирьох компаній: капвитрати і частки джерел надходжень."""
    f = fin.copy()
    f["period_end"] = pd.to_datetime(f["period_end"])
    f["value"] = pd.to_numeric(f["value"], errors="coerce")
    f = f.sort_values("filed_date").drop_duplicates(["ticker", "metric", "period_end"], keep="last")
    p = f.pivot_table(index=["period_end", "ticker"], columns="metric", values="value", aggfunc="last").fillna(0)
    p = p.reset_index()
    capex_n = p[p.get("capex", 0) > 0].groupby("period_end")["ticker"].nunique()
    full = capex_n[capex_n == len(HYPERSCALERS)].index
    p = p[p["period_end"].isin(full)]
    g = p.groupby("period_end").sum(numeric_only=True)
    for c in ("ocf", "debt_issued", "debt_repaid", "equity_issued"):
        if c not in g.columns:
            g[c] = 0.0
    g["debt_net"] = (g["debt_issued"] - g["debt_repaid"]).clip(lower=0)
    inflow = g["ocf"] + g["debt_net"] + g["equity_issued"]
    g["s_own"], g["s_debt"], g["s_eq"] = g["ocf"] / inflow, g["debt_net"] / inflow, g["equity_issued"] / inflow
    return g[g.index >= BASE_QUARTER_END]


def estimate_range(trend: pd.DataFrame, eci: pd.DataFrame,
                   per_doubling: float = ECI_PER_DOUBLING) -> tuple[str, float, float] | None:
    """Межі кінцевої оцінки "скільки GPT-2" за межами балу ECI моделі (похибка коефіцієнта не входить)."""
    if trend.empty or not trend["estimate"].iloc[-1] or not {"ci_low", "ci_high"} <= set(eci.columns):
        return None
    name, units = trend["name"].iloc[-1], float(trend["units"].iloc[-1])
    row = eci[eci["display_name"] == name]
    if row.empty:
        return None
    v, lo, hi = (pd.to_numeric(row[c], errors="coerce").iloc[0] for c in ("eci", "ci_low", "ci_high"))
    if pd.isna(v) or pd.isna(lo) or pd.isna(hi):
        return None
    return name, units * 2 ** ((lo - v) / per_doubling), units * 2 ** ((hi - v) / per_doubling)


def trend_note(is_en: bool, span: tuple[str, float, float] | None = None,
               per_doubling: float = ECI_PER_DOUBLING, pairs: int = 0, corrected: int = 0) -> str:
    """Пояснення лінії головного вигляду для згортки "Як рахуємо"."""
    value = f"{per_doubling:.1f}"
    basis_en = (f"recalculated now on {pairs} models with both a METR result (up to {METR_RELIABLE_H} h) and ECI"
                if pairs else "a fixed fallback: too few models to refit")
    basis_uk = (f"перераховано зараз за {pairs} моделями, які мають і вимір METR (до {METR_RELIABLE_H} год), і ECI"
                if pairs else "стале запасне значення: моделей для перерахунку замало")
    note = _t(is_en,
              f"**The main line.** Up to the last METR measurement it shows measured task length divided by "
              f"GPT-2's. Newer models have no METR result, so the line is continued from their Epoch ECI: "
              f"+{value} points is taken as a doubling ({basis_en}). This end is an estimate, good to an "
              f"order of size only.",
              f"**Головна лінія.** До останнього виміру METR це виміряна довжина завдання, поділена на "
              f"результат GPT-2. Новіші моделі METR не вимірювала, тому лінію продовжено за їхнім Epoch ECI: "
              f"+{value.replace('.', ',')} бала вважаємо подвоєнням ({basis_uk}). Цей кінець - оцінка, "
              f"і вірити їй можна лише щодо порядку величини.")
    if corrected:
        note += "\n\n" + _t(is_en,
                             f"**Second opinion.** For {corrected} models also rated by Artificial Analysis the "
                             f"score is the average of the two, with AA converted to the ECI scale.",
                             f"**Друга думка.** Для {corrected} моделей, які оцінила й Artificial Analysis, бал - "
                             f"середнє двох оцінок (бал AA переведено у шкалу ECI).")
    if span:
        name, lo, hi = span
        note += "\n\n" + _t(is_en,
                             f"{name}: estimate from the ECI score; possible range {count_text(lo)}–{count_text(hi)} "
                             f"× GPT-2 (score uncertainty only).",
                             f"{name}: оцінка за балом ECI; можливий діапазон {count_text(lo)}–{count_text(hi)} "
                             f"× GPT-2 (лише похибка самого балу).")
    return note


def aa_note(aa: pd.DataFrame | None, backup: dict | None, is_en: bool) -> str:
    """Посилання на Artificial Analysis (обов'язкове за умовами API) і чи увімкнено запасне джерело."""
    if aa is None or aa.empty:
        return ""
    link = "[Artificial Analysis](https://artificialanalysis.ai/)"
    if backup:
        return "\n\n" + _t(is_en,
                            f"**Backup source on:** Epoch ECI has no models after {backup['since']:%d.%m.%Y}; newer "
                            f"points come from {link}, converted on {backup['pairs']} models rated by both.",
                            f"**Увімкнено запасне джерело:** в Epoch ECI немає моделей після "
                            f"{backup['since']:%d.%m.%Y}; новіші точки взято з {link} і перераховано за "
                            f"{backup['pairs']} моделями, оціненими обома.")
    return "\n\n" + _t(is_en, f"**Backup source:** {link} (not used on the chart now).",
                        f"**Запасне джерело:** {link} (зараз на графіку не використовується).")


def render_how(data: dict, leaders: pd.DataFrame, top: dict | None, is_en: bool, note: str = "",
               tie_note: bool = True) -> None:
    if leaders.empty:
        return
    st.caption(as_of_note(_t(is_en, "METR hours for new models (entered by hand)",
                             "Години METR для нових моделей (внесені вручну)"), METR_COMBINED_AS_OF, is_en))
    with st.expander(_t(is_en, "How we count", "Як рахуємо")):
        measured_to = pd.to_datetime(data["combined"]["release_date"]).max()
        st.markdown((note + "\n\n" if note else "") + how_counted(leaders, measured_to, top, is_en, tie_note))


def render_growth(sb, is_en: bool) -> None:
    title_slot = st.empty()
    caption_slot = st.empty()
    data, err = load_growth(sb)
    if err or not data:
        st.caption(f"⚠️ {err}")
        return
    try:
        aut = autonomy_series(data["t50"], data["eci"])
        money = money_quarters(data["fin"])
        people = people_growth(data["ai"], BASE_MONTH)
        new_set = combined_frontier(data.get("combined"), aut["last_measured"])
        leaders = metr_leaders(data.get("combined"))
        top = eci_top(data["eci"], pd.Timestamp.today())
    except Exception as ex:
        st.caption(f"⚠️ {type(ex).__name__}: {str(ex)[:200]}")
        return

    chart_slot = st.container()                        # графік - над перемикачем
    detailed = st.toggle(_t(is_en, "More",
                            "Більше"), value=False, key="growth_detailed")
    title = (_t(is_en, "How fast it grows: autonomy, AI specialists, money and compute",
                "Як швидко зростає: автономність, фахівці ШІ, гроші й обчислення") if detailed else
             _t(is_en, "How modern AI abilities grew compared with GPT-2",
                "Зростання можливостей сучасного ШІ порівняно з GPT-2"))
    title_slot.markdown("<div style='font-weight:800; font-size:1.05rem; color:#0f172a; margin:6px 0 2px;'>"
                        + title + "</div>", unsafe_allow_html=True)
    if not detailed:
        caption_slot.caption(_t(is_en,
                                "How much longer the tasks done by AI are than the tasks of GPT-2 (2019). The newest part "
                                "is an estimate.",
                                "Наскільки довші завдання виконує ШІ, ніж GPT-2 (2019). Найсвіжіша частина - оцінка."))
        with chart_slot:
            trend, unit, per_doubling, pairs, corrected, backup = estimated_trend(
                aut, new_set, data, pd.Timestamp.today())
            show_chart(simple_figure(trend, unit, is_en))
        note = trend_note(is_en, estimate_range(trend, data["eci"], per_doubling), per_doubling, pairs, corrected)
        note += aa_note(data.get("aa"), backup, is_en)
        render_how(data, leaders, top, is_en, note, tie_note=False)
        return
    caption_slot.caption(_t(is_en, "Times more than in December 2023 · one scale for all four lines · hover or tap for details",
                            "У скільки разів більше, ніж у грудні 2023 · одна шкала для чотирьох ліній · наведіть або торкніться"))

    fig = go.Figure()
    # --- гроші: заливка за джерелами від ×1 до лінії капвитрат
    if not money.empty and BASE_QUARTER_END in money.index:
        base = money.loc[BASE_QUARTER_END, "capex"]
        mult = money["capex"] / base
        own = (mult * money["s_own"]).clip(lower=1)
        own_debt = (mult * (money["s_own"] + money["s_debt"])).clip(lower=1)
        x = money.index
        txt = [_t(is_en,
                  f"Q{d.quarter} {d.year}: ${c / 1e9:.0f}bn capex · own {so:.0%} · debt {sd:.0%} · equity {se_:.0%}",
                  f"{d.quarter} кв. {d.year}: ${c / 1e9:.0f} млрд · заробіток {so:.0%} · борг {sd:.0%} · акції {se_:.0%}")
               for d, c, so, sd, se_ in zip(x, money["capex"], money["s_own"], money["s_debt"], money["s_eq"])]
        fig.add_trace(go.Scatter(x=x, y=[1] * len(x), mode="lines", line=dict(width=0), hoverinfo="skip", showlegend=False))
        for y, col, name in ((own, C_OWN, _t(is_en, "own earnings", "власний заробіток")),
                             (own_debt, C_DEBT, _t(is_en, "debt", "борг")),
                             (mult, C_EQUITY, _t(is_en, "share sales", "продаж акцій"))):
            fig.add_trace(go.Scatter(x=x, y=y, mode="lines", line=dict(width=0), fill="tonexty", fillcolor=col,
                                     opacity=0.85, name=name, hoverinfo="skip", showlegend=False))
        fig.add_trace(go.Scatter(x=x, y=mult, mode="lines+markers", line=dict(color=C_MONEY, width=2),
                                 marker=dict(size=5), name=_t(is_en, "Money", "Гроші"), legendrank=4,
                                 text=txt, hovertemplate="%{text}<br>×%{y:.1f}<extra></extra>"))
    # --- фахівці ШІ
    a_m = people["mult"]
    if not a_m.empty:
        fig.add_trace(go.Scatter(
            x=a_m.index, y=a_m, mode="lines", line=dict(color=C_PEOPLE, width=2.5),
            name=_t(is_en, "AI specialists", "Фахівці ШІ"), legendrank=3,
            customdata=np.stack([people["n"].reindex(a_m.index), people["low"].reindex(a_m.index),
                                 people["high"].reindex(a_m.index)], axis=1),
            hovertemplate=_t(
                is_en,
                "%{x|%b %Y}: ×%{y:.1f} — mean of %{customdata[0]:.0f} countries<br>"
                "from ×%{customdata[1]:.1f} to ×%{customdata[2]:.1f} across countries<extra></extra>",
                "%{x|%m.%Y}: ×%{y:.1f} — середнє %{customdata[0]:.0f} країн<br>"
                "від ×%{customdata[1]:.1f} до ×%{customdata[2]:.1f} між країнами<extra></extra>")))
    # --- обчислення на навчання: сходинки, бо це рекорд, який тримається до наступного
    compute = compute_growth(data.get("compute"), pd.Timestamp.today().normalize())
    if not compute.empty:
        fig.add_trace(go.Scatter(
            x=compute.index, y=compute, mode="lines", line=dict(color=C_COMPUTE, width=2.5, shape="hv"),
            name=_t(is_en, "Training compute", "Обчислення (чипи)"), legendrank=5,
            hovertemplate=_t(is_en, "%{x|%b %Y}: largest training run ×%{y:.1f}<extra></extra>",
                             "%{x|%m.%Y}: найбільше навчання ×%{y:.1f}<extra></extra>")))
    # --- автономність
    b0 = aut["base"]
    y_top = 3.1                                        # log10; росте, якщо оцінка виходить за ×1000
    tail = pd.DataFrame()                              # оцінка за ECI, якщо її намальовано
    if b0 and not math.isnan(b0):
        meas = aut["measured"]
        fig.add_trace(go.Scatter(
            x=meas.index, y=meas / b0, mode="lines+markers", line=dict(color=C_AUTONOMY, width=3), marker=dict(size=5),
            name=_t(is_en, "Autonomy", "Автономність"), legendrank=1,
            text=[f"{h:.1f}" for h in meas],
            hovertemplate=_t(is_en, "%{x|%b %Y}: %{text} h task (METR T50)<br>×%{y:.0f}<extra></extra>",
                             "%{x|%m.%Y}: завдання на %{text} год (METR T50)<br>×%{y:.0f}<extra></extra>")))
        if not new_set.empty:
            wide = new_set["ci_high"] > 3 * new_set["value_hours"]
            tips = []
            for (_, row), is_wide in zip(new_set.iterrows(), wide):
                tip = f"{row['model_name']}: {row['value_hours']:.1f} " + _t(is_en, "h", "год")
                if pd.notna(row["ci_low"]) and pd.notna(row["ci_high"]):
                    tip += f"<br>95%: {row['ci_low']:.0f}–{row['ci_high']:.0f} " + _t(is_en, "h", "год")
                if is_wide:
                    tip += _t(is_en, " (very uncertain)", " (дуже невизначено)")
                tips.append(tip)
            fig.add_trace(go.Scatter(
                x=new_set.index, y=new_set["value_hours"] / b0, mode="lines+markers",
                line=dict(color=C_AUTONOMY, width=2, dash="dot"),
                marker=dict(size=8, symbol="circle-open", line=dict(width=2)),
                name=_t(is_en, "updated METR test", "оновлений тест METR"), legendrank=2, text=tips,
                hovertemplate=_t(is_en, "%{x|%b %Y} · updated METR test<br>%{text}<br>×%{y:.0f}<extra></extra>",
                                 "%{x|%m.%Y} · оновлений тест METR<br>%{text}<br>×%{y:.0f}<extra></extra>")))
            last_y = new_set["value_hours"].iloc[-1] / b0
            label = chart_label(leaders, top, new_set.index[-1], is_en)
            label_x = new_set.index[-1]
            # --- оцінка за ECI після останнього виміру METR (штрихова, не вимір)
            trend, unit, per_doubling, pairs, _, _ = estimated_trend(aut, new_set, data, pd.Timestamp.today())
            tail = eci_tail(trend, unit)
            if not tail.empty:
                xs = [new_set.index[-1]] + list(tail.index)
                ys = [last_y] + list(tail["hours"] / b0)
                tips = [""] + [f"{short_name(n)}: ≈ {count_text(h)} " + _t(is_en, "h", "год")
                               for h, n in zip(tail["hours"], tail["name"])]
                fig.add_trace(go.Scatter(
                    x=xs, y=ys, mode="lines+markers", line=dict(color=C_ESTIMATE, width=2, dash="dash"),
                    marker=dict(size=[0] + [6] * len(tail), symbol="diamond-open"),
                    name=_t(is_en, "estimate from ECI", "оцінка за ECI"), legendrank=2, text=tips,
                    hovertemplate=_t(is_en, "%{x|%b %Y} · estimate from ECI<br>%{text}<br>×%{y:.0f}<extra></extra>",
                                     "%{x|%m.%Y} · оцінка за ECI<br>%{text}<br>×%{y:.0f}<extra></extra>")))
                end = tail.iloc[-1]
                last_y, label_x = ys[-1], xs[-1]
                y_top = max(y_top, math.log10(last_y) + 0.15)
                label = (f"<b>≈ {count_text(end['hours'])} " + _t(is_en, "h", "год") + f" · {short_name(end['name'])}"
                         + _t(is_en, " (estimate)", " (оцінка)") + "</b><br>"
                         + f"{new_set.index[-1]:%m.%Y}: {leader_label(leaders, is_en)}")
            if label:                                  # на логарифмічній осі y анотації - це log10
                fig.add_annotation(x=label_x, y=math.log10(last_y), text=label,
                                   showarrow=True, arrowhead=0, arrowwidth=1, arrowcolor=C_AUTONOMY,
                                   ax=-22, ay=12, xanchor="right", font=dict(size=11, color="#0f172a"),
                                   bgcolor="rgba(255,255,255,0.9)")
        elif aut["estimate"]:
            ex_ = [aut["last_measured"]] + sorted(aut["estimate"])
            mid = [meas.iloc[-1] / b0] + [aut["estimate"][m][0] / b0 for m in ex_[1:]]
            lo = [meas.iloc[-1] / b0] + [aut["estimate"][m][1] / b0 for m in ex_[1:]]
            hi = [meas.iloc[-1] / b0] + [aut["estimate"][m][2] / b0 for m in ex_[1:]]
            fig.add_trace(go.Scatter(x=ex_ + ex_[::-1], y=hi + lo[::-1], mode="lines", fill="toself",
                                     fillcolor="rgba(127,119,221,0.15)", line=dict(width=0),
                                     hoverinfo="skip", showlegend=False))
            fig.add_trace(go.Scatter(
                x=ex_, y=mid, mode="lines", line=dict(color=C_AUTONOMY, width=3, dash="dash"),
                name=_t(is_en, "estimate", "оцінка"), legendrank=2,
                text=[f"{v * b0:.0f}" for v in mid],
                hovertemplate=_t(is_en, "%{x|%b %Y}: ≈ %{text} h (estimate)<br>×%{y:.0f}<extra></extra>",
                                 "%{x|%m.%Y}: ≈ %{text} год (оцінка)<br>×%{y:.0f}<extra></extra>")))
    x_end = pd.Timestamp.today().normalize() + pd.DateOffset(months=1)
    fig.update_layout(height=400, paper_bgcolor="#ffffff", plot_bgcolor="#ffffff", hovermode="closest",
                      margin=dict(l=44, r=8, t=8, b=30),
                      font=dict(family="-apple-system, BlinkMacSystemFont, Segoe UI", color="#0f172a", size=10),
                      legend=dict(orientation="h", yanchor="bottom", y=1.0, x=0, font=dict(size=10),
                                  itemwidth=30, tracegroupgap=0, traceorder="normal", bgcolor="rgba(255,255,255,0)"),
                      yaxis=dict(type="log", gridcolor="#f1f5f9", automargin=False, range=[-0.03, y_top],
                                 tickvals=[1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000, 10000],
                                 ticktext=["×1", "×2", "×5", "×10", "×20", "×50", "×100", "×200", "×500", "×1000",
                                           "×2000", "×5000", "×10000"]),
                      xaxis=dict(gridcolor="#f8fafc", range=[BASE_MONTH - pd.DateOffset(days=20), x_end],
                                 dtick="M12", tickformat="%Y"))
    with chart_slot:
        show_chart(fig)
    sq = "display:inline-block;width:10px;height:10px;border-radius:2px;margin:0 4px 0 10px;vertical-align:-1px;"
    st.markdown("<div style='font-size:0.75rem;color:#475569;margin:-6px 0 8px;'>"
                + _t(is_en, "Money by source:", "Гроші за джерелами:")
                + f"<span style='{sq}background:{C_OWN}'></span>" + _t(is_en, "own earnings", "власний заробіток")
                + f"<span style='{sq}background:{C_DEBT}'></span>" + _t(is_en, "debt", "борг")
                + f"<span style='{sq}background:{C_EQUITY}'></span>" + _t(is_en, "share sales", "продаж акцій")
                + "</div>", unsafe_allow_html=True)
    if not new_set.empty and not tail.empty:           # пояснення штрихової частини, лише коли вона є
        st.caption(_t(is_en,
                      "There is no single stable measure of AI abilities yet. The solid and dotted lines are based "
                      "on METR measurements; the newest, dashed part is an estimate from model test scores, not a "
                      "measurement.",
                      "Єдиного сталого вимірювача здібностей ШІ поки немає. Суцільна й крапкова лінії спираються на "
                      "виміри METR, а найсвіжіша штрихова частина є оцінкою за тестовими балами моделей, а не "
                      "виміром."))

    if not compute.empty:
        st.markdown(_t(is_en,
                       "**Training compute** — how much computation (chip work) went into training the largest model "
                       "to date. A step means a new record. This is a lower bound: many closed models do not disclose "
                       "it. Source: Epoch AI (CC BY 4.0).",
                       "**Обчислення (чипи)** — скільки обчислень (роботи чипів) пішло на навчання найбільшої на той час "
                       "моделі. Сходинка означає новий рекорд. Це нижня межа: багато закритих моделей цього не "
                       "оприлюднюють. Джерело: Epoch AI (CC BY 4.0)."))
    render_how(data, leaders, top, is_en)

    c1, c2, c3 = st.columns(3)
    with c1:
        head_en = (f"**Leader autonomy** — length of a task the model completes alone (METR T50). "
                   f"Base: {b0 * 60:.0f} min. ")
        head_ua = (f"**Автономність лідера** — довжина завдання, яке модель виконує сама (METR T50). "
                   f"База: {b0 * 60:.0f} хв. ")
        if not new_set.empty:
            tail_en = (f"After {aut['last_measured']:%b %Y} — dotted line: the updated METR test (report of "
                       f"20.11.2026), with longer and harder tasks added to the old ones. It is not joined to the "
                       f"solid line: its first point is lower because the test changed, not because ability fell. "
                       f"Sources: METR via Epoch AI (CC BY 4.0), METR.")
            tail_ua = (f"Після {aut['last_measured']:%m.%Y} — крапкова лінія: оновлений тест METR (звіт від "
                       f"20.11.2026), де до старих завдань додано довші й складніші. Зі суцільною лінією вона не "
                       f"з'єднана: перша точка нижча, бо змінився тест, а не впали здатності. "
                       f"Джерела: METR через Epoch AI (CC BY 4.0), METR.")
            tail_en += (" Dashed line: an estimate from Epoch ECI (and Artificial Analysis) for newer models METR "
                        "has not measured; not a measurement, good to an order of size only.")
            tail_ua += (" Штрихова лінія: оцінка за Epoch ECI (та Artificial Analysis) для новіших моделей, які "
                        "METR не вимірювала. Це не вимір, вірити їй можна лише щодо порядку величини.")
        else:
            tail_en = (f"After {aut['last_measured']:%b %Y} — estimate from Epoch ECI: log10(1 + T50 min) = "
                       f"{aut['a']:.2f} + {aut['b']:.4f} × ECI (R² {aut['r2']:.2f}, {aut['n']} months), band ±2σ. "
                       f"Sources: METR via Epoch AI, Epoch ECI (CC BY 4.0).")
            tail_ua = (f"Після {aut['last_measured']:%m.%Y} — оцінка за Epoch ECI: log10(1 + T50 хв) = "
                       f"{aut['a']:.2f} + {aut['b']:.4f} × ECI (R² {aut['r2']:.2f}, {aut['n']} міс.), смуга ±2σ. "
                       f"Джерела: METR через Epoch AI, Epoch ECI (CC BY 4.0).")
        st.markdown(_t(is_en, head_en + tail_en, head_ua + tail_ua))
        if not new_set.empty:                                    # останній ВИМІРЯНИЙ T50
            lr = new_set.iloc[-1]
            ph = people_hour_line(lr["value_hours"], lr.get("ci_low"), lr.get("ci_high"),
                                  str(lr.get("model_name") or ""), f"{new_set.index[-1]:%m.%Y}", False, is_en)
        elif aut["estimate"]:                                    # інакше остання оцінка за ECI
            em = max(aut["estimate"])
            ph = people_hour_line(aut["estimate"][em][0], aut["estimate"][em][1], aut["estimate"][em][2],
                                  "", f"{em:%m.%Y}", True, is_en)
        else:
            ph = ""
        if ph:
            st.markdown(ph)
    with c2:
        by_country = ", ".join(f"{r} ×{v:.1f}" for r, v in sorted(people["latest"].items(), key=lambda kv: -kv[1]))
        n_reg = len(people["regions"])
        cn = data.get("cn_labs") or {"day": None, "labs": {}}
        if cn["labs"]:
            cn_list = ", ".join(f"{k} {v}" for k, v in sorted(cn["labs"].items(), key=lambda kv: -kv[1]))
            cn_en = (f" China is not in the tracker (Indeed does not operate there). Shown separately, not in the line: "
                     f"{sum(cn['labs'].values())} open postings on the career pages of leading Chinese labs "
                     f"({cn_list}; {cn['day']:%d.%m.%Y}) — a count of the companies' own postings, not a market share.")
            cn_ua = (f" Китаю в трекері немає (Indeed там не працює). Окремо, поза лінією: на сторінках найму "
                     f"китайських лабораторій-лідерів відкрито {sum(cn['labs'].values())} вакансій "
                     f"({cn_list}; {cn['day']:%d.%m.%Y}) — це кількість оголошень самих компаній, а не частка ринку.")
        else:
            cn_en = " China is not covered: Indeed does not operate there."
            cn_ua = " Китаю немає: Indeed там не працює."
        st.markdown(_t(is_en,
                       f"**AI specialists** — share of job postings mentioning AI terms; one line for all "
                       f"{n_reg} countries of the tracker: geometric mean of each country's growth, equal weight "
                       f"(Indeed publishes shares, not posting counts, so countries cannot be summed or weighted "
                       f"by size). Latest month: {by_country}.{cn_en} "
                       f"Counts keywords, not job titles. Source: Indeed Hiring Lab AI Tracker (CC BY 4.0).",
                       f"**Фахівці ШІ** — частка вакансій, що згадують терміни ШІ; одна лінія за всіма країнами "
                       f"трекера ({n_reg}): середнє геометричне зростання країн, рівна вага (Indeed публікує частки, "
                       f"а не кількість вакансій, тож скласти країни чи зважити їх за розміром неможливо). "
                       f"Останній місяць: {by_country}.{cn_ua} "
                       f"Рахує ключові слова, а не посади. Джерело: Indeed Hiring Lab AI Tracker (CC BY 4.0)."))
    with c3:
        st.markdown(_t(is_en,
                       "**Money** — quarterly capex of Amazon, Alphabet, Meta, Microsoft (whole companies, not AI only). "
                       "Fill: share of the quarter's inflows from own operating cash flow, net debt and share sales, "
                       "applied to capex. OpenAI, Anthropic, xAI do not file with the SEC. Source: SEC EDGAR.",
                       "**Гроші** — квартальні капвитрати Amazon, Alphabet, Meta, Microsoft (уся компанія, не лише ШІ). "
                       "Заливка: частки надходжень кварталу від власного заробітку, чистого боргу й продажу акцій, "
                       "застосовані до капвитрат. OpenAI, Anthropic, xAI не звітують до SEC. Джерело: SEC EDGAR."))


# ---------------------------------------------------------------- дослідження: автономність проти нагляду

@st.cache_data(ttl=600, show_spinner=False)
def load_research(_sb) -> tuple[pd.DataFrame | None, str | None, str | None]:
    """Помісячні ряди ArXiv поточної версії методу (останній запис arxiv_papers_total)."""
    try:
        last = (_sb.table("fct_metric_values").select("method_version").eq("metric_id", "arxiv_papers_total")
                .order("computed_at", desc=True).limit(1).execute().data)
        if not last:
            return pd.DataFrame(), None, None
        ver = last[0]["method_version"]
        ids = [f"arxiv_share_{k}" for k in DIRECTIONS] + [f"arxiv_group_{g}" for g in GROUPS]
        rows, off = [], 0
        while True:
            page = (_sb.table("fct_metric_values")
                    .select("metric_id,period_start,value,numerator,denominator,is_estimate")
                    .in_("metric_id", ids).eq("method_version", ver)
                    .order("period_start").range(off, off + 999).execute().data or [])
            rows += page
            if len(page) < 1000:
                break
            off += 1000
        df = pd.DataFrame(rows)
        if not df.empty:
            df["period_start"] = pd.to_datetime(df["period_start"])
            for c in ("value", "numerator", "denominator"):
                df[c] = pd.to_numeric(df[c], errors="coerce")
        return df, None, ver
    except Exception as ex:
        return None, str(ex)[:300], None


def research_quarters(df: pd.DataFrame, is_en: bool) -> tuple[pd.DataFrame, list[str]]:
    """Квартальні частки (% статей ШІ) за показниками та підписи кварталів від старого до нового.
    Неповний квартал (менше трьох місяців або оцінка) позначено зірочкою."""
    df = df.copy()
    df["q"] = df["period_start"].dt.to_period("Q")
    agg = df.groupby(["q", "metric_id"])[["numerator", "denominator"]].sum()
    agg["pct"] = 100 * agg["numerator"] / agg["denominator"]
    pct = agg["pct"].unstack("metric_id")
    group_cols = [c for c in pct.columns if c.startswith("arxiv_group_")]
    pct = pct.dropna(subset=group_cols, how="all") if group_cols else pct.iloc[0:0]
    anchor = df[df["metric_id"].str.startswith("arxiv_group_")]
    months_in_q = anchor.groupby("q")["period_start"].nunique()
    partial = anchor.groupby("q")["is_estimate"].any()
    labels = [f"{p.quarter} {_t(is_en, 'Q', 'кв')} {p.year}" + ("*" if partial.get(p) or months_in_q.get(p, 3) < 3 else "")
              for p in pct.index]
    return pct, labels


def _wrap(text: str) -> str:
    """Довгий підпис стовпчика - у два рядки, перенос біля середини."""
    words = text.split()
    if len(words) < 3:
        return text
    best = min(range(1, len(words)), key=lambda i: abs(len(" ".join(words[:i])) - len(" ".join(words[i:]))))
    return " ".join(words[:best]) + "<br>" + " ".join(words[best:])


def render_research(sb, is_en: bool) -> None:
    st.markdown("<div style='font-weight:800; font-size:1.05rem; color:#0f172a; margin:6px 0 2px;'>"
                + _t(is_en, "What AI research is aimed at: growing autonomy or human oversight",
                     "На що спрямовані дослідження ШІ: на зростання автономності чи на людський нагляд")
                + "</div>", unsafe_allow_html=True)
    df, err, ver = load_research(sb)
    if err:
        st.caption(f"⚠️ {err}")
        return
    if df is None or df.empty or not df["metric_id"].str.startswith("arxiv_group_").any():
        st.info(_t(is_en, "History is being collected (about 10 months per daily run).",
                   "Історія збирається (близько 10 місяців за щоденний запуск)."))
        return

    pct, labels = research_quarters(df, is_en)
    if pct.empty:
        st.info(_t(is_en, "History is being collected (about 10 months per daily run).",
                   "Історія збирається (близько 10 місяців за щоденний запуск)."))
        return

    # На графіку - один квартал (останній); попередні - у випадаючому меню. На телефоні
    # два широкі стовпчики з підписами читаються, а ряд із десятка кварталів - ні.
    options = labels[::-1]
    c_period, c_share = st.columns([1, 1])
    with c_period:
        chosen = st.selectbox(_t(is_en, "Quarter", "Квартал"), options, index=0, key=f"research_period_{'en' if is_en else 'ua'}")
    with c_share:
        as_share = st.toggle(_t(is_en, "Stretch both bars to 100 %", "Розтягнути обидва стовпчики до 100 %"),
                             value=False, key="research_share")
    row = pct.iloc[labels.index(chosen)]

    fig = go.Figure()
    shares: dict[str, float] = {}      # напрям -> % свого стовпчика (для легенди під графіком)
    top = 0.0
    for g, (ua, en) in GROUPS.items():
        members = [k for k, v in DIRECTIONS.items() if v[3] == g and f"arxiv_share_{k}" in pct.columns]
        height = row.get(f"arxiv_group_{g}")
        if height is None or pd.isna(height) or not members:
            continue
        height = float(height)
        raw = row[[f"arxiv_share_{k}" for k in members]].fillna(0).astype(float)
        total = float(raw.sum())
        scale = 100.0 if as_share else height
        top = max(top, scale)
        x_label = _wrap(_t(is_en, en, ua))
        for k in members:
            part = float(raw[f"arxiv_share_{k}"]) / total if total > 0 else 0.0
            shares[k] = part * 100
            d_ua, d_en = DIRECTIONS[k][0], DIRECTIONS[k][1]
            fig.add_trace(go.Bar(
                x=[x_label], y=[part * scale], name=_t(is_en, d_en, d_ua),
                marker_color=DIR_COLORS.get(k, "#94a3b8"), marker_line=dict(color="#ffffff", width=0.5),
                text=[f"{part * 100:.0f} %"], textposition="inside", insidetextanchor="middle",
                textfont=dict(size=11), showlegend=False,
                customdata=[[float(raw[f"arxiv_share_{k}"]), part * 100, height]],
                hovertemplate=(f"<b>{_t(is_en, d_en, d_ua)}</b><br>"
                               + _t(is_en, "%{customdata[0]:.2f}% of AI papers · %{customdata[1]:.0f}% of the bar",
                                    "%{customdata[0]:.2f} % статей ШІ · %{customdata[1]:.0f} % стовпчика")
                               + f"<br>{_t(is_en, en, ua)}: %{{customdata[2]:.1f}} %<extra></extra>")))
        fig.add_annotation(x=x_label, y=scale, yshift=12, showarrow=False,
                           text=f"<b>{height:.1f} %</b> " + _t(is_en, "of AI papers", "статей ШІ"),
                           font=dict(size=12, color="#0f172a"))
    fig.update_layout(barmode="stack", bargap=0.3, height=400,
                      paper_bgcolor="#ffffff", plot_bgcolor="#ffffff", hovermode="closest",
                      margin=dict(l=40, r=8, t=28, b=48),
                      uniformtext=dict(minsize=9, mode="hide"),
                      xaxis=dict(type="category", tickfont=dict(size=11), automargin=False),
                      font=dict(family="-apple-system, BlinkMacSystemFont, Segoe UI", color="#0f172a", size=10),
                      showlegend=False,
                      yaxis=dict(gridcolor="#f1f5f9", ticksuffix=" %", automargin=False,
                                 range=[0, top * 1.12 if top > 0 else 1]))
    show_chart(fig)
    sq = "display:inline-block;width:10px;height:10px;border-radius:2px;margin:0 3px 0 8px;vertical-align:-1px;"
    for g, (ua, en) in GROUPS.items():
        items = "".join(f"<span style='white-space:nowrap'><span style='{sq}background:{DIR_COLORS.get(k, '#94a3b8')}'></span>"
                        f"{_t(is_en, v[1], v[0])} <b>{shares[k]:.0f} %</b></span> "
                        for k, v in DIRECTIONS.items() if v[3] == g and k in shares)
        st.markdown(f"<div style='font-size:0.72rem;color:#475569;line-height:1.7;margin:0 0 4px;'>"
                    f"<b>{_t(is_en, en, ua)}:</b>{items}</div>", unsafe_allow_html=True)
    st.caption(_t(
        is_en,
        "One quarter is shown; earlier quarters are in the menu above the chart. Left bar — growth of AI autonomy "
        "(features from the AI system definition, Art. 3(1) of Regulation (EU) 2024/1689); right bar — human oversight "
        "and robustness (Art. 14, 15; formally for high-risk systems, used here as names of research directions). "
        "The number above a bar is the share of AI papers on ArXiv in that quarter (each paper counted once); the "
        "numbers inside and in the list below are shares of the bar (directions are split proportionally). "
        "* — quarter not complete yet. Source: arXiv API (cs.AI, cs.LG, cs.CL, cs.RO, cs.MA).",
        "Показано один квартал; попередні — у меню над графіком. Лівий стовпчик — зростання автономності ШІ "
        "(ознаки з визначення системи ШІ, ст. 3(1) Регламенту ЄС 2024/1689); правий — людський нагляд і надійність "
        "(ст. 14, 15; формально стосуються систем високого ризику, тут — назви напрямів досліджень). "
        "Число над стовпчиком — частка статей ШІ на ArXiv за квартал (кожна стаття рахується один раз); числа "
        "всередині та в переліку під графіком — частки стовпчика (напрями поділено пропорційно). "
        "* — квартал ще не завершено. Джерело: arXiv API (cs.AI, cs.LG, cs.CL, cs.RO, cs.MA)."))
