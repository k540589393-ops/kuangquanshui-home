"""受限场景脚本的立项、编写、安装、评价与放弃。"""
import hashlib
import re

import room_sandbox
import scene_drafts

from .context import ActionContext, ActionResult, with_predecessor
from .state import append_jsonl, save_active_project, shelved_projects, switch_project


def propose_project(ctx: ActionContext, plan: dict) -> ActionResult:
    pid = re.sub(r"[^a-z0-9_]", "_", str(plan.get("id", "kqs_item")).lower()).strip("_") or "kqs_item"
    op = plan.get("op", "new")
    old = ctx.active_project
    saved = shelved_projects(ctx.base_dir)
    def receipt(ok, status, key):
        return ActionResult({"action": "propose_project", "op": op, "ok": ok,
                             "execution_status": status}, work_id=key)
    if op == "shelve":
        if not old or (plan.get("id") and old["id"] != pid):
            return receipt(False, "active_project_mismatch", pid)
        switch_project(ctx.base_dir, old, {})
        return receipt(True, "project_shelved", old["id"])
    if old and old["id"] == pid:
        return receipt(False, "project_already_active", pid)
    if op == "resume":
        if not str(plan.get("id") or "").strip() or pid not in saved:
            return receipt(False, "shelved_project_missing", pid)
        switch_project(ctx.base_dir, old, saved[pid])
        return receipt(True, "project_resumed", pid)
    if pid in saved or op != "new":
        return receipt(False, "project_exists_or_invalid_operation", pid)
    pname = str(plan.get("name", "✨ 新物件")).strip()
    proposal = str(plan.get("proposal", "")).strip()
    grid = plan.get("grid", [3, 4])
    fp = plan.get("footprint", [1, 1])
    if (plan.get("interact_pose", "idle") not in ("idle", "inspect_low", "read", "paint", "work", "sleep")
            or not isinstance(plan.get("interact_label", ""), str) or type(plan.get("walkable", False)) is not bool):
        return ActionResult({"action": "propose_project", "ok": False, "execution_status": "invalid_interaction"})
    active_project = {
        "id": pid,
        "name": pname,
        "proposal": proposal,
        "interaction": {k: plan[k] for k in ("interact_pose", "interact_label", "walkable") if k in plan},
        "wish_id": str(plan.get("wish_id", "")).strip(),
        "grid": [int(grid[0]), int(grid[1])],
        "footprint": [int(fp[0]), int(fp[1])],
        "stage": "proposed",
        "code": "",
        "voxel_count": 0,
        "retry_count": 0,
        "last_error": "",
        "last_error_detail": {},
        "created_at": ctx.now_iso,
        "updated_at": ctx.now_iso,
    }
    switch_project(ctx.base_dir, old, active_project)
    work_id = pid
    target_item = "computer"
    ok_mv, mv_res = ctx.send_room_move("computer", ctx.thought or f"💡 想造个{pname}")
    outcome = {
        "action": "propose_project",
        "ok": True, "approach_ok": ok_mv,
        "execution_status": "accepted",
        "project": active_project,
        "room_receipt": mv_res,
    }
    return ActionResult(outcome, target_item=target_item, work_id=work_id)


