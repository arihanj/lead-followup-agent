"""Dollar cost of a call from its token usage and pricing.yaml."""

from functools import lru_cache
from pathlib import Path

import yaml

PRICING_FILE = Path(__file__).resolve().parent.parent / "pricing.yaml"


@lru_cache(maxsize=1)
def prices() -> dict:
    return yaml.safe_load(PRICING_FILE.read_text(encoding="utf-8"))


def cost_usd(model: str, input_tokens: int, output_tokens: int) -> float | None:
    """Cost of one call in US dollars, or None if the model is not in pricing.yaml."""
    price = prices().get(model)
    if price is None:
        return None
    return (input_tokens * price["input"] + output_tokens * price["output"]) / 1_000_000


# Per-lead sizing from the project plan (~1,500 input / ~350 output tokens). Swap in real averages after a run.
EST_INPUT_TOKENS = 1500
EST_OUTPUT_TOKENS = 350
CONFIRM_OVER_LEADS = 20  # live runs bigger than this show an estimate and ask first


def estimate_run_usd(model: str, n_leads: int) -> float | None:
    """Rough cost of drafting n_leads, before running. None if the model is not in pricing.yaml."""
    return cost_usd(model, n_leads * EST_INPUT_TOKENS, n_leads * EST_OUTPUT_TOKENS)
