"""On-disk response cache: live responses in .cache/, recorded demo responses in demo_cache/."""

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIVE_DIR = ROOT / ".cache"
DEMO_DIR = ROOT / "demo_cache"


def make_key(model: str | None, system: str, messages: list) -> str:
    """Hash of model + prompts + inputs. Demo keys pass model=None so any model setting replays the recording."""
    blob = json.dumps({"model": model, "system": system, "messages": messages}, sort_keys=True)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:32]


def get(key: str, folder: Path) -> dict | None:
    path = folder / f"{key}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def put(key: str, value: dict, folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{key}.json").write_text(json.dumps(value, indent=2, ensure_ascii=False), encoding="utf-8")
