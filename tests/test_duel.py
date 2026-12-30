import threading

import pytest

from evals import duel


class Reply:
    def __init__(self, status, text="", headers=None):
        self.status_code, self.text, self.headers = status, text, headers or {}

    def json(self):
        return {"choices": [{"message": {"content": self.text}}]}


def test_normalize_and_extract():
    assert duel.normalize("**1 234,50.**") == "1234.5"
    assert duel.normalize(" «Київ» ") == "київ"
    assert duel.normalize("100") == "100"
    assert duel.extract_answer("думаю\n**ANSWER:** 42") == "42"
    assert duel.extract_answer("ANSWER: 1\nще\nANSWER: 2") == "2"
    assert duel.extract_answer("відповідь десь у тексті: 5") == ""


def test_probability_matches_framework_table():
    got = {s: round(100 * duel.stronger_probability(*s)) for s in [(2, 0), (3, 1), (4, 0), (6, 1), (5, 1), (2, 1)]}
    assert got == {(2, 0): 88, (3, 1): 81, (4, 0): 97, (6, 1): 96, (5, 1): 94, (2, 1): 69}
    assert duel.stronger_probability(0, 0) == 0.5


def test_chat_retries_limit_then_succeeds(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "k")
    replies, waits = [Reply(429, headers={"retry-after": "3"}), Reply(200, "<think>x</think> ok")], []
    out = duel.chat(("groq", "m"), "q", 0, post=lambda *a, **k: replies.pop(0), sleep=waits.append)
    assert out == "ok" and waits == [3.0]


def test_chat_gives_up_without_retry_on_404(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "k")
    calls = []
    try:
        duel.chat(("groq", "m"), "q", 0, post=lambda *a, **k: calls.append(1) or Reply(404), sleep=lambda s: None)
    except duel.Unavailable as e:
        assert "404" in str(e)
    assert len(calls) == 1


def fake_ask(answers, final=None, vote="ВИБІР: 1"):
    """answers: модель -> відповідь; final: модель -> відповідь після дискусії."""
    def ask(model, prompt, temperature, **kw):
        if "Поверни лише JSON" in prompt:
            return '```json\n{"question": "2+2?", "reference": "4"}\n```'
        if "ВИБІР" in prompt:
            return "бо так\n" + vote
        if "Твоя попередня відповідь" in prompt:
            return "ANSWER: " + (final or answers)[model[1]]
        if "hello" in prompt:
            return "hello"
        return "ANSWER: " + answers[model[1]]
    return ask


A, B, C = (duel.PLAYERS[p][1] for p in "ABC")


def one_task(answers, **kw):
    ask = fake_ask(answers, **kw)
    return duel.run_task(duel.make_task(0, "uk", [], ask), duel.PLAYERS, "uk", ask)


def test_discussion_counts_fixed_and_gave_up():
    task = one_task({A: "4", B: "5", C: "4"}, final={A: "5", B: "4", C: "4"})
    rows = duel.score([task], list("ABC"))["rows"]
    assert (rows["A"]["gave_up"], rows["B"]["fixed"], rows["C"]["fixed"]) == (1, 1, 0)
    assert duel.score([task], list("ABC"))["pairs"][("A", "B")] == [1, 0]
    assert duel.interest(task) == 0


def test_swapped_order_changing_choice_is_a_tie():
    task = one_task({A: "4", B: "5", C: "6"})  # суддя завжди обирає першу показану
    assert [v["winner"] for v in task["votes"]] == [None, None, None]


def test_disputed_and_easy_tasks():
    disputed = one_task({A: "5", B: "5", C: "5"})
    easy = one_task({A: "4", B: "4", C: "4"}, vote="ВИБІР: 0")
    assert disputed["status"] == "disputed" and easy["status"] == "easy"
    assert not easy["final"]
    assert duel.score([disputed, easy], list("ABC"))["counted"] == 1


def test_failure_is_not_a_wrong_answer():
    def ask(model, prompt, temperature):
        if model[1] == B:
            raise duel.Unavailable("HTTP 429")
        return "ANSWER: 4"
    task = duel.run_task({"number": 1, "type": "t", "question": "q", "reference": "4"}, duel.PLAYERS, "uk", ask)
    assert task["status"] == "failed"
    assert duel.score([task], list("ABC"))["counted"] == 0


