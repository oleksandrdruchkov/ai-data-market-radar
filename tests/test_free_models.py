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