def write_scene_code(ctx: ActionContext, plan: dict) -> ActionResult:
    active_project = ctx.active_project
    scripts_dir = ctx.base_dir / "works" / "room_scripts" / "drafts"
    target_item = ""
    work_id = ""
    if not active_project:
        # Allow exploratory scene-code drafts even without a formal active_project!
        # Never auto-create a formal project or auto-install into the room — let her decide next.
        code = str(plan.get("code", "")).strip()
        if not code:
            return ActionResult({"action": "write_scene_code", "ok": False, "execution_status": "empty_code", "error": "Scene code cannot be empty"})
        draft_id = re.sub(r"[^a-z0-9_]", "_", str(plan.get("draft_id") or plan.get("id") or f"draft_{ctx.decision_id[-6:]}").lower()).strip("_") or "scene_draft"
        draft_name = str(plan.get("name") or f"🧪 场景草稿 {draft_id}").strip()
        goal_id = str(plan.get("goal_id", "")).strip()
        grid = plan.get("grid") if (isinstance(plan.get("grid"), list) and len(plan["grid"]) == 2) else [5, 5]
        fp = plan.get("footprint") if (isinstance(plan.get("footprint"), list) and len(plan["footprint"]) == 2) else [1, 1]
        try:
            compiled = room_sandbox.compile_scene_code(code)
            model_ok = len(compiled) > 0
            vcount = len(compiled)
        except Exception as exc:
            rec = scene_drafts.record_scene_draft(
                draft_id=draft_id, code=code, name=draft_name, grid=grid, footprint=fp,
                decision_id=ctx.decision_id, goal_id=goal_id,
                model_ok=False, voxel_count=0, placement_ok=False,
                error_stage="compile", error_message=f"{type(exc).__name__}: {exc}",
                data_dir=ctx.base_dir,
            )
            return ActionResult({
                "action": "write_scene_code",
                "ok": False,
                "execution_status": "draft_code_error",
                "draft_id": draft_id,
                "draft_path": rec["path"],
                "source_sha256": rec["source_sha256"],
                "model_ok": False,
                "placement_ok": False,
                "error": f"{type(exc).__name__}: {exc}",
            }, work_id=draft_id)

        prev = room_sandbox.build_and_install_from_code(
            item_id=draft_id,
            name=draft_name,
            grid_xy=[int(grid[0]), int(grid[1])],
            code=code,
            proposal=str(plan.get("proposal", "探索性体素草稿")),
            footprint=[int(fp[0]), int(fp[1])],
            preview_only=True,
            data_dir=ctx.base_dir,
            sync_room=False,
        )
        blocker, perr = scene_drafts._extract_collision_summary(prev)
        rec = scene_drafts.record_scene_draft(
            draft_id=draft_id, code=code, name=draft_name, grid=grid, footprint=fp,
            decision_id=ctx.decision_id, goal_id=goal_id,
            model_ok=model_ok, voxel_count=vcount, placement_ok=bool(prev.get("ok")),
            error_stage="" if prev.get("ok") else "placement",
            error_message="" if prev.get("ok") else perr,
            colliding_item="" if prev.get("ok") else blocker,
            data_dir=ctx.base_dir,
        )
        if prev.get("ok"):
            ok_mv, mv_res = ctx.send_room_move("computer", ctx.thought or f"🧪 试写了体素草稿 {draft_id}")
            outcome = {
                "action": "write_scene_code",
                "ok": True, "approach_ok": ok_mv,
                "execution_status": "draft_previewed",
                "draft_id": draft_id,
                "draft_path": rec["path"],
                "source_sha256": rec["source_sha256"],
                "model_ok": model_ok,
                "placement_ok": True,
                "preview": prev,
                "room_receipt": mv_res,
                "note": "草稿已保存并预览通过，尚未立项或装入正式房间；可继续修改、立项或搁置。",
            }
            return ActionResult(outcome, target_item="computer", work_id=draft_id)
        return ActionResult({
            "action": "write_scene_code",
            "ok": False,
            "execution_status": "draft_collision_error",
            "draft_id": draft_id,
            "draft_path": rec["path"],
            "source_sha256": rec["source_sha256"],
            "model_ok": model_ok,
            "voxel_count": vcount,
            "placement_ok": False,
            "colliding_item": blocker,
            "preview_error": prev,
            "model_metrics": prev.get("model_metrics") or room_sandbox.model_metrics(compiled, fp),
            "hint": "模型代码本身已编译通过，仅摆放位置冲突；可用 scene_draft_tool(op='try_place'|'preview_model'|'read') 换位置、单独看模型或改设计。",
        }, work_id=draft_id)
    else:
        code = str(plan.get("code", "")).strip()
        if isinstance(plan.get("grid"), list) and len(plan["grid"]) == 2:
            active_project["grid"] = [int(plan["grid"][0]), int(plan["grid"][1])]
        active_project["code"] = code
        active_project["updated_at"] = ctx.now_iso
        work_id = str(active_project["id"])

        # Strict isolation: always write draft inside ctx.base_dir/works/room_scripts!
        scripts_dir.mkdir(parents=True, exist_ok=True)
        draft_path = scripts_dir / f"{active_project['id']}.py"
        draft_path.write_text(f"# Proposal: {active_project.get('proposal', '')}\n" + code + "\n", encoding="utf-8")
        active_project["script_path"] = str(draft_path)

        try:
            prev = room_sandbox.build_and_install_from_code(
                item_id=active_project["id"],
                name=active_project["name"],
                grid_xy=active_project["grid"],
                code=code,
                proposal=active_project.get("proposal", ""),
                **active_project.get("interaction", {}),
                footprint=active_project.get("footprint", [1, 1]),
                preview_only=True,
                data_dir=ctx.base_dir,
                sync_room=ctx.sync_room,
            )
            if prev.get("ok"):
                active_project["stage"] = "previewed"
                active_project["retry_count"] = 0
                active_project["preview_binding"] = prev["preview_binding"]
                active_project["room_id"] = prev["preview_binding"]["room"]["room_id"]
                active_project["voxel_count"] = prev["voxel_count"]
                active_project["interact_cell"] = prev.get("interact_cell")
                active_project["last_error"] = ""
                active_project["last_error_detail"] = {}
                save_active_project(active_project, ctx.base_dir)
                target_item = "computer"
                ok_mv, mv_res = ctx.send_room_move("computer", ctx.thought or "💻 场景代码预览通过！")
                outcome = {
                    "action": "write_scene_code",
                    "ok": True, "approach_ok": ok_mv,
                    "execution_status": "previewed",
                    "preview": prev,
                    "room_receipt": mv_res,
                }
            else:
                active_project["stage"] = "coding"
                active_project["retry_count"] = int(active_project.get("retry_count", 0)) + 1
                active_project["last_error"] = str(prev.get("error", "collision_check failed"))
                active_project["last_error_detail"] = prev
                save_active_project(active_project, ctx.base_dir)
                outcome = {
                    "action": "write_scene_code",
                    "ok": False,
                    "execution_status": "collision_error",
                    "retry_count": active_project["retry_count"],
                    "preview_error": prev,
                }
        except Exception as exc:
            active_project["stage"] = "coding"
            active_project["retry_count"] = int(active_project.get("retry_count", 0)) + 1
            err_detail = {
                "error_type": type(exc).__name__,
                "message": str(exc),
                "stage": "compile_scene_code",
                "retry_count": active_project["retry_count"],
            }
            active_project["last_error"] = f"{type(exc).__name__}: {exc}"
            active_project["last_error_detail"] = err_detail
            save_active_project(active_project, ctx.base_dir)
            outcome = {
                "action": "write_scene_code",
                "ok": False,
                "execution_status": "code_error",
                "error_detail": err_detail,
            }
        outcome["draft_path"] = str(draft_path)
        outcome["source_sha256"] = hashlib.sha256(draft_path.read_bytes()).hexdigest()[:16]
    return ActionResult(outcome, target_item=target_item, work_id=work_id)


