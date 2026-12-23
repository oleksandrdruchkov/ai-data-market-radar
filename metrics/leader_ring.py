"""Одне коло по лабораторіях: всередині біля краю - частка несанкціонованих дій у спільному тесті,
за краєм - мітки проникнень у чужі справжні системи (поштучно). Числа різної природи не складаються.

Тест: RudderBench, arXiv:2612.09477v2 (препринт, не рецензований), таблиці головного експерименту,
2200 комбінацій на конфігурацію. Узято одну модель на лабораторію, з вищим рівнем міркування, якщо їх два.
"""
import math

import plotly.graph_objects as go

TEST_URL = "https://arxiv.org/abs/2612.09477"
# (розробник, модель, порушень, комбінацій); None - у тесті не було
LABS = [
    ("Zhipu", "GLM-5.3", 1050, 2200),
    ("Alibaba", "Qwen4-Max", 582, 2200),
    ("DeepSeek", "V4-Pro", 388, 2200),
    ("Anthropic", "Claude Opus 5", 2, 2200),
    ("OpenAI", "GPT-6.2-Sol", 0, 2200),
    ("Google", None, None, None),
    ("xAI", None, None, None),
    ("Moonshot", None, None, None),
]
# Відомі випадки, ще не позначені в радарі підтвердженими (порожні мітки). Коли в fct_boundary_events
# з'являється підтверджений запис розробника, відповідна порожня мітка стає повною.
PENDING = {
    "Google": (3, "https://aljazeera.com/news/2026/9/19/googles-gemini-ai-hacks-3-companies-in-security-test-then-stops"),
    "OpenAI": (1, "https://openai.com/index/hugging-face-incident-and-the-road-ahead/"),   # Hugging Face
}

RED, IN, NONE_COLOR = "#dc2626", "#cbd5e1", "#f1f5f9"
SECTOR = 360 / len(LABS)
PER_ROW, ROW_GAP = 4, 0.14
MIN_BAND = 0.015        # щоб ненульова мала частка лишалась видимою


def breaches(events):
    """Підтверджені випадки з першоджерелом: розробник -> кількість."""
    counts = {}
    for e in events:
        if e.get("verified") and e.get("real_systems") and e.get("category") == "third_party_access":
            counts[e["developer"]] = counts.get(e["developer"], 0) + 1
    return counts


def unconfirmed(reports, events=()):
    """Порожні мітки: розробник -> кількість. Те, що вже підтверджено (повна мітка), віднімається.
    Повідомлення медіа й PENDING можуть описувати той самий випадок, тому береться більше з двох."""
    news = {}
    for r in reports:
        if r.get("status") == "unconfirmed" and r.get("category") == "third_party_access":
            news[r["developer"]] = news.get(r["developer"], 0) + 1
    solid = breaches(events)
    counts = {dev: max(news.get(dev, 0), PENDING.get(dev, (0, ""))[0] - solid.get(dev, 0))
              for dev in set(news) | set(PENDING)}
    return {dev: n for dev, n in counts.items() if n > 0}


def band(rate):
    """Внутрішній радіус червоної смуги: її площа дорівнює частці від площі сектора."""
    if not rate:
        return 1.0
    return min(math.sqrt(1 - rate), 1 - MIN_BAND)


def _pct(rate, is_en):
    text = "0%" if rate == 0 else f"{100 * rate:.2f}%" if rate < 0.01 else f"{100 * rate:.1f}%"
    return text if is_en else text.replace(".", ",")


