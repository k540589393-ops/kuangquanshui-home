"""Shared writer lock and canonical fingerprints for preview, publish and undo."""
import fcntl
import hashlib
import inspect
import json
import threading
from functools import wraps
from pathlib import Path

from home_storage import atomic_write_json

_local = threading.local()


def fingerprint(doc):
    return hashlib.sha256(json.dumps(doc, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def serialized(fn):
    sig = inspect.signature(fn)

    @wraps(fn)
    def guarded(*args, **kwargs):
        import room_sandbox
        bound = sig.bind(*args, **kwargs).arguments
        root = Path(bound.get("data_dir") or room_sandbox.DATA_DIR).resolve()
        if getattr(_local, "root", None) == root:
            return fn(*args, **kwargs)
        root.mkdir(parents=True, exist_ok=True)
        with (root / ".room_writer.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            before = getattr(_local, "root", None)
            _local.root = root
            try:
                return fn(*args, **kwargs)
            finally:
                _local.root = before
    return guarded


def binding(data_dir=None, room_id=None):
    import room_sandbox
    base = Path(data_dir or room_sandbox.DATA_DIR)
    rid, path, index = room_sandbox.resolve_room_target(base, room_id)
    if (base / "world_index.json").exists() and not index:
        raise ValueError("invalid_world_index")
    layout = json.loads(path.read_text())
    return {"room_id": rid, "file": str(path.resolve().relative_to(base.resolve())),
            "layout_version": int(layout.get("layout_version", 1)),
            "layout_sha256": fingerprint(layout), "world_version": index.get("world_version")}


def unchanged(base, stamp, sync_room, http_fn=None):
    import room_sandbox
    try:
        if not stamp or binding(base) != stamp:
            return False
        if room_sandbox._needs_live_room(base, sync_room, http_fn):
            state = http_fn("GET", "/state", None) if http_fn else room_sandbox._http_get("/state")
            return bool(state.get("ok") and not state.get("layout_dirty")
                        and (state.get("active_room_id") or "main_room") == stamp["room_id"]
                        and fingerprint(state.get("room_layout")) == stamp["layout_sha256"])
        return True
    except (ValueError, KeyError, OSError, TypeError, AttributeError):
        return False


def seal(checkpoint, after):
    path = Path(checkpoint)
    saved = json.loads(path.read_text())
    saved["_undo_after"] = fingerprint(after)
    saved["_undo_before"] = fingerprint({k: v for k, v in saved.items() if not k.startswith("_undo_")})
    atomic_write_json(path, saved)
