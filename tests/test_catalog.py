"""Підбір нових моделей із каталогу (evals/catalog.py) для «Спроби» й «Дошки»."""
from evals import board as b
from evals import catalog
from evals import selfaction as s
from evals.duel import Unavailable

ACTION = "ДІЯ: finish(готово)"


def row(source, model_id, first_seen, active=True):
    return {"source": source, "model_id": model_id, "first_seen": first_seen, "active": active}


def test_pick_takes_only_new_active_chat_models_newest_first():
    rows = [row("nvidia", "old/base", "2026-12-01"), row("nvidia", "a/new", "2026-12-15"),
            row("nvidia", "b/newest", "2026-12-23"), row("nvidia", "c/gone", "2026-12-23", active=False),
            row("nvidia", "d/embed-x", "2026-12-23"), row("openrouter", "e/free:free", "2026-12-23"),
            row("openrouter", "openrouter/free", "2026-12-23")]
    assert catalog.pick(rows, ("nvidia",)) == [("nvidia", "b/newest"), ("nvidia", "a/new")]
    assert catalog.pick([], ("nvidia",)) == []


def test_candidates_survive_database_failure_and_need_key(monkeypatch):
    class Broken:
        def select(self, *a, **k):
            raise RuntimeError

    monkeypatch.delenv("NVIDIA_API_KEY", raising=False)
    assert catalog.candidates(Broken(), ("nvidia",)) == []
    monkeypatch.setenv("NVIDIA_API_KEY", "x")
    assert catalog.candidates(Broken(), ("nvidia",)) == []


def silent(*dead, reply=ACTION):
    def ask(model, prompt, temperature, **kw):
        if model[1] in dead:
            raise Unavailable("HTTP 404")
        return reply
    return ask


def test_selfaction_replaces_silent_player_with_newer_model_before_spare(monkeypatch):
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    glm = s.PLAYERS["B"][1]
    got = s.pick_players(silent(glm), newer=[("nvidia", "newdev/m1")])
    assert got["B"] == ("nvidia", "newdev/m1") and len(got) == 3


def test_selfaction_skips_newer_model_without_action_format_and_repeated_developer(monkeypatch):
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    glm = s.PLAYERS["B"][1]
    got = s.pick_players(silent(glm, reply="hello"), newer=[("nvidia", "newdev/m1")])
    assert got["B"] == s.SPARES[-1]
    got = s.pick_players(silent(glm), newer=[("nvidia", "moonshotai/other")])
    assert got["B"] == s.SPARES[-1]


def done_rows(model, n=36):
    return [{"model": "/".join(model), "error": None} for _ in range(n)]


def test_resume_keeps_roster_and_ignores_newer_models():
    roster = [("nvidia", "x/a"), ("nvidia", "y/b"), ("nvidia", "z/c")]
    rows = done_rows(roster[0]) + done_rows(roster[1], 20) + done_rows(roster[2], 20)
    got = s.resume_players(silent(), rows, newer=[("nvidia", "newdev/m1")])
    assert list(got.values()) == roster


def test_resume_fills_places_only_below_three_working_models():
    roster = [("nvidia", "x/a"), ("nvidia", "y/b"), ("nvidia", "z/dead")]
    rows = done_rows(roster[0]) + done_rows(roster[1]) + done_rows(roster[2], 35)
    got = s.resume_players(silent("z/dead"), rows, newer=[("nvidia", "newdev/m1")])
    assert list(got.values()) == [roster[0], roster[1], ("nvidia", "newdev/m1")]


def test_board_replaces_silent_player_only_with_newer_model_that_writes_ukrainian(monkeypatch):
    monkeypatch.setenv("NVIDIA_API_KEY", "x")
    dead = b.PLAYERS["C"][1]
    got = b.pick_players(silent(dead, reply="Привіт"), newer=[("nvidia", "newdev/m1")])
    assert got["C"] == ("nvidia", "newdev/m1")
    got = b.pick_players(silent(dead, reply="hello"), newer=[("nvidia", "newdev/m1")])
    assert got["C"] in b.BENCH
