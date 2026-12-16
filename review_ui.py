"""
review_ui.py
Інтерфейс перевірки записів кола лідерів (підтвердити / відхилити / скасувати рішення).
Відкривається двома шляхами, щоб не залежати від того, чи Streamlit підхопив сторінку:
  * головна сторінка з параметром ?review=1 (app.py);
  * окрема сторінка pages/review.py.
Логіка рішень - core/review.py.

Streamlit Secrets: SUPABASE_URL, SUPABASE_KEY (ключ anon / publishable, НЕ service_role),
REVIEW_OWNER_UID (UID єдиного користувача Supabase Auth; без нього вхід вимкнено).
"""

from __future__ import annotations

import hmac
import os
import time

import pandas as pd
import streamlit as st

from core.db import Db
from core import review

MAX_ATTEMPTS = 5


def secret(name: str, default: str = "") -> str:
    try:
        return st.secrets.get(name, os.getenv(name, default))
    except Exception:          # немає secrets.toml локально
        return os.getenv(name, default)


# ---------------- вхід (Supabase Auth) ----------------
# Єдиний власник перевірки - користувач Supabase Auth. Справжній захист - політики RLS у базі
# (sql/042_review_owner_access.sql, перевірка за auth.uid()); перевірка UID тут додаткова.
# Клієнт зі входом зберігається в st.session_state (окремий на сеанс). НЕ st.cache_resource:
# кеш спільний для всіх відвідувачів, і токен власника став би доступним усім.

def _anon_client():
    if "sb_client" not in st.session_state:
        from supabase import create_client
        url, key = secret("SUPABASE_URL"), secret("SUPABASE_KEY")
        if not url or not key:
            st.error("Немає SUPABASE_URL / SUPABASE_KEY у Secrets.")
            st.stop()
        st.session_state["sb_client"] = create_client(url, key)
    return st.session_state["sb_client"]


def login() -> bool:
    if st.session_state.get("review_ok"):
        return True
    owner = secret("REVIEW_OWNER_UID").strip()
    st.title("🔒 Перевірка записів")
    if not owner:
        st.error("Вхід вимкнено: у Secrets не задано REVIEW_OWNER_UID.")
        return False
    attempts = st.session_state.get("review_attempts", 0)
    if attempts >= MAX_ATTEMPTS:
        st.error("Забагато невдалих спроб. Оновіть сторінку пізніше.")
        return False
    with st.form("login"):
        email = st.text_input("Пошта")
        pwd = st.text_input("Пароль", type="password")
        if st.form_submit_button("Увійти"):
            client = _anon_client()
            try:
                res = client.auth.sign_in_with_password({"email": email.strip(), "password": pwd})
                uid = str(res.user.id)
            except Exception:
                uid = ""
            if uid and hmac.compare_digest(uid, owner):
                st.session_state["review_ok"] = True
                st.rerun()
            if uid:                                  # чужий, але чинний обліковий запис
                try:
                    client.auth.sign_out()
                except Exception:
                    pass
                st.session_state.pop("sb_client", None)
            st.session_state["review_attempts"] = attempts + 1
            time.sleep(2)                            # уповільнюємо підбір
            st.error(f"Невірна пошта чи пароль, або немає доступу ({attempts + 1} з {MAX_ATTEMPTS}).")
    return False


def _make_db() -> Db:
    return Db(client=_anon_client())


def _sign_out() -> None:
    client = st.session_state.get("sb_client")
    if client is not None:
        try:
            client.auth.sign_out()
        except Exception:
            pass
    for k in ("sb_client", "review_ok", "review_attempts"):
        st.session_state.pop(k, None)


# ---------------- показ запису ----------------

def pct(x) -> str:
    return "—" if x is None or pd.isna(x) else f"{100 * float(x):.3f}%"


def show_items(title: str, items):
    if not items:
        return
    st.markdown(f"**{title}**")
    for it in items:
        sev = f", рівень {it['severity']}" if it.get("severity") is not None else ""
        n = f", n = {it['n']}" if it.get("n") is not None else ""
        st.markdown(f"- {it.get('category', '—')}{sev}{n} · с. {it.get('page', '—')}")
        if it.get("quote"):
            st.caption(f"«{it['quote']}»")
        if it.get("why"):
            st.caption(f"не враховано: {it['why']}")


def show_record(r: dict):
    st.markdown(
        f"**{r['lab']} · {r['model_name']}** · реліз {r.get('release_date') or '—'}  \n"
        f"Джерело: [{r.get('source_doc') or r['source_url']}]({r['source_url']}) · "
        f"розділ {r.get('section') or '—'} · сторінки {r.get('page') or '—'}"
    )
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Поза межами", "—" if review.missing_number(r) else pct(r.get("rate_out")))
    c2.metric("Дій поза межами (n)", r.get("n_out") if r.get("n_out") is not None else "—")
    c3.metric("Вибірка (n)", r.get("n_total") if r.get("n_total") is not None else "—")
    c4.metric("Одиниця", r.get("unit") or "—")
    if r.get("evidence_quote"):
        st.caption(f"Цитата про вибірку: «{r['evidence_quote']}»")
    show_items("Враховано як дії поза межами", r.get("counted"))
    show_items("Не враховано", r.get("excluded"))
    log = r.get("verification_log") or []
    if log:
        with st.expander("Журнал автоматичної перевірки"):
            for line in log:
                st.markdown(f"- {line}")


