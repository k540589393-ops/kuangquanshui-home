"""Home-only route selection. No credentials, prompt or user-selected URL here."""
import json
import time
from pathlib import Path

SOURCE = {"inference_provider": "workbuddy-global", "inference_model": "deepseek-v4.1-flash",
          "inference_transport": "loopback_once"}


PAID = dict(SOURCE, inference_model="deepseek-v4.1-flash-sg")


def selected(base: Path):
    path = base / "studio_primary.json"
    if path.is_symlink():
        raise ValueError("Invalid primary configuration")
    try:
        cfg = json.loads(path.read_text(encoding="utf8"))
    except FileNotFoundError:
        return None
    if cfg not in (SOURCE, PAID):
        raise ValueError("Invalid primary configuration")
    return cfg


def enabled(base: Path) -> bool:
    return selected(base) is not None


def model_state(st, source):
    """Keep per-model 429 cooldowns, including the pre-upgrade free model's.
    Do not lift an explicit server wait or an authentication/account fault.
    """
    if not source:
        return st
    old = st.get("primary_model", SOURCE["inference_model"])
    new = source["inference_model"]
    if old == new:
        return st
    fields = ("backoff_until", "consecutive_failures", "last_error_category", "last_http_status",
              "backoff_reason", "fault_episode_started_at", "recovery_probe_count", "last_retry_after_seconds")
    if st.get("consecutive_failures") and (st.get("last_error_category") != "rate_limited"
                                            or st.get("last_retry_after_seconds")):
        return st
    saved = dict(st.get("model_cooldowns", {}))
    saved[old] = {key:st[key] for key in fields if key in st}
    st = {k:v for k,v in st.items() if k not in fields}
    st.update(saved.pop(new, {}))
    st.update(primary_model=new, model_cooldowns=saved)
    return st


def chat_deadline(base):
    path = base / ".primary_wait.json"
    if path.is_symlink():
        raise ValueError("Invalid provider cooldown")
    try:
        return float(json.loads(path.read_text(encoding="utf8"))["until"])
    except FileNotFoundError:
        return 0.0


def wait_for_studio(base):
    path = base / ".studio_state.json"
    if path.is_symlink():
        raise ValueError("Invalid studio status")
    try:
        st = json.loads(path.read_text(encoding="utf8"))
    except FileNotFoundError:
        st = {}
    st = model_state(st, selected(base))
    return (chat_deadline(base) > time.time() or
            (st.get("last_error_category") == "rate_limited" and st.get("consecutive_failures", 0) > 0))


def auxiliary_route(base: Path):
    """Do not let optional room suggestions spend a recovering primary probe."""
    source = selected(base)
    if not source:
        return []
    path = base / ".studio_state.json"
    if path.is_symlink():
        raise ValueError("Invalid studio status")
    try:
        st = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        st = {}
    st = model_state(st, source)
    if chat_deadline(base) > time.time() or st.get("consecutive_failures", 0) or st.get("backoff_until", 0) > time.time():
        raise OSError("Primary recovery pending")
    return ["--studio-global"] + ([source["inference_model"]] if source == PAID else [])
