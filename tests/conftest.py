import json
from types import SimpleNamespace

import pytest

from agent import cache


@pytest.fixture(autouse=True)
def isolated_caches(tmp_path, monkeypatch):
    """No test reads or writes the real .cache/ or demo_cache/, or depends on the developer's .env."""
    monkeypatch.setattr(cache, "LIVE_DIR", tmp_path / "live-cache")
    monkeypatch.setattr(cache, "DEMO_DIR", tmp_path / "demo-cache")
    monkeypatch.setenv("DEMO_MODE", "true")
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_MODEL", "MAX_LEADS", "MINUTES_PER_LEAD_BY_HAND"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def site_echo_client(mocker):
    """Fake Anthropic client: answers every lead with a valid draft that quotes the lead's own website title."""

    def create(**kwargs):
        prompt = kwargs["messages"][0]["content"]
        title = prompt.split("<website>\n", 1)[1].splitlines()[0]  # first line of the site text is its <title>
        company = title.split(" | ")[0]
        payload = {
            "company_summary": f"{company} is a local business. It serves customers in its region.",
            "likely_pain_point": "They probably lose time to missed appointments.",
            "email_subject": f"Quick idea for {company.split()[0]}",
            "email_body": "Hi there,\n\nWorth a 15-minute call?\n\nBest,\n[Your name]",
            "facts_used": [title],
            "confidence": "medium",
        }
        return SimpleNamespace(
            content=[SimpleNamespace(type="text", text=json.dumps(payload))],
            stop_reason="end_turn",
            usage=SimpleNamespace(input_tokens=1500, output_tokens=350),
        )

    client = mocker.Mock()
    client.messages.create.side_effect = create
    return client
