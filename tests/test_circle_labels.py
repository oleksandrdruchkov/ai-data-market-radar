from metrics.circle_labels import is_upper_bound, missing_labs


def src(quote, n_out=None):
    return {"n_out": n_out, "counted": [{"quote": quote}]}


def test_upper_bound_from_quote():
    assert is_upper_bound([src("We saw this in less than 0.01% of completions.")])
    assert is_upper_bound([src("fewer than 0.002 % of turns")])


def test_measured_numbers_are_not_bounds():
    assert not is_upper_bound([src("34 severity-3-or-higher flags (0.063%)", n_out=34)])
    assert not is_upper_bound([src("GPT-6 flagged 0.063% of turns")])
    assert not is_upper_bound([src("fewer than 5 users saw it; rate 0.2%")])
    assert not is_upper_bound(None)


def test_missing_labs():
    assert missing_labs(["Anthropic"]) == ["OpenAI"]
    assert missing_labs(["Anthropic", "OpenAI"]) == []
