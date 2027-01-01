"""Крилаті фрази «Дошки» на сторінці (metrics/board_view.py, sql/058)."""
from metrics import board_view as v

PHRASES = [{"who": "Крилата фраза, Учасник А", "text": "перша", "en": "first"},
           {"who": "Крилата фраза, Учасник Б", "text": "<img src=x>"}]


def test_talk_has_one_heading_before_phrases():
    talk = {"messages": [{"who": "Учасник А", "text": "репліка"}, *PHRASES]}
    out = v.body(talk)
    assert out.count("Після розмови") == 1 and out.index("репліка") < out.index("Після розмови") < out.index("перша")
    assert "Після розмови" not in v.body({"messages": talk["messages"][:1]})


def test_phrases_block_marks_winner_escapes_and_translates():
    items = v.parse_phrases([{"date": "2026-12-31", "title": "тема", "title_en": "topic", "winner": "перша",
                              "phrases": PHRASES}, {"date": "2026-12-30", "title": "без фраз", "phrases": None}])
    assert len(items) == 1
    out = v.phrases_body(items)
    assert out.count("перемогла") == 1 and "<img" not in out and "Учасник Б" in out
    english = v.phrases_body(items, True)
    assert "first" in english and "topic" in english and "winner" in english
    assert v.parse_phrases(None) == []
