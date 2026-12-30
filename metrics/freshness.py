"""Позначка «станом на [дата]» для блоків, які оновлюються вручну, і попередження, коли даним понад 90 днів."""
from datetime import date

MAX_AGE_DAYS = 90


def old_data_warning(as_of, is_en: bool, today: date | None = None) -> str:
    """Лише попередження; "" - даним не понад 90 днів або дати немає."""
    note = as_of_note("x", as_of, is_en, today)
    return note[note.index("⚠️"):] if "⚠️" in note else ""


def as_of_note(what: str, as_of, is_en: bool, today: date | None = None) -> str:
    """what - назва даних мовою сторінки; as_of - дата самих даних (date або "РРРР-ММ-ДД"). Немає дати - ""."""
    try:
        d = date.fromisoformat(str(as_of)[:10])
    except ValueError:
        return ""
    old = ((today or date.today()) - d).days > MAX_AGE_DAYS
    text = f"{what}: {'as of' if is_en else 'станом на'} {d:%d.%m.%Y}."
    if old:
        text += (f" ⚠️ The data is more than {MAX_AGE_DAYS} days old." if is_en
                 else f" ⚠️ Даним понад {MAX_AGE_DAYS} днів.")
    return text