def install_project(ctx: ActionContext, plan: dict) -> ActionResult:
    active_project = ctx.active_project
    target_item = ""
    work_id = ""
    if (not active_project or not active_project.get("code") or active_project.get("stage") != "previewed"
            or not active_project.get("preview_binding")):
        outcome = {"action": "install_project", "ok": False, "execution_status": "rejected_no_code", "error": "No previewed project code to install"}
    else:
        work_id = str(active_project["id"])
        try:
            inst = room_sandbox.build_and_install_from_code(
                item_id=active_project["id"],
                name=active_project["name"],
                grid_xy=active_project["grid"],
                code=active_project["code"],
                proposal=active_project.get("proposal", ""),
                **active_project.get("interaction", {}),
                footprint=active_project.get("footprint", [1, 1]),
                preview_only=False,
                preview_binding=active_project["preview_binding"],
                data_dir=ctx.base_dir,
                sync_room=ctx.sync_room,
            )
            if inst.get("ok"):
                active_project["stage"] = "observing"
                active_project["room_id"] = inst["room_id"]
                active_project["installed_sha256"] = inst["source_sha256"]
                active_project["install_decision_id"] = ctx.decision_id
                active_project["live_verified"] = bool((inst.get("live_readback") or {}).get("verified"))
                active_project["script_path"] = inst["script_path"]
                active_project["undo_checkpoint"] = inst.get("undo_checkpoint", "")
                active_project["voxel_count"] = inst.get("voxel_count", 0)
                active_project["last_error"] = ""
                active_project["last_error_detail"] = {}
                active_project["updated_at"] = ctx.now_iso
                save_active_project(active_project, ctx.base_dir)
                target_item = active_project["id"]
                ok_mv, mv_res = ctx.send_room_move(active_project["id"], ctx.thought or f"✨ 装好{active_project['name']}了，我看看效果！")
                outcome = {
                    "action": "install_project",
                    "ok": True,
                    "approach_ok": ok_mv,
                    "execution_status": "installed" if (inst.get("live_readback") or {}).get("verified") else "installed_disk_only",
                    "install": inst,
                    "room_receipt": mv_res,
                }
            else:
                if inst.get("error") not in {"movement_in_progress", "item_in_use", "character_cell_occupied",
                                             "live_state_unavailable", "inactive_target_room"}:
                    active_project["stage"] = "coding"
                active_project["last_error"] = str(inst.get("error", "install failed"))
                active_project["last_error_detail"] = inst
                save_active_project(active_project, ctx.base_dir)
                outcome = {"action": "install_project", "ok": False, "execution_status": "install_error", "install_error": inst}
        except Exception as exc:
            active_project["stage"] = "coding"
            active_project["last_error"] = f"{type(exc).__name__}: {exc}"
            save_active_project(active_project, ctx.base_dir)
            outcome = {"action": "install_project", "ok": False, "execution_status": "install_error", "error": f"{type(exc).__name__}: {exc}"}
    return ActionResult(outcome, target_item=target_item, work_id=work_id)


