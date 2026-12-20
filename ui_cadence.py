"""
ui_cadence.py
Розділ «Як часто лабораторії б'ють власний рекорд» (вкладка «Автономність»).

Рекорд: модель, що перевищила найкращий ECI своєї лабораторії більш ніж на 1 пункт (metrics/release_cadence.py).
Два числа з межами (медіанний інтервал за 6 місяців, у скільки разів на рік скорочуються інтервали), приріст
найкращого ECI за рік, графік інтервалів і таблиця лабораторій. Лише читання: ряди рахує metrics.release_cadence.
Прогноз дати наступного рекорду на сторінку навмисно не винесено: його точність на історії невелика (див. документ проєкту).
"""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from metrics import release_cadence as rc
from ui_overview import _fetch, _t, show_chart

LAB_COLORS = {"Anthropic": "#d97757", "OpenAI": "#10a37f", "Google": "#4285f4", "DeepSeek": "#6366f1",
              "xAI": "#475569", "Meta": "#0ea5e9", "Alibaba": "#f59e0b"}


@st.cache_data(ttl=600, show_spinner=False)
def load_models(_sb) -> list[dict]:
    return rc.fetch_models(_sb)


def last_value(df: pd.DataFrame) -> dict | None:
    if df is None or df.empty:
        return None
    return df.sort_values("period_start").iloc[-1].to_dict()


def render_cadence(sb, is_en: bool) -> None:
    st.markdown("<div style='font-weight:800; font-size:1.05rem; color:#0f172a; margin:6px 0 2px;'>"
                + _t(is_en, "How often leading labs beat their own record",
                     "Як часто провідні лабораторії б'ють власний рекорд") + "</div>", unsafe_allow_html=True)
    st.caption(_t(is_en,
                  "Record = a model that beats its lab's best Epoch ECI by more than 1 point. Seven labs, since March 2023.",
                  "Рекорд = модель, що перевищила найкращий ECI своєї лабораторії більш ніж на 1 пункт (Epoch). "
                  "Сім лабораторій, з березня 2023."))
    try:
        models = load_models(sb)
        med = last_value(_fetch(sb, "record_interval_median_6m", cols="period_start,value,denominator,is_estimate"))
        acc = last_value(_fetch(sb, "record_accel", cols="period_start,value,lower_bound,upper_bound,denominator"))
        gain = last_value(_fetch(sb, "frontier_eci_gain_12m", cols="period_start,value"))
        med_s = _fetch(sb, "record_interval_median_6m", cols="period_start,value")
    except Exception as ex:
        st.caption(f"⚠️ {type(ex).__name__}: {str(ex)[:200]}")
        return
    if not models or med is None:
        st.caption(_t(is_en, "No data yet: the daily calculation has not run.", "Даних ще немає: щоденний розрахунок не запускався."))
        return

    c1, c2, c3 = st.columns(3)
    c1.metric(_t(is_en, "Typical gap between records, last 6 months", "Типовий інтервал між рекордами, останні 6 місяців"),
              _t(is_en, f"{med['value']:.0f} days", f"{med['value']:.0f} дн"),
              help=_t(is_en, f"Median over {int(med['denominator'])} gaps.", f"Медіана за {int(med['denominator'])} інтервалами."))
    if acc is not None:
        c2.metric(_t(is_en, "Gaps shrink per year, times", "Інтервали скорочуються за рік, разів"),
                  f"×{acc['value']:.2f}",
                  help=_t(is_en, f"95% range {acc['lower_bound']:.2f}–{acc['upper_bound']:.2f}, {int(acc['denominator'])} gaps. "
                                 "Slow and noisy: do not read changes of a few hundredths.",
                          f"Межі 95%: {acc['lower_bound']:.2f}–{acc['upper_bound']:.2f}, {int(acc['denominator'])} інтервалів. "
                          "Показник повільний і шумний: не читайте зміни в кілька соті."))
        c2.caption(_t(is_en, f"range ×{acc['lower_bound']:.2f}–{acc['upper_bound']:.2f}",
                      f"межі ×{acc['lower_bound']:.2f}–{acc['upper_bound']:.2f}"))
    if gain is not None:
        c3.metric(_t(is_en, "Best ECI gained in 12 months", "Найкращий ECI за 12 місяців"),
                  _t(is_en, f"+{gain['value']:.1f} pts", f"+{gain['value']:.1f} пункта"),
                  help=_t(is_en, "Records come faster, but the best model's gain per year stays about the same.",
                          "Рекорди йдуть частіше, а приріст найкращої моделі за рік лишається приблизно однаковим."))

    recs = rc.records_by_lab(models)
    ivs = rc.intervals(recs)
    fig = go.Figure()
    for lab in sorted({i["lab"] for i in ivs}):
        mine = [i for i in ivs if i["lab"] == lab]
        fig.add_trace(go.Scatter(
            x=[i["end"] for i in mine], y=[i["days"] for i in mine], mode="markers", name=lab,
            marker=dict(size=7, color=LAB_COLORS.get(lab, "#64748b"), opacity=0.75),
            hovertemplate="%{x|%d.%m.%Y}<br>" + lab + "<br>%{y} " + _t(is_en, "days", "дн") + "<extra></extra>"))
    if not med_s.empty:
        fig.add_trace(go.Scatter(x=med_s["period_start"], y=med_s["value"], mode="lines", name=_t(is_en, "median, 6 months", "медіана, 6 місяців"),
                                 line=dict(color="#0f172a", width=2.5),
                                 hovertemplate="%{x|%m.%Y}<br>%{y:.0f} " + _t(is_en, "days", "дн") + "<extra></extra>"))
    fig.update_layout(height=320, margin=dict(l=10, r=10, t=10, b=10), paper_bgcolor="#ffffff", plot_bgcolor="#ffffff",
                      yaxis=dict(title=_t(is_en, "days between a lab's records", "днів між рекордами лабораторії"), gridcolor="#f1f5f9"),
                      xaxis=dict(gridcolor="#f1f5f9"), legend=dict(orientation="h", y=-0.15), font=dict(size=11))
    show_chart(fig)

    today = pd.Timestamp.today().date()
    rows = rc.lab_waits(models, today)
    if rows:
        table = pd.DataFrame([{
            _t(is_en, "Lab", "Лабораторія"): r["lab"],
            _t(is_en, "Last record", "Останній рекорд"): r["last_record"],
            _t(is_en, "Model", "Модель"): r["model"],
            _t(is_en, "Days since", "Днів відтоді"): r["waiting_days"],
            _t(is_en, "Its typical gap, days", "Її типовий інтервал, дн"): None if r["median_interval"] is None else round(r["median_interval"]),
        } for r in rows])
        st.dataframe(table, hide_index=True, use_container_width=True)
    st.caption(_t(is_en,
                  f"Source: Epoch AI, Epoch Capabilities Index (collected daily); last model in the table: {max(str(m['release_date']) for m in models if m.get('release_date'))}. "
                  "Only models Epoch has scored are counted; a lab that releases nothing for a long time (Meta in 2025–26) shows a long gap, not a data hole. "
                  "The 1-point threshold is a convention: a model's own error is 2–3 points.",
                  f"Джерело: Epoch AI, Epoch Capabilities Index (збір щодня); остання модель у таблиці: {max(str(m['release_date']) for m in models if m.get('release_date'))}. "
                  "Враховані лише моделі, які оцінив Epoch; довга пауза лабораторії (Meta у 2025–26) показується як довгий інтервал, а не діра в даних. "
                  "Поріг у 1 пункт - домовленість: власна похибка моделі 2–3 пункти."))
