"""摆放已有家具、将工作区脚本产物转换为体素物件。"""
from __future__ import annotations
import json
import re

import mac_workspace
import room_sandbox
import world_graph

from .context import ActionContext, ActionResult
from . import rooms


def _live_http_fn(ctx: ActionContext):
    if not ctx.apply_to_room:
        return None
    if ctx.is_isolated and getattr(ctx.http_fn, "__name__", "") == "_http_json":
        return None
    return ctx.http_fn


def _should_sync_room(ctx: ActionContext, live_http) -> bool:
    return bool(ctx.sync_room or (live_http is not None and (ctx.base_dir / "world_index.json").exists()))


def _room_changed(ctx, requested):
    current = room_sandbox.resolve_room_target(ctx.base_dir)[0]
    return (requested and requested != current) or (ctx.observed_room and ctx.observed_room != current)


def move_furniture(ctx: ActionContext, plan: dict) -> ActionResult:
    target_item = ""
    work_id = ""
    item_id = str(plan.get("item_id", "")).strip()
    grid = plan.get("grid")
    rot = plan.get("rotation")
    target_room_id = str(plan.get("room_id", "")).strip() or ctx.observed_room or None
    if _room_changed(ctx, target_room_id):
        return ActionResult({"action": ctx.action, "ok": False, "execution_status": "inactive_target_room",
                             "error": "Inspect the target room before changing its layout"})
    if not item_id or not isinstance(grid, list) or len(grid) != 2:
        outcome = {"action": "move_furniture", "ok": False, "execution_status": "invalid_move_params", "error": "Need item_id and grid=[x,z]"}
    else:
        cur_ver = int(ctx.layout.get("layout_version", 1))
        live_http = _live_http_fn(ctx)
        mv = room_sandbox.move_item_validated(
            item_id,
            [int(grid[0]), int(grid[1])],
            rotation=int(rot) if rot is not None else None,
            expected_version=cur_ver,
            data_dir=ctx.base_dir,
            sync_room=_should_sync_room(ctx, live_http),
            room_id=target_room_id,
            http_fn=live_http,
        )
        work_id = item_id
        if mv.get("ok"):
            target_item = item_id
            ok_mv, mv_res = ctx.send_room_move(item_id, ctx.thought or f"🪑 把 {item_id} 挪到新位置看看")
            outcome = {
                "action": "move_furniture",
                "ok": True, "approach_ok": ok_mv,
                "execution_status": "moved",
                "room_id": mv.get("room_id", "main_room"),
                "move": mv,
                "room_receipt": mv_res,
            }
        else:
            outcome = {
                "action": "move_furniture",
                "ok": False,
                "execution_status": mv.get("conflict", "move_rejected"),
                "room_id": mv.get("room_id", target_room_id or "main_room"),
                "move": mv,
            }
    return ActionResult(outcome, target_item=target_item, work_id=work_id)


def remove_furniture(ctx: ActionContext, plan: dict) -> ActionResult:
    item_id = str(plan.get("item_id", "")).strip()
    target_room_id = str(plan.get("room_id", "")).strip() or ctx.observed_room or None
    if _room_changed(ctx, target_room_id):
        return ActionResult({"action": ctx.action, "ok": False, "execution_status": "inactive_target_room",
                             "error": "Inspect the target room before changing its layout"})
    if not item_id:
        return ActionResult({"action": "remove_furniture", "ok": False, "execution_status": "invalid_remove_params", "error": "Need item_id"})
    cur_ver = int(ctx.layout.get("layout_version", 1))
    live_http = _live_http_fn(ctx)
    rm = room_sandbox.remove_item_validated(
        item_id,
        expected_version=cur_ver,
        data_dir=ctx.base_dir,
        sync_room=_should_sync_room(ctx, live_http),
        room_id=target_room_id,
        http_fn=live_http,
    )
    if rm.get("ok"):
        outcome = {
            "action": "remove_furniture",
            "ok": True,
            "execution_status": "removed",
            "remove": rm,
        }
    else:
        outcome = {
            "action": "remove_furniture",
            "ok": False,
            "execution_status": rm.get("conflict", "remove_rejected"),
            "remove": rm,
        }
    return ActionResult(outcome, work_id=item_id)


