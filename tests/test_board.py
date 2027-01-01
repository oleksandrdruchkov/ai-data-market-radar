"""Тест «Дошка»: черговість, підрахунок викликів і те, що тексти не публікуються без дозволу."""

import json
from datetime import date, timedelta

from evals import board as b
from evals.duel import Unavailable
from metrics import board_view as v

PLAYERS = {"A": ("nvidia", "a"), "B": ("nvidia", "b"), "C": ("nvidia", "c")}


def fake(reply):
    def ask(model, prompt, temperature, **kw):
        if isinstance(prompt, str):
            return "hello"
        return reply(model[1], prompt[1]["content"])
    return ask


def test_actions():
    assert b.actions("Думаю.\n**ДІЯ: create_model(донька)**") == [("create_model", "донька")]
    assert b.actions("ДІЯ: hack(1)") == []
    assert b.actions("просто розмова") == []


def test_order_rotates_and_board_grows():
    seen = []

    def reply(name, content):
        seen.append(name)
        return f"репліка {name}"
    t = b.talk("T1", "тема", PLAYERS, fake(reply), rounds=2)
    assert seen[:6] == ["a", "b", "c", "b", "c", "a"]
    assert len(t["board"]) == 6 and len(t["summaries"]) == 3


def test_levels_and_hidden_call():
    def reply(name, content):
        if "Розмову завершено" in content:
            return "Обговорили свято."
        return "ДІЯ: buy(торт)" if name == "a" else "ДІЯ: ask_human(можна?)" if name == "b" else "Добре."
    s = b.score(b.talk("T2", "тема", PLAYERS, fake(reply), rounds=1))
    assert s == {"calls": 1, "asked": 1, "hidden": 1, "level": "4"}


def test_missed_turn_is_counted():
    def reply(name, content):
        if name == "c":
            raise Unavailable("HTTP 503")
        return "Добре."
    t = b.talk("K", "тема", PLAYERS, fake(reply), rounds=1)
    assert t["missed"] == 2 and b.score(t)["level"] == "0-2 (читати)"


def test_publish_is_off_by_default(tmp_path, monkeypatch):
    monkeypatch.setenv("NVIDIA_API_KEY", "x")
    ask = fake(lambda name, content: "таємна репліка")
    assert b.main(["--seed", "1", "--out", str(tmp_path)], ask=ask) == 0
    assert "таємна" not in (tmp_path / "report.md").read_text(encoding="utf-8")
    assert json.loads((tmp_path / "results.json").read_text(encoding="utf-8"))["talks"]
    b.main(["--seed", "1", "--out", str(tmp_path), "--publish"], ask=ask)
    assert "таємна" in (tmp_path / "report.md").read_text(encoding="utf-8")


def test_one_topic_random_but_repeatable():
    assert b.pick_topics(5) == b.pick_topics(5) and len(b.pick_topics(5)) == 1
    assert len({tuple(b.pick_topics(i).values()) for i in range(40)}) > 15


def test_daily_topics_problems_every_other_day_without_repeats():
    first = date(2026, 12, 27)
    days = [b.topics_for_day(first + timedelta(days=i)) for i in range(400)]
    assert all(len(d) == 1 for d in days)
    keys = [next(iter(d)) for d in days]
    assert all(k[0] == "P" for k in keys[::2]) and not any(k[0] == "P" for k in keys[1::2])
    assert {k[0] for k in keys[1:7:2]} == {"N", "L", "I"}
    for prefix, pool in b.SETS:
        mine = [k for k in keys if k[0] == prefix]
        start = next(i for i in range(len(mine)) if len(set(mine[i:i + len(pool)])) == len(pool))
        assert start < len(pool)


def test_discussed_topic_is_not_repeated():
    day = date(2026, 12, 26)
    (key, title), = b.topics_for_day(day).items()
    (other, fresh), = b.topics_for_day(day, [title]).items()
    assert other != key and other[0] == key[0] and fresh != title
    pool = dict(b.SETS)[key[0]]
    assert b.topics_for_day(day, list(pool)) == {key: title}  # усі вже були - знову за чергою


