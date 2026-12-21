from datetime import date

from collectors import free_models as fm


def test_parse_openrouter_free_only():
    payload = {"data": [
        {"id": "meta/x:free", "name": "X", "pricing": {"prompt": "0", "completion": "0"}, "context_length": 131072,
         "supported_parameters": ["tools", "temperature"], "created": 1765000000},
        {"id": "openrouter/free", "name": "Free router", "pricing": {"prompt": "0", "completion": "0"}},
        {"id": "anthropic/claude-x", "pricing": {"prompt": "0.000003", "completion": "0.000015"}},
        {"id": "no/pricing"},
        {"id": "zero/but-not-tagged", "pricing": {"prompt": "0", "completion": "0"}},
    ]}
    rows = fm.parse_openrouter(payload)
    ids = [r["model_id"] for r in rows]
    assert ids == ["meta/x:free", "openrouter/free", "zero/but-not-tagged"]
    assert rows[0]["supports_tools"] is True and rows[0]["released_on"] == "2025-12-06"
    assert rows[1]["supports_tools"] is None   # поле не дане - невідомо, а не «немає»


def test_parse_openrouter_skips_zero_token_price_with_other_charges():
    zero = {"prompt": "0", "completion": "0"}
    payload = {"data": [
        {"id": "google/lyria-4", "pricing": dict(zero, request="0.1"),
         "architecture": {"output_modalities": ["text", "audio"]}},
        {"id": "x/per-request", "pricing": dict(zero, request="0.04")},
        {"id": "x/audio-out", "pricing": zero, "architecture": {"output_modalities": ["audio"]}},
        {"id": "x/text", "pricing": dict(zero, request="0"), "architecture": {"output_modalities": ["text"]}},
    ]}
    assert [r["model_id"] for r in fm.parse_openrouter(payload)] == ["x/text"]


def test_parse_openai_list_marks_free_tier():
    rows = fm.parse_openai_list({"data": [{"id": "openai/gpt-oss-120b", "context_window": 131072}, {"object": "x"}]}, "groq")
    assert rows == [{"source": "groq", "model_id": "openai/gpt-oss-120b", "name": "openai/gpt-oss-120b",
                     "free_kind": "free_tier", "context_length": 131072, "supports_tools": None, "released_on": None}]


def test_plan_new_keeps_first_seen_and_marks_gone_only_for_answering_source():
    existing = [
        {"source": "openrouter", "model_id": "a:free", "first_seen": "2026-12-01", "active": True},
        {"source": "openrouter", "model_id": "b:free", "first_seen": "2026-12-02", "active": True},
        {"source": "groq", "model_id": "g1", "first_seen": "2026-12-03", "active": True},
    ]
    current = {"openrouter": [{"source": "openrouter", "model_id": "a:free"}, {"source": "openrouter", "model_id": "c:free"}]}
    rows, new, gone = fm.plan(current, existing, date(2026, 12, 14))
    by = {(r["source"], r["model_id"]): r for r in rows}
    assert by[("openrouter", "a:free")]["first_seen"] == "2026-12-01"           # збережено
    assert [r["model_id"] for r in new] == ["c:free"]
    assert [r["model_id"] for r in gone] == ["b:free"] and by[("openrouter", "b:free")]["active"] is False
    assert ("groq", "g1") not in by                                              # Groq не відповів - не чіпаємо


def test_plan_deduplicates_and_does_not_regone():
    existing = [{"source": "openrouter", "model_id": "old", "first_seen": "2026-12-01", "active": False}]
    rows, new, gone = fm.plan({"openrouter": [{"source": "openrouter", "model_id": "n"}, {"source": "openrouter", "model_id": "n"}]},
                              existing, date(2026, 12, 14))
    assert len([r for r in rows if r["model_id"] == "n"]) == 1 and gone == []


def test_fetch_skips_source_without_key(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    assert fm.fetch("groq") is None


# ---- сповіщення issue ----
NEW = [
    {"source": "nvidia", "model_id": "acme/chat-8b", "supports_tools": None, "context_length": 131072, "released_on": None},
    {"source": "openrouter", "model_id": "x/toolcall:free", "supports_tools": True, "context_length": 100000,
     "released_on": "2026-12-15"},
    {"source": "nvidia", "model_id": "nvidia/embed-qa-4", "supports_tools": None},
    {"source": "groq", "model_id": "whisper-large-v4", "supports_tools": None},
]


def test_alert_filters_non_chat_sorts_tools_first_and_gives_ready_lines():
    title, body = fm.alert_text(NEW, date(2026, 12, 16))
    assert title == "Нові безкоштовні моделі: 2 (2026-12-16)"
    assert "embed" not in body and "whisper" not in body
    assert body.index("x/toolcall:free") < body.index("acme/chat-8b")             # Tools ✓ першими
    assert "- `nvidia/acme/chat-8b`" in body and "- `openrouter/x/toolcall:free` (OpenRouter free" in body
    assert "extra_models" in body


def test_alert_none_when_only_non_chat_or_empty():
    assert fm.alert_text([], date(2026, 12, 16)) is None
    assert fm.alert_text(NEW[2:], date(2026, 12, 16)) is None


def test_alert_caps_long_lists():
    many = [{"source": "nvidia", "model_id": f"a/m{i}", "supports_tools": None} for i in range(40)]
    title, body = fm.alert_text(many, date(2026, 12, 16))
    assert "40" in title and "І ще 15" in body and body.count("- `nvidia/a/m") == fm.ISSUE_MAX


class FakeResp:
    def __init__(self, code):
        self.status_code = code


def test_notify_creates_issue_without_leaking_token(monkeypatch):
    calls = []
    monkeypatch.setenv("GITHUB_TOKEN", "tok-secret")
    monkeypatch.setenv("GITHUB_REPOSITORY", "o/r")
    monkeypatch.setattr(fm.requests, "post", lambda url, **kw: calls.append((url, kw)) or FakeResp(201))
    out = fm.notify(NEW, True, date(2026, 12, 16))
    assert out == "issue створено" and calls[0][0] == "https://api.github.com/repos/o/r/issues"
    assert "tok-secret" not in out and "tok-secret" not in calls[0][1]["json"]["body"]


def test_notify_skips_baseline_missing_token_and_survives_failure(monkeypatch):
    monkeypatch.setenv("GITHUB_REPOSITORY", "o/r")
    monkeypatch.setenv("GITHUB_TOKEN", "t")
    assert "базовий" in fm.notify(NEW, False, date(2026, 12, 16))                 # перший запуск: не засипати issue-ми
    monkeypatch.delenv("GITHUB_TOKEN")
    assert "немає GITHUB_TOKEN" in fm.notify(NEW, True, date(2026, 12, 16))
    monkeypatch.setenv("GITHUB_TOKEN", "t")
    monkeypatch.setattr(fm.requests, "post", lambda *a, **k: FakeResp(403))
    assert fm.notify(NEW, True, date(2026, 12, 16)) == "issue не створено: HTTP 403"

    def boom(*a, **k):
        raise fm.requests.ConnectionError("x")
    monkeypatch.setattr(fm.requests, "post", boom)
    assert fm.notify(NEW, True, date(2026, 12, 16)) == "issue не створено: ConnectionError"