def evaluate_project(ctx: ActionContext, plan: dict) -> ActionResult:
    active_project = ctx.active_project
    work_id = ""
    if not active_project:
        outcome = {"action": "evaluate_project", "ok": False, "execution_status": "rejected_no_project", "error": "No active_project to evaluate"}
    else:
        work_id = str(active_project["id"])
        verdict = str(plan.get("verdict", "")).lower()
        if (verdict not in ("keep", "undo") or active_project.get("stage") != "observing"
                or not active_project.get("install_decision_id") or not active_project.get("installed_sha256")
                or (ctx.sync_room and not active_project.get("live_verified"))):
            return ActionResult({"action": "evaluate_project", "ok": False,
                                 "execution_status": "evaluation_requires_install_and_verdict"}, work_id=work_id)
        rid = ctx.observed_room or room_sandbox.resolve_room_target(ctx.base_dir)[0]
        if rid != active_project["room_id"] or not any(
                item.get("id") == work_id and item.get("source_sha256") == active_project["installed_sha256"]
                for item in ctx.layout.get("items", [])):
            return ActionResult({"action": "evaluate_project", "ok": False,
                                 "execution_status": "installed_version_not_present"}, work_id=work_id)
        reflection = str(plan.get("reflection", "")).strip()
        if verdict == "undo":
            undo_res = room_sandbox.undo_last_change(data_dir=ctx.base_dir, sync_room=ctx.sync_room,
                                                      expected_checkpoint=active_project.get("undo_checkpoint") or "")
            if not undo_res.get("ok"):
                return ActionResult({
                    "action": "evaluate_project", "ok": False,
                    "execution_status": "undo_unconfirmed", "undo": undo_res,
                }, work_id=work_id)
            active_project["stage"] = "undone"
            outcome = {"action": "evaluate_project", "ok": bool(undo_res.get("ok")), "execution_status": "undone", "verdict": "undo", "undo": undo_res}
        else:
            active_project["stage"] = "completed"
            outcome = {"action": "evaluate_project", "ok": True, "execution_status": "completed", "verdict": "keep"}
        active_project["reflection"] = reflection
        active_project["verdict"] = verdict
        active_project["wish_completed"] = bool(plan.get("wish_completed", False))
        active_project["finished_at"] = ctx.now_iso
        append_jsonl(ctx.base_dir / "works" / "completed_projects.jsonl", active_project)
        save_active_project({}, ctx.base_dir)
    return ActionResult(outcome, work_id=work_id)