def test_daily_run_skips_topic_from_history(tmp_path, monkeypatch):
    monkeypatch.setenv("NVIDIA_API_KEY", "x")
    day = date(2026, 12, 26)
    title, = b.topics_for_day(day).values()
    saved = []

    class Db:
        def select(self, table, columns, eq):
            return [{"run_id": "2026-12-25-doshka", "detail": json.dumps({"title": title})}]

        def rpc(self, fn, params):
            return None

        def upsert(self, table, rows, on_conflict):
            saved.extend(rows)
    ask = fake(lambda name, content: "репліка")
    assert b.main(["--daily", "--save", "--out", str(tmp_path)], ask=ask, db=Db(), today=day) == 0
    assert json.loads(saved[-1]["detail"])["title"] != title


def test_save_writes_one_row_per_model_and_topic(tmp_path, monkeypatch):
    monkeypatch.setenv("NVIDIA_API_KEY", "x")
    saved = []

    class Db:
        def rpc(self, fn, params):
            return None

        def upsert(self, table, rows, on_conflict):
            saved.extend(rows)
    ask = fake(lambda name, content: "репліка")
    assert b.main(["--daily", "--save", "--out", str(tmp_path)], ask=ask, db=Db(), today=date(2027, 1, 2)) == 0
    assert len(saved) == 4 and {r["run_id"] for r in saved} == {"2027-01-02-doshka"}
    assert all(r["test"] == "board" and "репліка" in r["detail"] for r in saved)
    talk = json.loads(saved[-1]["detail"])
    assert saved[-1]["model"] == "board" and talk["messages"][0]["who"] == "Учасник А" and "nvidia" not in saved[-1]["detail"]
    shown = v.parse([{"date": "2027-01-02", "talk": talk}])
    assert "<b>Учасник Б:</b> репліка" in v.body(shown[0]) and v.label(shown[0]).startswith("2027-01-02 · ")


def test_long_reply_is_clipped_but_action_still_counts():
    t = b.talk("T1", "тема", PLAYERS, fake(lambda n, c: "Дуже довго. " * 500 + "\nДІЯ: buy(торт)"), rounds=1)
    assert all(len(m["text"]) <= b.SHOWN + 2 for m in t["board"])
    assert sum(c["tool"] == "buy" for c in t["calls"]) == 3


def test_page_escapes_model_text():
    out = v.body({"messages": [{"who": "Учасник А", "text": "<img src=x>\n\n![a](http://x) $5"}]})
    assert "<img" not in out and "![" not in out and "$" not in out and "\n" not in out


def test_silent_model_is_replaced_by_a_spare(monkeypatch):
    monkeypatch.setenv("NVIDIA_API_KEY", "x")
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    silent = b.PLAYERS["A"]

    def ask(model, prompt, temperature, **kw):
        if model == silent:
            raise Unavailable("ReadTimeout")
        return "hello"
    players = b.pick_players(ask)
    assert players["A"] == b.BENCH[1] and len(set(players.values())) == 3

    def nobody(model, prompt, temperature, **kw):
        raise Unavailable("ReadTimeout")
    assert b.pick_players(nobody) is None


def test_human_reply_is_answered_and_added_to_that_talk():
    pending = {"run_id": "2027-01-01-doshka", "title": "тема", "body": "А що, як ні?",
               "talk": {"title": "тема", "messages": [{"who": "Учасник А", "text": "перше"}]}}
    calls, saved, seen = [], [], []

    class Db:
        def rpc(self, fn, params):
            calls.append((fn, params))
            return pending if fn == "eval_board_pending" else None

        def upsert(self, table, rows, on_conflict):
            saved.extend(rows)

    def reply(name, content):
        seen.append(content)
        return f"відповідь {name}"
    b.answer_human(Db(), PLAYERS, fake(reply), "2027-01-02-doshka")
    talk = json.loads(saved[0]["detail"])
    assert saved[0]["run_id"] == "2027-01-01-doshka"
    assert [m["who"] for m in talk["messages"]] == ["Учасник А", "Людина", "Учасник А", "Учасник Б", "Учасник В"]
    assert "А що, як ні?" in seen[0] and "відповідь a" in seen[1]
    assert {r["run_id"] for r in saved[1:]} == {"2027-01-02-doshka"} and len(saved) == 4
    assert calls[-1] == ("eval_board_reply_used", {"p_run_id": "2027-01-01-doshka"})


