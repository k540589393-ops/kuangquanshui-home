"""工作室专用的草稿、决定和最近经历。"""
from __future__ import annotations

from collections import deque
import json
import os
from pathlib import Path

from home_storage import atomic_write_json

DATA_DIR = Path(__file__).resolve().parents[2] / "data"


def append_jsonl(path: Path, obj: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(obj, ensure_ascii=False) + "\n")
        f.flush()
        os.fsync(f.fileno())


def read_jsonl(path: Path, limit: int = 12) -> list[dict]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as stream:
        lines = deque((line for line in stream if line.strip()), maxlen=limit)
    out = []
    for line in lines:
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            pass
    return out


def load_active_project(data_dir: Path | None = None) -> dict:
    p = (data_dir or DATA_DIR) / "active_project.json"
    if not p.exists():
        return {}
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {}


def shelved_projects(base: Path) -> dict:
    path = base / "works" / "shelved_projects.json"
    if not path.exists():
        return {}
    saved = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(saved, dict) or any(not isinstance(p, dict) or p.get("id") != pid
                                          for pid, p in saved.items()):
        raise ValueError("shelved_projects_unreadable")
    return saved


def switch_project(base: Path, old: dict, new: dict) -> None:
    # Preserve the outgoing draft before switching. Never discard the incoming copy first.
    saved = shelved_projects(base)
    path = base / "works" / "shelved_projects.json"
    if old:
        saved[old["id"]] = old
        atomic_write_json(path, saved)
    save_active_project(new, base)
    if new and new["id"] in saved:
        del saved[new["id"]]
        atomic_write_json(path, saved)


def save_active_project(project: dict, data_dir: Path | None = None) -> None:
    p = (data_dir or DATA_DIR) / "active_project.json"
    if not project:
        if p.exists():
            p.unlink()
        return
    atomic_write_json(p, project)
