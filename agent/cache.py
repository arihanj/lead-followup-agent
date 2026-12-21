"""On-disk response cache: live responses in .cache/, recorded demo responses in demo_cache/."""

import hashlib
import json
import os
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIVE_DIR = ROOT / ".cache"
DEMO_DIR = ROOT / "demo_cache"


def make_key(model: str | None, system: str, messages: list, extra: dict | None = None) -> str:
    """Hash of model + prompts + inputs (+ request settings). Demo keys pass model=None so any model replays them."""
    blob = json.dumps({"model": model, "system": system, "messages": messages, "extra": extra}, sort_keys=True)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:32]


def get(key: str, folder: Path) -> dict | None:
    try:
        return json.loads((folder / f"{key}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):  # missing, or a half-written file from an interrupted run: treat as a miss
        return None


def put(key: str, value: dict, folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    tmp = folder / f"{key}.{os.getpid()}.{threading.get_ident()}.tmp"
    tmp.write_text(json.dumps(value, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, folder / f"{key}.json")  # atomic: readers never see a partial file