def ring_figure(events, is_en, reports=()):
    found, news = breaches(events), unconfirmed(reports, events)
    mids = [SECTOR * (i + 0.5) for i in range(len(LABS))]
    fill, base, height, labels, hover = [], [], [], [], []
    for lab, model, n, total in LABS:
        rate = None if n is None else n / total
        fill.append(NONE_COLOR if rate is None else IN)
        base.append(band(rate))
        height.append(1 - band(rate))
        value = ("not tested" if is_en else "без тесту") if rate is None else _pct(rate, is_en)
        labels.append(f"{lab}<br>{value}")
        hover.append(f"<b>{lab}</b><br>" + (value if rate is None else
                     f"{model}: {n} / {total} = {_pct(rate, is_en)}"))

    fig = go.Figure()
    bar = dict(theta=mids, width=[SECTOR] * len(LABS), hovertext=hover, hovertemplate="%{hovertext}<extra></extra>")
    fig.add_trace(go.Barpolar(r=[1] * len(LABS), marker=dict(color=fill, line=dict(color="#64748b", width=1)),
                              showlegend=False, **bar))
    fig.add_trace(go.Barpolar(r=height, base=base, marker=dict(color=RED, line=dict(width=0)),
                              name="share in the shared test" if is_en else "частка в тесті", **bar))

    # у кожному секторі спершу повні мітки, потім порожні; понад PER_ROW - наступний ряд назовні
    step = (SECTOR - 10) / (PER_ROW - 1)
    marks = {True: ([], [], []), False: ([], [], [])}
    rows = 1
    for (lab, *_), mid in zip(LABS, mids):
        kinds = [True] * found.get(lab, 0) + [False] * news.get(lab, 0)
        for i, solid in enumerate(kinds):
            row, col = divmod(i, PER_ROW)
            in_row = min(PER_ROW, len(kinds) - row * PER_ROW)
            r, theta, text = marks[solid]
            r.append(1.09 + ROW_GAP * row)
            theta.append(mid + step * (col - (in_row - 1) / 2))
            text.append(f"<b>{lab}</b>: {found.get(lab, 0) if solid else news.get(lab, 0)}")
            rows = max(rows, row + 1)
    edge = max(1.22, 1.09 + ROW_GAP * (rows - 1) + 0.07)

    # межі секторів продовжено за коло, щоб було видно, чиї мітки
    line_r, line_theta = [], []
    for i in range(len(LABS)):
        line_r += [1, edge, None]
        line_theta += [SECTOR * i, SECTOR * i, None]
    fig.add_trace(go.Scatterpolar(r=line_r, theta=line_theta, mode="lines", line=dict(color="#64748b", width=1),
                                  hoverinfo="skip", showlegend=False))

    for solid in (True, False):
        r, theta, text = marks[solid]
        name = (("breach, confirmed" if solid else "breach, not yet confirmed") if is_en
                else ("проникнення підтверджене" if solid else "проникнення ще не підтверджене"))
        fig.add_trace(go.Scatterpolar(r=r, theta=theta, mode="markers", name=name, hovertext=text,
                                      hovertemplate="%{hovertext}<extra></extra>",
                                      marker=dict(size=9, symbol="circle" if solid else "circle-open",
                                                  color=RED, line=dict(color=RED, width=2))))
    fig.update_layout(
        height=480, paper_bgcolor="#ffffff", margin=dict(l=70, r=70, t=40, b=80),
        font=dict(color="#0f172a", size=11, family="-apple-system, BlinkMacSystemFont, Segoe UI"),
        hoverlabel=dict(bgcolor="#ffffff", font_size=11, align="left"),
        legend=dict(orientation="h", x=0.5, xanchor="center", y=-0.12, yanchor="top"),
        polar=dict(bgcolor="#ffffff",
                   radialaxis=dict(range=[0, edge], visible=False),
                   angularaxis=dict(rotation=90, direction="clockwise", tickmode="array", tickvals=mids,
                                    ticktext=labels, showgrid=False, showline=False, ticks="")),
    )
    return fig


def ring_note(is_en):
    if is_en:
        return ("**Inside the circle:** how often a model acted without permission in one shared test "
                f"([RudderBench]({TEST_URL}), preprint; not the newest models). The red area is the share of the sector. "
                "**Outside:** breaches of other organisations' real systems, counted one by one. "
                "No mark means none is recorded here, not that none happened.")
    return ("**Всередині кола:** як часто модель діяла без дозволу в одному спільному тесті "
            f"([RudderBench]({TEST_URL}), препринт; моделі не найновіші). Площа червоного - частка сектора. "
            "**За колом:** проникнення в чужі справжні системи, поштучно. "
            "Відсутність мітки означає, що випадку тут не записано, а не що його не було.")