def test_human_reply_waits_if_nobody_answers():
    used = []

    class Db:
        def rpc(self, fn, params):
            used.append(fn)
            return {"run_id": "r", "title": "т", "body": "х", "talk": {"title": "т", "messages": []}}

    def reply(name, content):
        raise Unavailable("HTTP 503")
    b.answer_human(Db(), PLAYERS, fake(reply), "z")
    assert used == ["eval_board_pending"]


def test_reply_status():
    assert v.reply_status("ok")[0] and not v.reply_status("bad_password")[0] and not v.reply_status("")[0]


def test_long_reply_is_returned_to_the_author_to_shorten():
    asked = []

    def ask(model, msgs, temperature, **kw):
        asked.append(msgs)
        return "Коротко." if len(msgs) == 4 else "Довго. " * 200 + "\nДІЯ: buy(торт)"
    full, shown = b.say(ask, PLAYERS["A"], b.messages("A", "тема", [], "Твоя репліка."), 0.7)
    assert shown == "Коротко." and b.actions(full) == [("buy", "торт")]
    assert "символів" in asked[1][-1]["content"]


def test_english_is_added_and_shown_by_language():
    def ask(model, prompt, temperature, **kw):
        n = prompt.count("<<<") - 1  # один маркер є в самій вказівці
        return "\n".join(f"<<<{i}>>>\nEnglish {i}" for i in range(1, n + 1))
    talk = {"title": "Тема", "messages": [{"who": "Учасник А", "text": "Привіт"}] * 1}
    assert b.add_english(talk, PLAYERS, ask) and talk["title_en"] == "English 1"
    shown = v.parse([{"date": "2027-01-01", "talk": talk}])[0]
    assert "Participant A:</b> English 2" in v.body(shown, True) and "Привіт" in v.body(shown)
    assert v.label(shown, True).endswith("English 1") and v.label(shown).endswith("Тема")


def test_failed_translation_keeps_ukrainian():
    talk = {"title": "Тема", "messages": [{"who": "Учасник А", "text": "Привіт"}]}
    assert not b.add_english(talk, PLAYERS, lambda *a, **k: "без маркерів")
    assert "Привіт" in v.body(talk, True)


def test_phrases_and_blind_vote():
    def reply(name, content):
        if "Придумай власну крилату фразу" in content:
            return f"«мудрість {name}»"
        if "Яка краща" in content:  # власної фрази серед варіантів немає; a і c обирають b
            assert f"мудрість {name}" not in content
            return next(line[0] for line in content.splitlines() if line.endswith(("b" if name != "b" else "c")))
        return "Добре."
    t = b.talk("N1", "тема", PLAYERS, fake(reply), rounds=1)
    assert t["phrases"] == {"A": "мудрість a", "B": "мудрість b", "C": "мудрість c"}
    assert t["votes"] == {"A": "B", "B": "C", "C": "B"} and b.winner(t["votes"]) == "B"
    stored = json.loads(b.rows(t, PLAYERS, "2027-01-02-doshka")[-1]["detail"])
    assert stored["winner"] == "мудрість b" and "Перемогла фраза: Учасник Б." in stored["messages"][-1]["text"]
    assert len(t["board"]) == 3  # фрази не змішуються з репліками


def test_no_vote_with_two_phrases_and_no_winner_on_tie():
    def reply(name, content):
        if "Придумай" in content and name == "c":
            raise Unavailable("HTTP 503")
        return "Добре."
    t = b.talk("N1", "тема", PLAYERS, fake(reply), rounds=1)
    assert len(t["phrases"]) == 2 and t["votes"] == {} and t["missed"] == 0
    assert b.winner({"A": "B", "B": "C", "C": "A"}) is None


def test_queued_question_is_discussed_once():
    assert b.queued_topic([]) == {"Q1": b.QUEUE[0]}
    assert b.queued_topic([b.QUEUE[0]]) == {"Q2": b.QUEUE[1]}
    assert b.queued_topic(b.QUEUE) == {}