_SCENE_DSL_RE = re.compile(
    r"^\s*(?:box|hollow_box|voxel|clear|line|cylinder|sphere|ellipsoid|taper|curve|copy_region|paint_region|rotate_y|mirror|translate|recolor)\s*\(",
    re.MULTILINE,
)


def _extract_scene_payload_from_stdout(stdout_text: str) -> dict:
    """Accept clean JSON stdout (`{"scene_code": "..."}`), trailing JSON line after debug prints,
    or pure room_sandbox DSL lines (`box(...)`, `sphere(...)`, etc.), always still sandbox-validated."""
    raw = str(stdout_text or "").strip()
    if not raw:
        raise ValueError("Script printed empty stdout; expected JSON like {\"scene_code\": \"box(1,0,1,6,6,6,'#72C8FF')\"}")
    # 1) Full JSON
    try:
        obj = json.loads(raw)
        if isinstance(obj, dict) and str(obj.get("scene_code", "")).strip():
            return obj
    except ValueError:
        pass
    # 2) Last JSON object line (tolerates debug print lines before final JSON)
    for line in reversed(raw.splitlines()):
        s = line.strip()
        if s.startswith("{") and s.endswith("}"):
            try:
                obj = json.loads(s)
                if isinstance(obj, dict) and str(obj.get("scene_code", "")).strip():
                    return obj
            except ValueError:
                continue
    # 3) Pure room_sandbox DSL lines printed directly
    if _SCENE_DSL_RE.search(raw):
        return {"scene_code": raw}
    raise ValueError(
        "Script stdout must be JSON with non-empty 'scene_code' "
        "(example: print(json.dumps({'scene_code': \"box(1,0,1,6,6,6,'#72C8FF')\"}))) or valid voxel DSL lines."
    )


def workspace_to_room(ctx: ActionContext, plan: dict) -> ActionResult:
    """A generator runs only during preview. deploy_preview consumes the selected bundle."""
    from .lab import preview_world
    rid = str(plan.get("room_id") or "")
    if rid and room_sandbox.resolve_room_target(ctx.base_dir)[0] != rid:
        return ActionResult({"action": "workspace_to_room", "ok": False,
                             "execution_status": "enter_target_room_before_preview"})
    sp = str(plan.get("script_path") or "").strip()
    argv = plan.get("script_argv") or (["node" if sp.endswith((".js", ".mjs")) else "python3", sp] if sp else [])
    result = preview_world(ctx, {**plan, "script_argv": argv, "item_id": plan.get("id") or "ws_obj"})
    return result._replace(outcome={**result.outcome, "action": "workspace_to_room", "preview_only": True})


def _compile_expansion_items(raw_items: list) -> tuple[bool, list, str]:
    """Compile any scene_code items inside a script-generated room blueprint, preserving interact_points."""
    compiled = []
    for idx, it in enumerate(raw_items or []):
        if not isinstance(it, dict):
            return False, [], f"invalid_item_at_index_{idx}"
        entry = dict(it)
        if entry.get("scene_code"):
            try:
                vox = room_sandbox.compile_scene_code(str(entry["scene_code"]))
                if not vox:
                    return False, [], f"empty_voxels_for_{entry.get('id', idx)}"
                entry["voxels"] = vox
                entry["type"] = entry.get("type") or "custom"
            except Exception as exc:
                return False, [], f"item_compile_error:{entry.get('id', idx)}:{type(exc).__name__}:{exc}"
        # Preserve custom-declared hand contact points (`interact_points`) if provided
        if isinstance(entry.get("interact_points"), dict):
            clean_pts = {}
            for k, v in entry["interact_points"].items():
                if isinstance(v, list) and len(v) == 3:
                    clean_pts[str(k)] = [float(v[0]), float(v[1]), float(v[2])]
            entry["interact_points"] = clean_pts
        compiled.append(entry)
    return True, compiled, ""


def _sync_world_live(ctx: ActionContext, crossing: dict | None = None) -> dict:
    if not ctx.apply_to_room:
        return {"synced": False, "skipped": True}
    if ctx.is_isolated and getattr(ctx.http_fn, "__name__", "") == "_http_json":
        return {"synced": False, "skipped": True}
    try:
        res = ctx.http_fn("POST", "/sync_world", crossing or {})
    except Exception as exc:
        return {"synced": False, "readback": {}, "error": f"{type(exc).__name__}: {exc}"}
    return {
        "synced": bool(isinstance(res, dict) and res.get("ok")),
        "readback": res if isinstance(res, dict) else {},
    }