def abandon_project(ctx: ActionContext, plan: dict) -> ActionResult:
    active_project = ctx.active_project
    work_id = ""
    if not active_project:
        outcome = {"action": "abandon_project", "ok": False, "execution_status": "rejected_no_project", "error": "No active_project to abandon"}
    else:
        work_id = str(active_project["id"])
        active_project["stage"] = "abandoned"
        active_project["reason"] = str(plan.get("reason", ""))
        active_project["finished_at"] = ctx.now_iso
        append_jsonl(ctx.base_dir / "works" / "completed_projects.jsonl", active_project)
        save_active_project({}, ctx.base_dir)
        outcome = {"action": "abandon_project", "ok": True, "execution_status": "abandoned", "abandoned": work_id}
    return ActionResult(outcome, work_id=work_id)


def scene_draft_tool(ctx: ActionContext, plan: dict) -> ActionResult:
    op = str(plan.get("op", "list")).strip().lower()
    draft_id = str(plan.get("draft_id") or plan.get("id") or "").strip()
    if op == "list":
        items = scene_drafts.list_scene_drafts(ctx.base_dir, include_abandoned=bool(plan.get("include_abandoned", False)))
        return ActionResult({"action": "scene_draft_tool", "op": op, "ok": True, "execution_status": "drafts_listed", "drafts": items})
    if op == "read":
        res = scene_drafts.read_scene_draft(draft_id, ctx.base_dir)
        return ActionResult({"action": "scene_draft_tool", "op": op, **res}, work_id=draft_id)
    if op == "inspect_layer":
        if draft_id:
            source = scene_drafts.read_scene_draft(draft_id, ctx.base_dir)
            if not source.get("ok"):
                return ActionResult({"action": "scene_draft_tool", "op": op, **source}, work_id=draft_id)
            code, meta = source["code"], source["meta"]
        else:
            meta = ctx.active_project or {}
            code, draft_id = meta.get("code", ""), meta.get("id", "")
        res = scene_drafts.inspect_layer(code, plan.get("y"), meta.get("footprint") or [1, 1])
        return ActionResult({"action": "scene_draft_tool", "op": op, "draft_id": draft_id, **res}, work_id=draft_id)
    if op == "diff":
        res = scene_drafts.diff_scene_draft(draft_id, ctx.base_dir)
        return ActionResult({"action": "scene_draft_tool", "op": op, **res}, work_id=draft_id)
    if op == "try_place":
        res = scene_drafts.try_place_draft(draft_id, grid=plan.get("grid"), footprint=plan.get("footprint"), data_dir=ctx.base_dir)
        return ActionResult({"action": "scene_draft_tool", "op": op, **res}, work_id=draft_id)
    if op == "preview_model":
        res = scene_drafts.preview_draft_model_only(draft_id, data_dir=ctx.base_dir, root=ctx.ws_root)
        ok_mv, mv_res = ctx.send_room_move("computer", ctx.thought or f"🧪 独立查看模型草稿 {draft_id}") if res.get("ok") else (None, {"skipped": True})
        return ActionResult({"action": "scene_draft_tool", "op": op, "ok": bool(res.get("ok")), "approach_ok": ok_mv, "draft_id": draft_id, "execution_status": res.get("execution_status", "preview_failed"), "preview": with_predecessor(res.get("preview", {}), plan), "room_receipt": mv_res}, target_item="computer" if res.get("ok") else "", work_id=draft_id)
    if op == "abandon":
        res = scene_drafts.abandon_scene_draft(draft_id, reason=str(plan.get("reason", "")), data_dir=ctx.base_dir)
        return ActionResult({"action": "scene_draft_tool", "op": op, **res}, work_id=draft_id)
    return ActionResult({"action": "scene_draft_tool", "op": op, "ok": False, "execution_status": "unknown_draft_op", "error": f"Unknown op: {op}"})