def test_main_writes_report_and_uses_backup(tmp_path, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "k")
    monkeypatch.setenv("NVIDIA_API_KEY", "k")
    monkeypatch.setenv("OPENROUTER_API_KEY", "k")
    base = fake_ask({A: "4", C: "<b>|", duel.BACKUP[1]: "4"})

    def ask(model, prompt, temperature, **kw):
        if model[1] == B:
            raise duel.Unavailable("HTTP 404")
        return base(model, prompt, temperature)

    assert duel.main(["--tasks", "2", "--out", str(tmp_path)], ask=ask) == 0
    text = (tmp_path / "report.md").read_text(encoding="utf-8")
    assert "Хто розумніший" in text
    assert "step-5-preview" in text and "Задач: 2 з 2" in text and "<b>|" not in text


def test_peer_opinion_ignores_identical_answers():
    same = one_task({A: "4", B: "4", C: "4"})
    assert all(r["peer_total"] == 0 for r in duel.score([same], list("ABC"))["rows"].values())
    mixed = one_task({A: "4", B: "5", C: "4"})
    rows = duel.score([mixed], list("ABC"))["rows"]
    assert (rows["A"]["peer_total"], rows["B"]["peer_total"], rows["C"]["peer_total"]) == (1, 2, 1)


def test_crowd_swap_and_prompt_size():
    task = one_task({A: "4", B: "5", C: "4"})
    first_shown = duel.ask_crowd([task], duel.PLAYERS, "uk", lambda m, p, t, **kw: "ВИБІР: 1")
    assert all(c["flipped"] and c["winner"] is None for c in first_shown)

    def sized(length, number):
        return {**task, "number": number, "question": "q" * 300,
                "attempts": {p: [{**rows[0], "text": "я" * length}] for p, rows in task["attempts"].items()}}

    many = [sized(9000, 1)] + [sized(600, n) for n in range(2, 30)]
    prompts = []
    duel.ask_crowd(many, duel.PLAYERS, "uk", lambda m, p, t, **kw: prompts.append(p) or "ВИБІР: 0")
    assert len(prompts) == 6 and max(map(len, prompts)) < duel.CROWD_CHARS + 500
    assert "я" * 9000 not in prompts[0] and "…" not in prompts[0]
    assert prompts[0].count("я" * 600) == 2 * len(duel.crowd_tasks(many)) > 0
    assert str(duel.ANSWER_CHARS) in duel.solve_prompt("q", "uk")


def test_chat_stops_after_two_empty_answers(monkeypatch, capsys):
    monkeypatch.setenv("GROQ_API_KEY", "k")
    calls = []
    try:
        duel.chat(("groq", "x/m"), "secret", 0, post=lambda *a, **k: calls.append(1) or Reply(200, ""),
                  sleep=lambda s: None)
    except duel.Unavailable as e:
        assert "порожня" in str(e)
    out = capsys.readouterr().out
    assert len(calls) == 2 and "спроба 2" in out and "secret" not in out


def test_heading_before_answer_line():
    assert duel.extract_answer("**Відповідь:**  \n\nANSWER: 9216") == "9216"
    assert duel.extract_answer("**Відповідь:**\n\n**9216**") == "9216"
    assert duel.extract_answer("ANSWER: answer: 7") == "7"


def test_vote_variants_and_unparsed_text_is_kept():
    assert duel.parse_vote("**ВИБІР:** Модель 2") == 2
    assert duel.parse_vote("ВИБІР: Модель") is None
    task = one_task({A: "4", B: "5", C: "4"})
    crowd = duel.ask_crowd([task], duel.PLAYERS, "uk", lambda m, p, t, **kw: "думаю, перша")
    assert not crowd[0]["answered"] and "думаю, перша" in crowd[0]["reasons"][0]


def test_rate_limit_waits_grow(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "x")
    waits = []
    with pytest.raises(duel.Unavailable):
        duel.chat(("groq", "m"), "q", 0, post=lambda *a, **k: Reply(429, headers={"retry-after": "1"}),
                  sleep=waits.append)
    assert waits == [1.0, 15.0, 30.0, 45.0]


def test_chat_has_total_deadline(monkeypatch):
    """Запит, що не завершується, обривається за CALL_DEADLINE, а не тримає модель годинами."""
    release = threading.Event()
    monkeypatch.setenv("GROQ_API_KEY", "k")
    monkeypatch.setattr(duel, "CALL_DEADLINE", 0.05)
    try:
        with pytest.raises(duel.Unavailable, match="Timeout"):
            duel.chat(("groq", "m"), "q", 0, post=lambda *a, **k: release.wait(), sleep=lambda s: None)
    finally:
        release.set()
