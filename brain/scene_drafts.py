#!/usr/bin/env python3
"""
《矿泉水的家》探索性场景草稿管理与调试工具 (Scene Drafts Continuity & Placement Trial)

职责：
  - 将 `data/works/scene_drafts/` 下的草稿（含既有历史草稿）纳入持久索引，跨心跳、跨重启可检索、读回与比较版本差异。
  - 严格区分「模型本身是否合法（编译/体素数/尺寸）」与「房间摆放位置是否冲突（碰撞对象/可达性）」。
  - 提供独立看模型（model_only 预览，不受房间占地冲突阻塞）与房间占地/试摆查询（绝不擅自挪动已有家具或自动安装）。
"""
from __future__ import annotations

import datetime
import difflib
import hashlib
import json
import re
from pathlib import Path

import dev_lab
import room_sandbox
from home_storage import atomic_write_json


def _now_iso() -> str:
    return datetime.datetime.now().isoformat(timespec="seconds")


def _sha16(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _drafts_dir(data_dir: Path | None = None) -> Path:
    base = data_dir or room_sandbox.DATA_DIR
    d = base / "works" / "scene_drafts"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _load_index(data_dir: Path | None = None) -> dict:
    idx_path = _drafts_dir(data_dir) / "index.json"
    if idx_path.exists():
        try:
            d = json.loads(idx_path.read_text(encoding="utf-8"))
            if isinstance(d, dict) and isinstance(d.get("drafts"), dict):
                return d
        except Exception:
            pass
    return {"drafts": {}}


def _save_index(idx: dict, data_dir: Path | None = None) -> None:
    atomic_write_json(_drafts_dir(data_dir) / "index.json", idx)


def _strip_draft_header(raw: str) -> str:
    lines = raw.splitlines()
    out = []
    header = True
    for ln in lines:
        if header and (ln.startswith("# Exploratory scene draft") or ln.startswith("# Decision:")):
            continue
        header = False
        out.append(ln)
    return "\n".join(out).strip()


def _extract_collision_summary(prev: dict) -> tuple[str, str]:
    if not isinstance(prev, dict):
        return "", ""
    err = str(prev.get("error") or prev.get("reason") or "")
    col = prev.get("collision") if isinstance(prev.get("collision"), dict) else prev
    blocker = str(col.get("colliding_item") or col.get("blocked_by") or "")
    if not blocker and col.get("conflicts"):
        blocker = str(col["conflicts"][0].get("item_id") or "")
    if not blocker and err:
        m = re.search(r"['\"]([a-zA-Z0-9_-]+)['\"]", err)
        if m:
            blocker = m.group(1)
    return blocker, err


def record_scene_draft(
    draft_id: str,
    code: str,
    name: str = "",
    grid: list[int] | None = None,
    footprint: list[int] | None = None,
    decision_id: str = "",
    goal_id: str = "",
    model_ok: bool = False,
    voxel_count: int = 0,
    placement_ok: bool = False,
    error_stage: str = "",
    error_message: str = "",
    colliding_item: str = "",
    data_dir: Path | None = None,
) -> dict:
    ddir = _drafts_dir(data_dir)
    safe_id = re.sub(r"[^a-z0-9_]", "_", str(draft_id).lower()).strip("_") or "scene_draft"
    draft_path = ddir / f"{safe_id}.py"
    ver_dir = ddir / ".versions"
    ver_dir.mkdir(parents=True, exist_ok=True)

    clean_code = code.strip()
    sha = _sha16(clean_code)
    idx = _load_index(data_dir)
    prev_rec = idx["drafts"].get(safe_id, {})

    # Archive previous code version if content changed
    if draft_path.exists():
        old_clean = _strip_draft_header(draft_path.read_text(encoding="utf-8"))
        old_sha = _sha16(old_clean)
        if old_clean and old_sha != sha:
            (ver_dir / f"{safe_id}_{old_sha}.py").write_text(old_clean + "\n", encoding="utf-8")

    draft_path.write_text(
        f"# Exploratory scene draft (not installed)\n# Decision: {decision_id}\n{clean_code}\n",
        encoding="utf-8",
    )
    (ver_dir / f"{safe_id}_{sha}.py").write_text(clean_code + "\n", encoding="utf-8")

    gxy = [int(grid[0]), int(grid[1])] if (isinstance(grid, list) and len(grid) == 2) else prev_rec.get("grid", [5, 5])
    fp = [int(footprint[0]), int(footprint[1])] if (isinstance(footprint, list) and len(footprint) == 2) else prev_rec.get("footprint", [1, 1])
    rid = room_sandbox.resolve_room_target(data_dir)[0]
    tried = list(prev_rec.get("tried_grids", [])) if prev_rec.get("room_id", "main_room") == rid else []
    if gxy not in tried:
        tried.append(gxy)

    versions = list(prev_rec.get("versions", []))
    if not versions or versions[-1].get("sha256") != sha:
        versions.append({"sha256": sha, "updated_at": _now_iso(), "decision_id": decision_id})

    rec = {
        "draft_id": safe_id,
        "name": name or prev_rec.get("name") or f"🧪 {safe_id}",
        "path": str(draft_path),
        "source_sha256": sha,
        "goal_id": goal_id or prev_rec.get("goal_id", ""),
        "status": "abandoned" if prev_rec.get("status") == "abandoned" else ("ready_to_propose" if (model_ok and placement_ok) else "draft"),
        "model_ok": bool(model_ok),
        "voxel_count": int(voxel_count),
        "placement_ok": bool(placement_ok),
        "grid": gxy,
        "footprint": fp,
        "room_id": rid,
        "tried_grids": tried[-12:],
        "last_error_stage": error_stage,
        "last_error": error_message,
        "colliding_item": colliding_item,
        "versions": versions[-10:],
        "last_decision_id": decision_id or prev_rec.get("last_decision_id", ""),
        "updated_at": _now_iso(),
    }
    idx["drafts"][safe_id] = rec
    _save_index(idx, data_dir)
    return rec


def _extract_code_notes(clean: str) -> str:
    notes = []
    for ln in clean.splitlines():
        s = ln.strip()
        if s.startswith("#"):
            txt = s.lstrip("#").strip()
            if txt:
                notes.append(txt)
        if len(notes) >= 4:
            break
    return " / ".join(notes)[:90]


def list_scene_drafts(data_dir: Path | None = None, include_abandoned: bool = False) -> list[dict]:
    """Lists all drafts from index.json AND auto-discovers any unindexed *.py drafts on disk (read-only)."""
    ddir = _drafts_dir(data_dir)
    idx = _load_index(data_dir)
    drafts = dict(idx.get("drafts", {}))

    for py_file in sorted(ddir.glob("*.py")):
        did = py_file.stem
        if did not in drafts:
            raw = py_file.read_text(encoding="utf-8", errors="replace")
            clean = _strip_draft_header(raw)
            model_ok = False
            vcount = 0
            err_msg = ""
            try:
                vox = room_sandbox.compile_scene_code(clean)
                model_ok = len(vox) > 0
                vcount = len(vox)
            except Exception as exc:
                err_msg = f"{type(exc).__name__}: {exc}"
            drafts[did] = {
                "draft_id": did,
                "name": f"🧪 {did}",
                "code_notes": _extract_code_notes(clean),
                "path": str(py_file),
                "source_sha256": _sha16(clean),
                "goal_id": "",
                "status": "draft",
                "model_ok": model_ok,
                "voxel_count": vcount,
                "placement_ok": False,
                "grid": None,
                "footprint": [1, 1],
                "tried_grids": [],
                "last_error_stage": "" if model_ok else "compile",
                "last_error": err_msg,
                "colliding_item": "",
                "versions": [{"sha256": _sha16(clean), "updated_at": ""}],
            }

    out = sorted(drafts.values(), key=lambda d: d.get("updated_at") or "")
    current_room = room_sandbox.resolve_room_target(data_dir)[0]
    for item in out:
        if item.get("room_id", "main_room") != current_room:
            item["placement_ok"] = None
            item["tried_grids"] = []
            if item.get("status") == "ready_to_propose":
                item["status"] = "draft"
    if not include_abandoned:
        out = [d for d in out if d.get("status") != "abandoned"]
    return out[-15:]


def read_scene_draft(draft_id: str, data_dir: Path | None = None) -> dict:
    ddir = _drafts_dir(data_dir)
    safe_id = re.sub(r"[^a-z0-9_]", "_", str(draft_id).lower()).strip("_")
    draft_path = ddir / f"{safe_id}.py"
    if not draft_path.exists():
        return {"ok": False, "execution_status": "draft_not_found", "error": f"Draft not found: {draft_id}"}
    raw = draft_path.read_text(encoding="utf-8", errors="replace")
    clean = _strip_draft_header(raw)
    meta = _load_index(data_dir)["drafts"].get(safe_id, {})
    if meta.get("source_sha256") != _sha16(clean):
        meta = {"draft_id": safe_id, "source_sha256": _sha16(clean)}
    return {
        "ok": True,
        "execution_status": "draft_read",
        "draft_id": safe_id,
        "source_sha256": _sha16(clean),
        "code": clean,
        "meta": meta,
    }


def inspect_layer(code, y, footprint):
    """Compact local X/Z section. No render, installation or visual evidence."""
    if type(y) is not int or not 0 <= y <= 24:
        return {"ok": False, "execution_status": "invalid_layer", "error": "y must be 0..24"}
    try:
        voxels = room_sandbox.compile_scene_code(code)
    except Exception as exc:
        return {"ok": False, "execution_status": "draft_code_error", "error": str(exc)[:240]}
    plane = {(x, z): (color, emit) for x, h, z, color, emit in voxels if h == y}
    symbols = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"
    legend = dict(zip(sorted(set(plane.values())), symbols))
    def pixel(x, z):
        return legend.get(plane[x,z], "+") if (x,z) in plane else "."
    rows = {str(z): "".join(pixel(x, z) for x in range(20)) for z in sorted({z for _,z in plane})}
    return {"ok": True, "execution_status": "layer_inspected", "source_sha256": _sha16(code),
            "model_metrics": room_sandbox.model_metrics(voxels, footprint),
            "layer": {"y": y, "rows_by_z": rows, "legend": {s: list(k) for k,s in legend.items()},
                      "key": "x=0..19, omitted z empty, . empty, + extra colors, legend=[hex,emissive]"}}


def diff_scene_draft(draft_id: str, data_dir: Path | None = None) -> dict:
    ddir = _drafts_dir(data_dir)
    safe_id = re.sub(r"[^a-z0-9_]", "_", str(draft_id).lower()).strip("_")
    r = read_scene_draft(safe_id, data_dir)
    if not r.get("ok"):
        return r
    versions = (r.get("meta") or {}).get("versions") or []
    if len(versions) < 2:
        return {"ok": True, "execution_status": "no_previous_version", "draft_id": safe_id, "has_previous": False, "diff": ""}
    prev_sha = str(versions[-2].get("sha256", ""))
    prev_file = ddir / ".versions" / f"{safe_id}_{prev_sha}.py"
    if not prev_file.exists():
        return {"ok": True, "execution_status": "no_previous_version", "draft_id": safe_id, "has_previous": False, "diff": ""}
    old_lines = prev_file.read_text(encoding="utf-8").splitlines(keepends=True)
    new_lines = (r["code"] + "\n").splitlines(keepends=True)
    diff_txt = "".join(difflib.unified_diff(old_lines, new_lines, fromfile=f"{safe_id}@{prev_sha}", tofile=f"{safe_id}@{r['source_sha256']}"))
    return {"ok": True, "execution_status": "draft_diffed", "draft_id": safe_id, "has_previous": True, "diff": diff_txt}


def try_place_draft(
    draft_id: str,
    grid: list[int] | None = None,
    footprint: list[int] | None = None,
    data_dir: Path | None = None,
) -> dict:
    """Tests placement against current room occupancy without moving existing items or installing anything."""
    base = data_dir or room_sandbox.DATA_DIR
    rid, layout_path, index = room_sandbox.resolve_room_target(base)
    if not layout_path.is_file() or ((base / "world_index.json").exists() and index.get("active_room_id") != rid):
        return {"ok": False, "execution_status": "draft_room_unavailable"}
    layout = json.loads(layout_path.read_text(encoding="utf-8"))
    r = read_scene_draft(draft_id, data_dir)
    if not r.get("ok"):
        return r
    meta = r.get("meta") or {}
    gxy = [int(grid[0]), int(grid[1])] if (isinstance(grid, list) and len(grid) == 2) else (meta.get("grid") or [5, 5])
    fp = [int(footprint[0]), int(footprint[1])] if (isinstance(footprint, list) and len(footprint) == 2) else (meta.get("footprint") or [1, 1])

    try:
        voxels = room_sandbox.compile_scene_code(r["code"])
    except Exception as exc:
        return {"ok": False, "execution_status": "draft_code_error", "error": str(exc)[:240]}
    doors = room_sandbox.connection_cells(index, rid)
    locked = any(it.get("id") == r["draft_id"] and (it.get("locked") or it.get("owner_locked"))
                 for it in layout.get("items", []))
    col = ({"ok": False, "error": "item_locked", "colliding_item": r["draft_id"]} if locked else
           room_sandbox.check_placement_collision(gxy, fp, layout=layout, ignore_id=r["draft_id"],
                                                  voxels=voxels, entrances=doors))
    free_cells = [c for c in room_sandbox.get_free_cells(layout) if tuple(c) not in doors]
    occupied_summary = [
        {"id": it.get("id"), "grid": it.get("grid"), "footprint": it.get("footprint", [1, 1]), "interact_cell": it.get("interact_cell")}
        for it in layout.get("items", [])
    ]
    blocker, err = _extract_collision_summary(col)
    updated = record_scene_draft(
        draft_id=r["draft_id"],
        code=r["code"],
        name=meta.get("name", ""),
        grid=gxy,
        footprint=fp,
        goal_id=meta.get("goal_id", ""),
        model_ok=True, voxel_count=len(voxels),
        placement_ok=bool(col.get("ok")),
        error_stage="" if col.get("ok") else "placement",
        error_message="" if col.get("ok") else err,
        colliding_item="" if col.get("ok") else blocker,
        data_dir=data_dir,
    )
    return {
        "ok": bool(col.get("ok")),
        "execution_status": "placement_ok" if col.get("ok") else "placement_collision",
        "draft_id": r["draft_id"],
        "room_id": rid, "placement_ok": bool(col.get("ok")), "error": err,
        "model_metrics": room_sandbox.model_metrics(voxels, fp),
        "tried_grid": gxy,
        "footprint": fp,
        "collision": col,
        "colliding_item": blocker,
        "free_cells_sample": free_cells[:24],
        "occupied_items": occupied_summary,
        "draft": updated,
    }


def preview_draft_model_only(draft_id: str, data_dir: Path | None = None, root: Path | None = None) -> dict:
    """Renders the draft's 3D voxel model independently of room placement so she can inspect it visually."""
    r = read_scene_draft(draft_id, data_dir)
    if not r.get("ok"):
        return r
    meta = r.get("meta") or {}
    return dev_lab.preview_godot_world(
        preview_id=f"draft_{r['draft_id']}",
        item_id=r["draft_id"],
        name=meta.get("name") or f"🧪 {r['draft_id']}",
        scene_code=r["code"],
        footprint=meta.get("footprint") or [1, 1],
        model_only=True,
        data_dir=data_dir,
        root=root,
    )


def abandon_scene_draft(draft_id: str, reason: str = "", data_dir: Path | None = None) -> dict:
    r = read_scene_draft(draft_id, data_dir)
    if not r.get("ok"):
        return r
    idx = _load_index(data_dir)
    rec = idx["drafts"].get(r["draft_id"]) or dict(r.get("meta") or {})
    rec["status"] = "abandoned"
    rec["abandoned_reason"] = reason
    rec["updated_at"] = _now_iso()
    idx["drafts"][r["draft_id"]] = rec
    _save_index(idx, data_dir)
    return {"ok": True, "execution_status": "draft_abandoned", "draft_id": r["draft_id"], "draft": rec}
