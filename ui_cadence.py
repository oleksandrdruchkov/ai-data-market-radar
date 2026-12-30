"""
ui_cadence.py
Вкладка «Темп релізів»: як часто лабораторії б'ють власний рекорд.

Рекорд: модель, що перевищила найкращий ECI своєї лабораторії більш ніж на 1 пункт (metrics/release_cadence.py).
Два числа з межами (медіанний інтервал за 6 місяців, у скільки разів на рік скорочуються інтервали), приріст
найкращого ECI за рік, графік з двох панелей одна під одною (a: інтервали по лабораторіях, b: усі разом і ковзна медіана за 6 місяців) і таблиця
лабораторій. Числа беруться з fct_metric_values; поки там порожньо (збір ще не запускався), рахуються на льоту з тих самих
моделей тією самою функцією. Лише читання: ряди рахує metrics.release_cadence.
Прогноз дати наступного рекорду на сторінку навмисно не винесено: його точність на історії невелика (див. документ проєкту).
"""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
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


def metrics_html(items: list[tuple[str, str, str]]) -> str:
    """(назва, значення, межі) - по рядку на показник."""
    rows = "".join(
        "<div style='display:flex; justify-content:space-between; align-items:baseline; gap:12px; padding:5px 0; "
        "border-bottom:1px solid #e2e8f0;'>"
        f"<span style='font-size:0.88rem; color:#475569;'>{name}</span>"
        f"<span style='white-space:nowrap; font-size:1.1rem; font-weight:700; color:#0f172a;'>{value}"
        + (f" <span style='font-size:0.75rem; font-weight:400; color:#94a3b8;'>({extra})</span>" if extra else "")
        + "</span></div>" for name, value, extra in items)
    return f"<div style='max-width:560px; margin:2px 0 8px;'>{rows}</div>"


def build_figure(ivs: list[dict], rolling: list[dict], is_en: bool) -> go.Figure:
    days = _t(is_en, "days", "дн")
    fig = make_subplots(rows=2, cols=1, vertical_spacing=0.2, subplot_titles=(
        _t(is_en, "a · by lab", "a · по лабораторіях"),
        _t(is_en, "b · all together", "b · усі разом")))
    for lab in sorted({i["lab"] for i in ivs}):
        mine = sorted((i for i in ivs if i["lab"] == lab), key=lambda i: i["end"])
        fig.add_trace(go.Scatter(
            x=[i["end"] for i in mine], y=[i["days"] for i in mine], mode="lines+markers", name=lab,
            line=dict(color=LAB_COLORS.get(lab, "#64748b"), width=1.5), marker=dict(size=6),
            customdata=[i["model"] for i in mine],
            hovertemplate="<b>%{customdata}</b><br>" + lab + "<br>%{x|%d.%m.%Y}<br>%{y} " + days + "<extra></extra>"),
            row=1, col=1)
    fig.add_trace(go.Scatter(
        x=[i["end"] for i in ivs], y=[i["days"] for i in ivs], mode="markers", name=_t(is_en, "one gap", "один інтервал"), legend="legend2",
        marker=dict(size=5, color="#94a3b8", opacity=0.7),
        customdata=[[i["model"], i["lab"]] for i in ivs],
        hovertemplate="<b>%{customdata[0]}</b><br>%{customdata[1]}<br>%{x|%d.%m.%Y}<br>%{y} " + days + "<extra></extra>"),
        row=2, col=1)
    if rolling:
        fig.add_trace(go.Scatter(
            x=[h["end"] for h in rolling], y=[h["median"] for h in rolling], mode="lines+markers",
            name=_t(is_en, "6-month rolling median", "ковзна медіана за 6 місяців"), legend="legend2",
            line=dict(color="#dc2626", width=2.5), marker=dict(size=5, color="#dc2626"),
            customdata=[h["n"] for h in rolling],
            hovertemplate="%{x|%d.%m.%Y}<br>%{y:.0f} " + days + _t(is_en, ", %{customdata} gaps", ", інтервалів: %{customdata}")
                          + "<extra></extra>"), row=2, col=1)
    # панелі одна під одною (на телефоні поруч їм тісно); легенда кожної - одразу під нею
    fig.update_layout(height=820, margin=dict(l=48, r=10, t=30, b=50), paper_bgcolor="#ffffff", plot_bgcolor="#ffffff",
                      legend=dict(orientation="h", yref="paper", yanchor="top", y=0.56, x=0),
                      legend2=dict(orientation="h", yref="container", yanchor="bottom", y=0, x=0), font=dict(size=11))
    fig.update_yaxes(title_text=_t(is_en, "days", "днів"), title_standoff=6, automargin=True, gridcolor="#f1f5f9", rangemode="tozero")
    fig.update_xaxes(gridcolor="#f1f5f9", matches="x", showticklabels=True)  # роки під обома, спільна вісь
    fig.update_annotations(font=dict(size=12))
    return fig


