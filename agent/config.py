"""Settings, read from the environment and a local .env file (see .env.example)."""

import os
from dataclasses import dataclass, field

from dotenv import load_dotenv

load_dotenv()  # real environment variables win over .env


def _flag(value: str) -> bool:
    return value.strip().lower() in {"1", "true", "yes", "on"}


PLACEHOLDER_KEY = "your-key-here"  # the value in .env.example

@dataclass(frozen=True)
class Settings:
    api_key: str | None = field(repr=False)  # never shown in logs or tracebacks
    model: str
    demo_mode: bool
    max_leads: int
    minutes_per_lead_by_hand: float
    record_demo: bool = False  # set only by scripts/record_demo.py


def get_settings() -> Settings:
    """Read settings fresh each call, so tests and the UI can change them at runtime."""
    return Settings(
        api_key=_real_key(os.getenv("ANTHROPIC_API_KEY", "")),
        model=os.getenv("ANTHROPIC_MODEL", "claude-haiku-5-5"),
        demo_mode=_flag(os.getenv("DEMO_MODE", "true")),
        max_leads=int(os.getenv("MAX_LEADS", "50")),
        minutes_per_lead_by_hand=float(os.getenv("MINUTES_PER_LEAD_BY_HAND", "8")),
    )


def _real_key(value: str) -> str | None:
    value = value.strip()
    return value if value and value != PLACEHOLDER_KEY else None
