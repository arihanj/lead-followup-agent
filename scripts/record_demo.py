"""Record demo_cache/ from one fresh live run on the sample leads, so demo mode can replay it with no API key.

Usage:  python scripts/record_demo.py [--model claude-sonnet-5-5]
Needs ANTHROPIC_API_KEY in .env. Replaces demo_cache/ and clears .cache/ so every call is real.
"""

import argparse
import csv
import dataclasses
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from agent import cache, sample_server  # noqa: E402
from agent.config import get_settings  # noqa: E402
from agent.draft import draft_for_lead  # noqa: E402
from agent.fetch import fetch_site  # noqa: E402

SAMPLE_CSV = Path(__file__).resolve().parent.parent / "sample_data" / "leads.csv"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--model", default="claude-sonnet-5-5")
    args = parser.parse_args()

    settings = dataclasses.replace(get_settings(), demo_mode=False, record_demo=True, model=args.model)
    if not settings.api_key:
        sys.exit("Add ANTHROPIC_API_KEY to .env first.")
    shutil.rmtree(cache.DEMO_DIR, ignore_errors=True)
    shutil.rmtree(cache.LIVE_DIR, ignore_errors=True)
    sample_server.start()

    with open(SAMPLE_CSV, encoding="utf-8") as f:
        for lead in csv.DictReader(f):
            row = draft_for_lead(lead, fetch_site(lead["website"]), settings)
            print(f"{lead['company']:<36} {row.error or row.confidence}")
    print(f"Recorded {len(list(cache.DEMO_DIR.glob('*.json')))} responses to {cache.DEMO_DIR}")


if __name__ == "__main__":
    main()