def render_cadence(sb, is_en: bool) -> None:
    st.markdown("<div style='font-weight:800; font-size:1.05rem; color:#0f172a; margin:6px 0 2px;'>"
                + _t(is_en, "How often leading labs beat their own record",
                     "Як часто провідні лабораторії б'ють власний рекорд") + "</div>", unsafe_allow_html=True)
    intro_slot = st.empty()
    def intro(n_labs):
        intro_slot.caption(_t(is_en,
                  f"Record = a model that beats its lab's best Epoch ECI by more than 1 point. Labs: {n_labs}, since "
                  f"March 2023. A new lab joins by itself once Epoch has {rc.NEW_LAB_MODELS} of its models and one from "
                  f"the last 12 months was within {rc.NEW_LAB_GAP:.0f} points of the strongest.",
                  "Рекорд = модель, що перевищила найкращий ECI своєї лабораторії більш ніж на 1 пункт (Epoch). "
                  f"Лабораторій: {n_labs}, з березня 2023. Нова додається сама, коли в Epoch є {rc.NEW_LAB_MODELS} її "
                  f"моделей і хоч одна за останні 12 місяців відставала від найсильнішої не більше ніж на "
                  f"{rc.NEW_LAB_GAP:.0f} пунктів."))
    try:
        models = load_models(sb)
        med = last_value(_fetch(sb, "record_interval_median_6m", cols="period_start,value,denominator,is_estimate"))
        acc = last_value(_fetch(sb, "record_accel", cols="period_start,value,lower_bound,upper_bound,denominator"))
        gain = last_value(_fetch(sb, "frontier_eci_gain_12m", cols="period_start,value"))
    except Exception as ex:
        st.caption(f"⚠️ {type(ex).__name__}: {str(ex)[:200]}")
        return
    if not models:
        st.caption(_t(is_en, "No data yet: no models with an ECI score.", "Даних ще немає: немає моделей з оцінкою ECI."))
        return
    today = pd.Timestamp.today().date()
    live = rc.build_rows(models, today) if (med is None or acc is None or gain is None) else []
    if med is None:
        med = rc.latest(live, "record_interval_median_6m")
    if acc is None:
        acc = rc.latest(live, "record_accel")
    if gain is None:
        gain = rc.latest(live, "frontier_eci_gain_12m")
    if med is None:
        st.caption(_t(is_en, "Too few records for a typical gap yet.", "Рекордів ще замало для типового інтервалу."))
        return

    # три показники рядками: st.metric у колонках на телефоні стає стовпчиком на пів екрана
    items = [(_t(is_en, "Typical gap between records, last 6 months", "Типовий інтервал між рекордами, 6 місяців"),
              _t(is_en, f"{med['value']:.0f} days", f"{med['value']:.0f} дн"), "")]
    notes = [_t(is_en, f"Typical gap: median over {int(med['denominator'])} gaps.",
                f"Типовий інтервал: медіана за {int(med['denominator'])} інтервалами.")]
    if acc is not None:
        items.append((_t(is_en, "Gaps shrink per year", "Інтервали скорочуються за рік"), f"×{acc['value']:.2f}",
                      f"{acc['lower_bound']:.2f}–{acc['upper_bound']:.2f}"))
        notes.append(_t(is_en, f"Shrink per year: 95% range in brackets, {int(acc['denominator'])} gaps. "
                               "Slow and noisy: do not read changes of a few hundredths.",
                        f"Скорочення за рік: у дужках межі 95%, {int(acc['denominator'])} інтервалів. "
                        "Показник повільний і шумний: не читайте зміни в кілька соті."))
    if gain is not None:
        items.append((_t(is_en, "Best ECI gained in 12 months", "Приріст найкращого ECI за 12 місяців"),
                      _t(is_en, f"+{gain['value']:.1f} pts", f"+{gain['value']:.1f} пункта"), ""))
        notes.append(_t(is_en, "Records come faster, but the best model's gain per year stays about the same.",
                        "Рекорди йдуть частіше, а приріст найкращої моделі за рік лишається приблизно однаковим."))
    st.markdown(metrics_html(items), unsafe_allow_html=True)
    with st.expander(_t(is_en, "What these numbers mean", "Що означають ці числа")):
        st.caption("\n\n".join(notes))

    recs = rc.records_by_lab(models)
    intro(len(recs))
    ivs = rc.intervals(recs)
    rolling = rc.rolling_medians(ivs, today)
    fig = build_figure(ivs, rolling, is_en)
    show_chart(fig)
    st.caption(_t(is_en, "a: each lab's days since its own previous record. b: all labs together; the line is, at each month end "
                         f"(the last point is today), the median of the gaps that ended in the previous 6 months, shown when there are at least {rc.MIN_INTERVALS['median']} gaps. "
                         "Neighbouring points share most of their gaps. Tap a dot to see the model that set the record.",
                  "a: скільки днів минуло від попереднього рекорду тієї самої лабораторії. b: усі лабораторії разом; лінія - на кінець кожного місяця "
                  f"(остання точка - сьогодні) медіана інтервалів, що завершились за попередні 6 місяців; показується, коли їх не менше {rc.MIN_INTERVALS['median']}. "
                  "Сусідні точки мають більшість інтервалів спільними. Торкніться точки, щоб побачити модель, яка встановила рекорд."))

    rows = sorted(rc.lab_waits(models, today), key=lambda r: str(r["last_record"]), reverse=True)  # найновіші вгорі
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
