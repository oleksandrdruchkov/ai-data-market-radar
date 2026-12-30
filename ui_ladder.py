"""Графік фінансування перегонів: капвитрати / грошовий потік у часі (дані metrics/funding_ladder.py).

Сходинка драбини - категорія й може місяцями не змінюватись (IPO тримає сходинку 4 цілий рік),
тому головна лінія - неперервне відношення, а сходинка лише позначка поточного стану.
"""
from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go

LIMIT = 1.0   # капвитрати = грошовий потік; вище - витрачають накопичене або позичене


def quarter_change(ratio: pd.DataFrame) -> float | None:
    """Зміна відношення проти значення, відомого 3 місяці тому."""
    if ratio.empty:
        return None
    last = ratio.iloc[-1]
    prev = ratio[ratio["period_start"] <= last["period_start"] - pd.DateOffset(months=3)]
    return None if prev.empty else float(last["value"]) - float(prev.iloc[-1]["value"])


def ipo_points(ratio: pd.DataFrame) -> pd.DataFrame:
    """Дати, на які кількість розміщень за рік зросла, тобто з'явилося нове IPO."""
    if "numerator" not in ratio:
        return ratio.iloc[0:0]
    # щоденні рядки можуть бути без лічильника: пропуск не означає нуль
    n = pd.to_numeric(ratio["numerator"], errors="coerce").ffill().fillna(0)
    return ratio[n > n.shift(1, fill_value=0)]


def ratio_figure(ratio: pd.DataFrame, is_en: bool) -> go.Figure:
    name = "Capex / operating cash flow" if is_en else "Капвитрати / грошовий потік"
    fig = go.Figure(go.Scatter(x=ratio["period_start"], y=ratio["value"], mode="lines", name=name,
                               line=dict(color="#0f172a", width=2.4),
                               hovertemplate="%{x|%Y-%m}: %{y:.2f}<extra></extra>"))
    fig.add_hline(y=LIMIT, line=dict(color="#dc2626", width=1.4, dash="dash"),
                  annotation_text=("1.0: spending more than they earn" if is_en
                                   else "1,0: витрачають більше, ніж заробляють"),
                  annotation_position="top left", annotation_font=dict(color="#dc2626"))
    ipo = ipo_points(ratio)
    if not ipo.empty:
        fig.add_trace(go.Scatter(x=ipo["period_start"], y=ipo["value"], mode="markers+text", name="IPO",
                                 marker=dict(symbol="diamond", size=10, color="#dc2626"),
                                 text=["IPO"] * len(ipo), textposition="top center",
                                 hovertemplate="%{x|%Y-%m}: IPO<extra></extra>"))
    fig.update_layout(height=240, paper_bgcolor="#ffffff", plot_bgcolor="#ffffff",
                      margin=dict(l=35, r=10, t=10, b=30), showlegend=False,
                      font=dict(family="-apple-system, BlinkMacSystemFont, Segoe UI", color="#0f172a", size=10),
                      yaxis=dict(range=[0, max(1.2, float(ratio["value"].max()) * 1.15)], gridcolor="#f1f5f9"),
                      xaxis=dict(gridcolor="#f1f5f9"))
    return fig