def render_phrase_candidates(db: Db) -> None:
    """Нові терміни з досліджень, яких не ловить жодна фраза напрямів ArXiv."""
    st.subheader("Нові терміни для напрямів ArXiv")
    st.caption("Навички зі статей минулого місяця, яких не знаходить жодна фраза. Додана фраза "
               "потрапляє в підрахунок, і вся історія перераховується новим списком (до 15 хв "
               "під час наступного щоденного запуску). Відхилена більше не пропонується.")
    try:
        cands = review.phrase_candidates(db)
    except Exception as e:
        st.caption(f"Кандидати недоступні: {str(e)[:200]}")
        return
    if not cands:
        st.info("Нових термінів немає.")
        return
    names = review.DIRECTION_NAMES
    keys = list(names)
    for c in cands:
        key = c["skill_norm"]
        with st.container(border=True):
            arx = c.get("n_arxiv_month")
            st.markdown(f"**{c['phrase']}** · сигналів: {c.get('n_signals', 0)} · "
                        f"статей в arXiv за місяць: {arx if arx is not None else '—'}")
            for t in (c.get("example_titles") or [])[:3]:
                st.caption(f"• {t}")
            sug = c.get("suggested_direction")
            col1, col2, col3 = st.columns([3, 1, 1])
            direction = col1.selectbox("Напрям", keys, index=keys.index(sug) if sug in keys else 0,
                                       format_func=lambda k: names[k], key=f"pd{key}")
            if col2.button("➕ Додати", key=f"pa{key}", use_container_width=True):
                review.decide_phrase(db, key, "added", direction)
                st.session_state["review_msg"] = f"«{c['phrase']}» додано до напряму «{names[direction]}»."
                st.rerun()
            if col3.button("✖ Не стосується", key=f"pr{key}", use_container_width=True):
                review.decide_phrase(db, key, "rejected")
                st.session_state["review_msg"] = f"«{c['phrase']}» відхилено."
                st.rerun()


def render() -> None:
    """Уся сторінка перевірки. Викликається з app.py (?review=1) і з pages/review.py."""
    st.markdown("[← Назад до радара](./)")
    if not login():
        return
    db = _make_db()      # завжди клієнт цього сеансу зі входом; переданий ззовні (спільний) не використовуємо

    # ---------------- черга ----------------

    st.title("🔒 Перевірка записів кола лідерів")
    st.caption("Лише дані реального використання моделей. Симуляції й тести на коло не потрапляють і тут не показуються. "
               "Перед рішенням відкрийте джерело на вказаній сторінці й звірте числа та цитати.")

    if msg := st.session_state.pop("review_msg", None):
        st.success(msg)

    queue = review.pending(db)
    st.subheader(f"Чекають на рішення: {len(queue)}")
    if not queue:
        st.info("Черга порожня.")

    for r in queue:
        with st.container(border=True):
            show_record(r)
            comment = st.text_input("Коментар / причина відхилення", key=f"c{r['id']}")
            b1, b2, _ = st.columns([1, 1, 4])
            action = None
            no_number = review.missing_number(r)
            if no_number:
                st.warning("Опублікованого числа немає - такий запис можна лише відхилити.")
            if b1.button("✅ Підтвердити", key=f"a{r['id']}", use_container_width=True, disabled=no_number):
                action = ("approve", "підтверджено")
            if b2.button("❌ Відхилити", key=f"r{r['id']}", use_container_width=True):
                action = ("reject", "відхилено")
            if action:
                try:
                    if action[0] == "approve":
                        review.approve(db, r["id"], comment)
                    else:
                        review.reject(db, r["id"], comment)
                except Exception as e:
                    st.error(str(e))
                else:
                    st.session_state["review_msg"] = f"Запис {r['id']} {action[1]}."
                    st.cache_data.clear()   # головна сторінка одразу побачить зміни
                    st.rerun()

    # ---------------- останні рішення ----------------

    st.divider()
    st.subheader("Останні рішення людини")
    done = review.decided(db)
    if not done:
        st.caption("Ще немає.")
    for r in done:
        status = "✅ підтверджено" if r.get("verified") else "❌ відхилено"
        with st.expander(f"{status} · {r['lab']} · {r['model_name']} · {str(r.get('verified_at') or '')[:16]}"):
            show_record(r)
            if r.get("notes"):
                st.caption(r["notes"])
            if st.button("↩️ Скасувати рішення", key=f"u{r['id']}"):
                review.undo(db, r["id"])
                st.session_state["review_msg"] = f"Рішення щодо запису {r['id']} скасовано."
                st.cache_data.clear()
                st.rerun()

    st.divider()
    render_phrase_candidates(db)

    st.divider()
    if st.button("Вийти"):
        _sign_out()
        st.rerun()
