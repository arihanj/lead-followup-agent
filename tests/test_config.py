from agent.config import get_settings


def test_defaults(monkeypatch):
    for name in ["ANTHROPIC_API_KEY", "ANTHROPIC_MODEL", "DEMO_MODE", "MAX_LEADS", "MINUTES_PER_LEAD_BY_HAND"]:
        monkeypatch.delenv(name, raising=False)
    s = get_settings()
    assert s.api_key is None
    assert s.model == "claude-haiku-5-5"
    assert s.demo_mode is True
    assert s.max_leads == 50
    assert s.minutes_per_lead_by_hand == 8


def test_overrides_and_key_hidden(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "fake-key-for-tests")
    monkeypatch.setenv("DEMO_MODE", "false")
    monkeypatch.setenv("MAX_LEADS", "5")
    s = get_settings()
    assert s.demo_mode is False
    assert s.max_leads == 5
    assert "fake-key" not in repr(s)


def test_placeholder_key_from_env_example_counts_as_no_key(monkeypatch):
    from agent.config import get_settings

    monkeypatch.setenv("ANTHROPIC_API_KEY", "your-key-here")
    assert get_settings().api_key is None
    monkeypatch.setenv("ANTHROPIC_API_KEY", "  fake-key-for-tests ")
    assert get_settings().api_key == "fake-key-for-tests"