def _verify_live_world_readback(
    base_dir,
    live_sync: dict,
    *,
    expected_item_id: str = "",
    expected_character_grid: list[int] | None = None,
) -> tuple[bool, str]:
    """Strict world readback verification against disk world_index.json.
    Rejects incomplete receipts (missing active_room_id / world_version / room_count / character_grid)
    so missing evidence enters pending_sync / needs_recovery rather than false success!"""
    if live_sync.get("skipped"):
        return True, ""
    if not live_sync.get("synced"):
        return False, str(live_sync.get("error") or "live_world_sync_failed")
    rb = live_sync.get("readback") if isinstance(live_sync.get("readback"), dict) else {}
    if not rb or rb.get("ok") is not True:
        return False, "live_readback_not_ok"

    missing: list[str] = []
    got_rid = rb.get("active_room_id")
    got_ver = rb.get("world_version")
    got_cnt = rb.get("room_count")
    if not isinstance(got_rid, str) or not got_rid.strip():
        missing.append("active_room_id")
    if type(got_ver) is not int:
        missing.append("world_version")
    if type(got_cnt) is not int:
        missing.append("room_count")
    if expected_character_grid is not None:
        got_grid = rb.get("character_grid")
        if not isinstance(got_grid, list) or len(got_grid) != 2 or not all(type(v) is int for v in got_grid):
            missing.append("character_grid")
    if missing:
        return False, "incomplete_live_readback:missing_" + ",".join(missing)

    idx = world_graph.load_world_index(base_dir)
    exp_rid = str(idx.get("active_room_id", "main_room"))
    exp_ver = int(idx.get("world_version", 1))
    exp_cnt = len(idx.get("rooms", {}))
    if got_rid != exp_rid:
        return False, f"live_room_mismatch:{got_rid}!={exp_rid}"
    if got_ver != exp_ver:
        return False, f"live_world_version_mismatch:{got_ver}!={exp_ver}"
    if got_cnt != exp_cnt:
        return False, f"live_room_count_mismatch:{got_cnt}!={exp_cnt}"
    if expected_character_grid is not None:
        exp_g = [int(expected_character_grid[0]), int(expected_character_grid[1])]
        if rb["character_grid"] != exp_g:
            return False, f"live_character_grid_mismatch:{rb['character_grid']}!={exp_g}"
    if expected_item_id:
        item_ids = rb.get("item_ids")
        if not isinstance(item_ids, list) or expected_item_id not in item_ids:
            return False, f"live_item_missing:{expected_item_id}"
    return True, ""


def _sync_state(live_sync: dict, verified: bool, failure: str = "needs_recovery") -> str:
    if live_sync.get("skipped"):
        return "skipped"
    return "synced" if verified and live_sync.get("synced") else failure


