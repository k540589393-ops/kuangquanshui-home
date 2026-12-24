"""Private tool snapshots, outside the script import path."""
import base64
import fcntl
import hashlib
import json
import os
import re
import tempfile
from pathlib import Path

from home_storage import atomic_write_json


def _suite(entry):
    cases = entry.get("cases", [])
    if not isinstance(cases, list) or entry.get("case_count", len(cases)) != len(cases):
        raise ValueError("invalid_tool_cases")
    return hashlib.sha256(json.dumps(cases, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _replace(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name, path)


def _recover(base, journal, doc, tid):
    """Under the writer lock, the registry determines whether replacement committed."""
    if not journal.exists():
        return
    tx = json.loads(journal.read_text())
    current = next((t for t in doc["tools"] if t.get("id") == tid), {})
    name = tx["file"]
    if name not in [tid + suffix for suffix in (".py", ".js", ".mjs")]:
        raise ValueError("invalid_journal_path")
    target = base / "tools" / name
    if target.is_symlink():
        raise ValueError("tool_path_changed")
    old = base64.b64decode(tx["previous"], validate=True) if tx["previous"] is not None else None
    live = target.read_bytes() if target.exists() else None
    installed = live is not None and hashlib.sha256(live).hexdigest() == tx["new_digest"]
    if current == tx["after"] and installed:
        pass
    elif current == tx["before"] and (live == old or installed):
        if old is not None and hashlib.sha256(old).hexdigest()[:16] != current.get("source_sha256"):
            raise ValueError("invalid_previous_version")
        if live != old:
            if old is None:
                target.unlink()
            else:
                _replace(target, old)
    else:
        raise ValueError("tool_recovery_conflict")
    journal.unlink()


def publish(base, entry, data=None, *, expected="", restore=""):
    tid = entry["id"]
    if not re.fullmatch(r"[A-Za-z0-9_-]+", tid):
        return {"ok": False, "error": "invalid_tool_id"}
    root = base / "state" / "tool_versions" / tid
    root.mkdir(parents=True, exist_ok=True)
    root.resolve().relative_to((base / "state").resolve())
    reg = base / "tools" / "registry.json"
    with (root.parent / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        doc = json.loads(reg.read_text())
        journal = root / "pending.json"
        try:
            _recover(base, journal, doc, tid)
        except (ValueError, KeyError, TypeError, OSError):
            return {"ok": False, "error": "tool_recovery_conflict"}
        old = next((t for t in doc["tools"] if t.get("id") == tid), {})
        sha = old.get("source_sha256", "")
        versions = list(old.get("available_versions") or [])
        if data is not None:
            if sha != expected:
                return {"ok":False,"error":"tool_version_conflict"}
            head = max(int(old.get("max_revision",0)),int(old.get("revision",1 if old else 0)))
            entry["revision"] = head+1 if sha!=entry["source_sha256"] else int(old.get("revision",1))
            entry["max_revision"] = max(head,entry["revision"])
        if data is None:
            if not expected or expected != sha or restore not in versions or not re.fullmatch("[a-f0-9]{16}", restore):
                return {"ok": False, "error": "tool_version_conflict"}
            snapshot = json.loads((root / (restore + ".json")).read_text())
            entry = snapshot["entry"]
            # Older snapshots carry no digest. Validate the recorded count too.
            if snapshot.get("suite", _suite(entry)) != _suite(entry):
                return {"ok": False, "error": "tool_cases_changed"}
            entry["max_revision"] = max(int(old.get("max_revision",0)),int(old.get("revision",1)))
            data = base64.b64decode(snapshot["blob"], validate=True)
            if entry.get("id") != tid or entry.get("source_sha256") != restore or not entry.get("verified"):
                return {"ok": False, "error": "invalid_tool_snapshot"}
        dest = base / entry["file"]
        if (dest.parent != base / "tools" or dest.stem != tid or dest.is_symlink()
                or dest.suffix not in (".py", ".js", ".mjs") or (old and old["file"] != entry["file"])):
            return {"ok": False, "error": "invalid_tool_destination"}
        before = dest.read_bytes() if dest.exists() else None
        if (old and (before is None or hashlib.sha256(before).hexdigest()[:16] != sha)) or (not old and before is not None):
            return {"ok": False, "error": "tool_changed_on_disk"}
        if hashlib.sha256(data).hexdigest()[:16] != entry["source_sha256"]:
            return {"ok": False, "error": "source_changed_since_verification"}
        if old.get("verified") and not entry["verified"]:
            return {"ok": False, "error": "verified_tool_protected_save_draft_in_workspace"}
        if old.get("verified") and not restore and any(c not in entry.get("cases", []) for c in old.get("cases", [])):
            return {"ok": False, "error": "tool_cases_changed"}
        if old.get("verified") and sha != entry["source_sha256"]:
            archive = root / (sha + ".json")
            if archive.exists() and base64.b64decode(json.loads(archive.read_text())["blob"], validate=True) != before:
                return {"ok": False, "error": "tool_archive_conflict"}
            # A second verification may have added cases to the same source.
            atomic_write_json(archive, {"entry": {k: v for k, v in old.items() if k != "available_versions"},
                                        "suite": _suite(old), "blob": base64.b64encode(before).decode()})
            if base64.b64decode(json.loads(archive.read_text())["blob"], validate=True) != before:
                return {"ok": False, "error": "tool_archive_conflict"}
            versions = [sha] + versions
        entry["available_versions"] = list(dict.fromkeys(v for v in versions if v != entry["source_sha256"]))
        doc["tools"] = [t for t in doc["tools"] if t.get("id") != tid] + [entry]
        atomic_write_json(journal, {
            "file": dest.name, "before": old, "after": entry,
            "new_digest": hashlib.sha256(data).hexdigest(),
            "previous": base64.b64encode(before).decode() if before is not None else None,
        })
        try:
            _replace(dest, data)
            if dest.read_bytes() != data:
                raise OSError("tool_readback_failed")
            atomic_write_json(reg, doc)
            _recover(base, journal, json.loads(reg.read_text()), tid)
        except Exception:
            _recover(base, journal, json.loads(reg.read_text()), tid)
            raise
        return {"ok": True, "tool": {k:v for k,v in entry.items() if k!="cases"}, "verified": entry["verified"]}


def recover_tool(base, tid):
    """Resolve only a named interrupted transaction. Never re-run a script or publish a new version."""
    if not re.fullmatch(r"[A-Za-z0-9_-]+", tid):
        return {"ok": False, "error": "invalid_tool_id"}
    folder = base / "state" / "tool_versions"
    journal = folder / tid / "pending.json"
    if not journal.is_file():
        return {"ok": False, "error": "no_pending_transaction"}
    try:
        with (folder / ".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            _recover(base, journal, json.loads((base / "tools" / "registry.json").read_text()), tid)
    except (OSError, TypeError, KeyError, ValueError):
        return {"ok": False, "error": "tool_recovery_conflict"}
    return {"ok": True}
