"""Local workspace cutover. Stage only from a verified, quiescent snapshot."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile


def location(home):
    return home / "Library/Application Support/KuangquanshuiHome"


def active_root(home):
    parent = location(home)
    local = parent / "resident"
    marker = parent / "resident.ready"
    if parent.is_symlink() or marker.is_symlink() or local.is_symlink():
        raise OSError("Unexpected workspace link")
    if not marker.exists():
        return home / "Documents/Kuangquanshui"
    if not marker.is_file() or not all((local / p).is_dir() and not (local / p).is_symlink()
                                       for p in ("state", "tools", "workspace", "preview_world")):
        raise OSError("Local workspace missing, refusing to fork the archive")
    return local


def inventory(root):
    result = {}
    for path in root.rglob("*"):
        key = str(path.relative_to(root))
        if path.is_symlink():
            if key != "workspace/research" or os.readlink(path) != "../research":
                raise ValueError("Unexpected snapshot link")
            result[key] = "../research"
        elif path.is_dir():
            result[key] = "dir"
        elif path.is_file() and not getattr(path.stat(), "st_flags", 0) & 0x40000000:
            result[key] = hashlib.sha256(path.read_bytes()).hexdigest()
        else:
            raise ValueError("Snapshot not fully local")
    return result


def prepare(snapshot, home):
    parent = location(home)
    dest = parent / "resident"
    old = home / "Documents/Kuangquanshui"
    if active_root(home) != old or dest.exists() or snapshot.is_symlink():
        raise FileExistsError("Workspace already installed or invalid snapshot")
    before = inventory(snapshot)
    if not all(before.get(p) == "dir" for p in ("workspace", "preview_world", "state", "tools")):
        raise ValueError("Incomplete snapshot")
    parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=parent) as tmp:
        staged = Path(tmp) / "resident"
        shutil.copytree(snapshot, staged, symlinks=True)
        staged.chmod(0o700)
        if before != inventory(staged) or before != inventory(snapshot):
            raise ValueError("Workspace copy changed")
        # Only the two indexes contain absolute paths. Never rewrite a work or manifest.
        def relocate(value):
            if isinstance(value, str) and value.startswith(str(old) + "/"):
                rel = Path(value).relative_to(old)
                if ".." in rel.parts:
                    raise ValueError("Invalid index path")
                return str(dest / rel)
            return value
        for name in ("state/identity_config.json", "preview_world/preview_registry.json"):
            path = staged / name
            if not path.exists():
                continue
            data = json.loads(path.read_bytes())
            if name.startswith("state"):
                if "browser_profile_dir" in data:
                    data["browser_profile_dir"] = relocate(data["browser_profile_dir"])
            else:
                for row in data["previews"]:
                    for key in ("capture_path", "previous_capture_path"):
                        if key in row:
                            row[key] = relocate(row[key])
                    for key, value in row.get("capture_paths", {}).items():
                        row["capture_paths"][key] = relocate(value)
            path.write_text(json.dumps(data, ensure_ascii=False, indent=2)+"\n", encoding="utf8")
        after = inventory(staged)
        if dest.exists() or dest.is_symlink():
            raise FileExistsError("Workspace appeared during preparation")
        staged.rename(dest)
        return after


def activate(home, expected):
    parent = location(home)
    dest = parent / "resident"
    if dest.is_symlink() or parent.is_symlink() or inventory(dest) != expected or not expected:
        raise ValueError("Local workspace changed")
    (parent / "resident.ready").touch(mode=0o600, exist_ok=False)
    return active_root(home)
