"""Home-only route selection. No credentials, prompt or user-selected URL here."""
import json
from pathlib import Path

SOURCE = {"inference_provider": "workbuddy-global", "inference_model": "deepseek-v4.1-flash",
          "inference_transport": "loopback_once"}


def enabled(base: Path) -> bool:
    path = base / "studio_primary.json"
    if path.is_symlink():
        raise ValueError("Invalid primary configuration")
    try:
        cfg = json.loads(path.read_text(encoding="utf8"))
    except FileNotFoundError:
        return False
    if cfg != SOURCE:
        raise ValueError("Invalid primary configuration")
    return True