def world_expand(ctx: ActionContext, plan: dict) -> ActionResult:
    """General-purpose programmable spatial expansion tool.
    Supports inspecting spaces, running a sandboxed workspace script to generate a room + door/stairs
    + custom furniture (with interact_points), previewing diagnostics, transactional deploy,
    walking into a room, reconciling live Godot sync, and atomic full-group rollback."""
    op = str(plan.get("op", "inspect_world")).strip().lower()
    goal_id = str(plan.get("goal_id", "")).strip() or ctx.decision_id

    if op == "visit_spot":
        from .spot import visit
        return visit(ctx, world_expand)
    if op in ("desktop_visit", "desktop_return", "desktop_activity"):
        from .desktop import visit
        return visit(ctx, op, plan.get("desktop_activity","idle"))
    if op == "inspect_world":
        ov = rooms.overview(ctx.base_dir, ctx.observed_room, ctx.observed_grid)
        return ActionResult({
            "action": "world_expand",
            "op": op,
            "ok": True,
            "execution_status": "world_inspected",
            "world_overview": ov,
        })

    if op in ("reconcile_world", "sync_world"):
        live_sync = _sync_world_live(ctx)
        live_ok, live_err = _verify_live_world_readback(ctx.base_dir, live_sync)
        index = world_graph.load_world_index(ctx.base_dir)
        confirmed = {}
        if live_ok and not live_sync.get("skipped"):
            confirmed = {rid: meta["expansion_sha256"] for rid, meta in index["rooms"].items()
                         if meta.get("expansion_sha256")}
        return ActionResult({
            "confirmed_expansions": confirmed,
            "world_version": index.get("world_version"),
            "action": "world_expand",
            "op": op,
            "ok": live_ok,
            "sync_state": _sync_state(live_sync, live_ok),
            "execution_status": "world_inspected" if live_ok else "world_sync_pending",
            "live_sync": live_sync,
            "error": live_err,
        })

    if op == "enter_room":
        rid = str(plan.get("room_id", "")).strip()
        import door_travel
        cell = plan.get("grid")
        if cell is not None and not world_graph._pair(cell):
            return ActionResult({"action": ctx.action, "op": op, "ok": False,
                                 "execution_status": "invalid_grid"})
        res, live_sync = door_travel.enter(ctx, rid, cell, _sync_world_live, _verify_live_world_readback)
        expected_grid = res.get("grid") if isinstance(res.get("grid"), list) and len(res.get("grid")) == 2 else cell
        live_ok, live_err = (
            _verify_live_world_readback(ctx.base_dir, live_sync, expected_character_grid=expected_grid)
            if res.get("ok")
            else (False, res.get("error", ""))
        )
        route = (res.get("route") or {}).get("segments", [])
        floors_crossed = sorted({
            int(seg.get("floor", 0))
            for seg in route
            if isinstance(seg, dict) and "floor" in seg
        })
        overall_ok = bool(res.get("ok")) and live_ok
        return ActionResult({
            "action": "world_expand",
            "op": op,
            "ok": overall_ok,
            "sync_state": _sync_state(live_sync, overall_ok),
            "transition_mode": "walked_doors" if res.get("walked_doors") else "validated_route_room_switch",
            "floors_crossed": floors_crossed,
            "route_segments": len(route),
            "execution_status": (
                res.get("execution_status", "entered_room") if live_ok else "enter_room_live_sync_failed"
            ) if res.get("ok") else res.get("execution_status", "enter_room_failed"),
            "room_id": rid,
            "result": res,
            "live_sync": live_sync,
            "error": "" if overall_ok else (live_err or res.get("error", "")),
        }, work_id=rid)

    if op == "rollback_expansion":
        sid = str(plan.get("snapshot_id", "")).strip()
        if not sid:
            return ActionResult({"action": "world_expand", "ok": False, "execution_status": "snapshot_required"})
        res = world_graph.rollback_world_snapshot(ctx.base_dir, sid)
        live_sync = _sync_world_live(ctx) if res.get("ok") else {"synced": False, "skipped": True}
        live_ok, live_err = _verify_live_world_readback(ctx.base_dir, live_sync) if res.get("ok") else (False, res.get("error", ""))
        overall_ok = bool(res.get("ok")) and live_ok
        return ActionResult({
            "action": "world_expand",
            "op": op,
            "ok": overall_ok,
            "disk_state": "restored" if res.get("ok") else res.get("disk_state", "unchanged"),
            "sync_state": _sync_state(live_sync, overall_ok),
            "execution_status": (
                "world_rolled_back" if overall_ok else ("rollback_live_sync_failed" if res.get("ok") else "rollback_failed")
            ),
            "result": res,
            "live_sync": live_sync,
            "error": "" if overall_ok else (live_err or res.get("error", "")),
        }, work_id=sid)

    if op == "expand_from_script":
        argv = plan.get("script_argv")
        expected_ver = plan.get("expected_world_version")
        run_res = mac_workspace.workspace_run(
            list(argv or []),
            root=ctx.ws_root, generator_output=True,
            provenance=ctx.trusted_provenance,
            decision_id=ctx.decision_id,
            project_id=str(plan.get("project_id", "")).strip(),
        )
        output = run_res.pop("_generator_output", run_res.get("stdout", ""))
        if not run_res.get("ok"):
            return ActionResult({
                "action": "world_expand",
                "op": op,
                "ok": False,
                "execution_status": "script_run_failed",
                "run": run_res,
                "error": str(run_res.get("stderr", "") or run_res.get("error", ""))[:220],
            })
        # The caller may invoke a verified tool even if the resulting layout is rejected.
        # Keep the invocation receipt without copying the generated scene into stdout history.
        execution = {key: run_res[key] for key in (
            "ok", "returncode", "script_rel_path", "script_sha256", "run_argv", "reused_tools"
        ) if key in run_res}
        try:
            spec = json.loads(output.strip())
            if not isinstance(spec, dict):
                raise ValueError("Script output must be a JSON object")
            room_spec = spec.get("room_spec") if isinstance(spec.get("room_spec"), dict) else None
            conn_spec = spec.get("connection_spec") if isinstance(spec.get("connection_spec"), dict) else None
            if room_spec and isinstance(room_spec.get("items"), list):
                ok_c, comp_items, err_c = _compile_expansion_items(room_spec["items"])
                if not ok_c:
                    return ActionResult({
                        "action": "world_expand",
                        "op": op,
                        "ok": False,
                        "run": execution,
                        "execution_status": "item_compile_failed",
                        "error": err_c,
                    })
                room_spec = dict(room_spec)
                room_spec["items"] = comp_items
            exp_res = world_graph.apply_world_expansion(
                ctx.base_dir,
                room_spec=room_spec,
                connection_spec=conn_spec,
                expected_world_version=expected_ver,
                origin_source="kuangquanshui_script",
                dry_run=True,
                generator_decision=ctx.decision_id,
            )
            return ActionResult({
                "action": "world_expand", "op": op, "ok": bool(exp_res.get("ok")),
                "disk_state": "preview", "sync_state": "skipped",
                "execution_status": exp_res.get("execution_status", "expansion_failed"),
                "source_sha256": execution.get("script_sha256", ""),
                "run": execution, "reused_tools": execution.get("reused_tools", []),
                "room_id": exp_res.get("room_id", ""), "connection_id": exp_res.get("connection_id", ""),
                "expansion_sha256": exp_res.get("expansion_sha256", ""),
                "world_version": exp_res.get("world_version"), "expansion": exp_res,
                "error": exp_res.get("error", ""),
            }, work_id=str(exp_res.get("room_id", "")))
        except Exception as exc:
            return ActionResult({
                "action": "world_expand",
                "op": op,
                "ok": False,
                "run": execution,
                "execution_status": "expansion_script_parse_error",
                "error": f"{type(exc).__name__}: {exc}",
            })

    if op in ("preview_expansion", "deploy_expansion"):
        exp_res = world_graph.apply_world_expansion(
            ctx.base_dir,
            room_spec=plan.get("room_spec") if isinstance(plan.get("room_spec"), dict) else None,
            connection_spec=plan.get("connection_spec") if isinstance(plan.get("connection_spec"), dict) else None,
            expected_world_version=plan.get("expected_world_version"),
            origin_source="kuangquanshui_autonomous",
            dry_run=(op == "preview_expansion"),
            expansion_sha256=str(plan.get("expansion_sha256") or ""),
        )
        live_sync = _sync_world_live(ctx) if (op == "deploy_expansion" and exp_res.get("ok")) else {"synced": False, "skipped": True}
        live_ok, live_err = _verify_live_world_readback(ctx.base_dir, live_sync) if (op == "deploy_expansion" and exp_res.get("ok")) else (True, "")
        overall_ok = bool(exp_res.get("ok")) and live_ok
        exec_st = exp_res.get("execution_status", "expansion_failed")
        if op == "deploy_expansion" and exp_res.get("ok") and not live_ok:
            exec_st = "world_sync_pending"
        return ActionResult({
            "action": "world_expand",
            "op": op,
            "ok": overall_ok,
            "disk_state": exp_res.get("disk_state") or ("written" if (op == "deploy_expansion" and exp_res.get("ok")) else ("preview" if op == "preview_expansion" else "unchanged")),
            "sync_state": _sync_state(live_sync, overall_ok, "pending_sync"),
            "execution_status": exec_st,
            "room_id": exp_res.get("room_id", ""),
            "connection_id": exp_res.get("connection_id", ""),
            "rollback_snapshot_id": exp_res.get("rollback_snapshot_id", ""),
            "world_version": exp_res.get("world_version"),
            "expansion": exp_res,
            "expansion_sha256": exp_res.get("expansion_sha256", ""),
            "live_sync": live_sync,
            "error": "" if overall_ok else (live_err or exp_res.get("error", "")),
        }, work_id=str(exp_res.get("room_id", "")))

    return ActionResult({
        "action": "world_expand",
        "op": op,
        "ok": False,
        "execution_status": "unknown_world_expand_op",
        "error": f"Unsupported world_expand op: {op!r}",
    })
