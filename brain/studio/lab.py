"""三层开发环境动作：独立工作区 Git、Godot 预览世界校验与受控发布。"""
import dev_lab
import room_commit
import room_sandbox
from pathlib import Path
import dialogue_projects
import mac_workspace

from .context import ActionContext, ActionResult


def lab_git(ctx: ActionContext, plan: dict) -> ActionResult:
    op = str(plan.get("op", "status")).strip()
    args = plan.get("args") if isinstance(plan.get("args"), list) else []
    msg = str(plan.get("message") or ctx.thought or "").strip()
    res = dev_lab.lab_git(op=op, args=args, message=msg, root=ctx.ws_root)
    ok_mv, mv_res = ctx.send_room_move("computer", ctx.thought or f"🔀 工作区 Git: {op}") if res.get("ok") else (None, {"skipped": True})
    outcome = {
        "action": "lab_git",
        "ok": bool(res.get("ok")), "approach_ok": ok_mv,
        "execution_status": f"git_{op}_ok" if res.get("ok") else str(res.get("execution_status", "git_failed")),
        "git": res,
        "room_receipt": mv_res,
    }
    return ActionResult(outcome, target_item="computer" if res.get("ok") else "")


def _with_predecessor(preview, plan):
    prior = plan.get("revises")
    if preview and isinstance(prior, dict) and prior.get("preview_id") and prior.get("source_sha256"):
        return dict(preview, revises={k: str(prior[k]) for k in ("preview_id", "source_sha256")})
    return preview


def preview_world(ctx: ActionContext, plan: dict) -> ActionResult:
    run = {}
    scene = str(plan.get("scene_code", ""))
    generated = {}
    if "script_argv" in plan:
        from .world import _extract_scene_payload_from_stdout
        if scene.strip() or plan.get("glb_path"):
            return ActionResult({"action": "preview_world", "ok": False,
                                 "execution_status": "ambiguous_model_source"})
        run = mac_workspace.workspace_run(plan["script_argv"], root=ctx.ws_root, generator_output=True,
                                          provenance=ctx.trusted_provenance, decision_id=ctx.decision_id,
                                          project_id=str(plan.get("project_id") or ""))
        output = run.pop("_generator_output", run.get("stdout", ""))
        try:
            if not run.get("ok") or not run.get("script_sha256"):
                raise ValueError(run.get("stderr") or run.get("error") or "missing_script_receipt")
            generated = _extract_scene_payload_from_stdout(output)
            scene = str(generated["scene_code"]).strip()
        except ValueError as exc:
            return ActionResult({"action": "preview_world", "ok": False, "run": run,
                                 "execution_status": "generator_failed", "error": str(exc)[:220]})
    res = dev_lab.preview_godot_world(
        preview_id=str(plan.get("preview_id", "")).strip(),
        item_id=str(plan.get("item_id", "")).strip(),
        name=str(plan.get("name", "")).strip(),
        grid=plan.get("grid"),
        footprint=plan.get("footprint"),
        rotation=int(plan.get("rotation", 0)),
        scene_code=scene,
        model_only=plan.get("model_only") is True,
        interaction={k: plan.get(k, generated.get(k)) for k in ("interact_label", "interact_pose", "walkable")
                     if k in plan or k in generated},
        generator={"decision_id": ctx.decision_id, "script_sha256": run["script_sha256"],
                   "script_rel_path": run["script_rel_path"],
                   "tools": [{"id": t["id"], "sha256": t["actual_sha256"], "calls": t["call_count"]}
                             for t in run.get("reused_tools", [])]} if run else None,
        gdscript_files=plan.get("gdscript_files") if isinstance(plan.get("gdscript_files"), dict) else None,
        shader_files=plan.get("shader_files") if isinstance(plan.get("shader_files"), dict) else None,
        glb_abs_path=str(plan.get("glb_path", "")).strip(),
        proposal=str(plan.get("proposal", "")).strip(),
        data_dir=ctx.base_dir,
        root=ctx.ws_root,
    )
    prev = _with_predecessor(res.get("preview", {}), plan)
    pid = str(prev.get("preview_id", ""))
    ok_mv, mv_res = ctx.send_room_move("computer", ctx.thought or f"🧪 可视化预览验证 {pid}", interaction_mode="computer_mouse") if res.get("ok") else (None, {"skipped": True})
    outcome = {
        "action": "preview_world",
        "ok": bool(res.get("ok")), "approach_ok": ok_mv,
        "execution_status": res.get("execution_status", "preview_failed"),
        "error": res.get("error", ""),
        "source_sha256": prev.get("source_sha256", ""),
        "capture_path": prev.get("capture_path", ""),
        "preview": prev,
        "run": run,
        "reused_tools": run.get("reused_tools", []),
        "room_receipt": mv_res,
    }
    return ActionResult(outcome, target_item="computer" if res.get("ok") else "", work_id=pid)


def blender_model(ctx: ActionContext, plan: dict) -> ActionResult:
    model_id = str(plan.get("model_id") or plan.get("item_id") or "").strip()
    blender_code = str(plan.get("blender_code", ""))
    res = dev_lab.blender_build_glb(
        model_id=model_id,
        blender_code=blender_code,
        name=str(plan.get("name", "")).strip(),
        grid=plan.get("grid"),
        footprint=plan.get("footprint"),
        rotation=int(plan.get("rotation", 0)),
        shader_files=plan.get("shader_files") if isinstance(plan.get("shader_files"), dict) else None,
        gdscript_files=plan.get("gdscript_files") if isinstance(plan.get("gdscript_files"), dict) else None,
        proposal=str(plan.get("proposal", "")).strip(),
        data_dir=ctx.base_dir,
        root=ctx.ws_root,
        run_preview=bool(plan.get("run_preview", True)),
        model_only=plan.get("model_only") is True,
        interaction={k: plan[k] for k in ("interact_label", "interact_pose", "walkable") if k in plan},
    )
    mid = str(res.get("model_id", model_id))
    ok_mv, mv_res = ctx.send_room_move("computer", ctx.thought or f"🧊 Blender 建模 {mid}", interaction_mode="computer_mouse") if res.get("ok") else (None, {"skipped": True})
    outcome = {
        "action": "blender_model",
        "ok": bool(res.get("ok")), "approach_ok": ok_mv,
        "execution_status": res.get("execution_status", "blender_build_failed"),
        "source_sha256": res.get("source_sha256", ""),
        "preview": _with_predecessor((res.get("preview") or {}).get("preview", {}), plan),
        "glb_rel": res.get("glb_rel", ""),
        "blender": res,
        "room_receipt": mv_res,
    }
    return ActionResult(outcome, target_item="computer" if res.get("ok") else "", work_id=mid)


def deploy_preview(ctx: ActionContext, plan: dict) -> ActionResult:
    pid = str(plan.get("preview_id", "")).strip()
    sha = str(plan.get("expected_sha256", "")).strip()
    if plan.get("op") == "undo":
        token = str(plan.get("undo_id") or "")
        stack = sorted((ctx.base_dir / "undo_stack").glob("*.json"))
        if not stack or not token or room_commit.fingerprint(stack[-1].name) != token:
            return ActionResult({"action": "deploy_preview", "ok": False, "execution_status": "undo_target_changed"})
        stamp = room_commit.binding(ctx.base_dir)
        if not room_commit.unchanged(ctx.base_dir, stamp, ctx.sync_room):
            return ActionResult({"action": "deploy_preview", "ok": False, "execution_status": "undo_room_changed"})
        undo = room_sandbox.undo_last_change(data_dir=ctx.base_dir, sync_room=ctx.sync_room,
                                             expected_checkpoint=stack[-1])
        return ActionResult({"action": "deploy_preview", "ok": bool(undo.get("ok")),
                             "execution_status": "undone" if undo.get("ok") else "undo_unconfirmed",
                             "undo_id": token, "undo": undo, "error": undo.get("error", "")})
    cur_ver = int(ctx.layout.get("layout_version", 1))
    res = dev_lab.deploy_preview_to_world(
        preview_id=pid,
        expected_sha256=sha,
        expected_version=cur_ver,
        data_dir=ctx.base_dir,
        root=ctx.ws_root,
        sync_room=ctx.sync_room,
    )
    item_id = str((res.get("install") or {}).get("id", pid))
    ok_mv, mv_res = ctx.send_room_move(item_id, ctx.thought or f"🚀 部署验证通过的 {pid}") if res.get("ok") else (None, {"skipped": True})
    if res.get("ok") and ((res.get("install") or {}).get("live_readback") or {}).get("verified"):
        goal_id = str(plan.get("goal_id", "")).strip()
        proj_id = str(plan.get("project_id", "")).strip()
        if not goal_id and proj_id:
            loaded_proj = dialogue_projects.load_project(proj_id, ctx.base_dir) or {}
            goal_id = str(loaded_proj.get("linked_goal_id", "")).strip()
        mac_workspace.record_learning_experience(
            goal_id=goal_id,
            summary=f"从预览世界受控部署 {pid}({item_id})，版本 {res.get('source_sha256', '')}",
            result="solved",
            decision_id=ctx.decision_id,
            source_sha256=str(res.get("source_sha256", "")),
            data_dir=ctx.base_dir,
            sync_mem0=ctx.sync_room,
        )
    outcome = {
        "action": "deploy_preview",
        "ok": bool(res.get("ok")),
        "approach_ok": ok_mv,
        "execution_status": res.get("execution_status", "deploy_failed"),
        "source_sha256": res.get("source_sha256", ""),
        "deploy": res,
        "undo_id": room_commit.fingerprint(Path(res["install"]["undo_checkpoint"]).name)
                   if res.get("ok") and (res.get("install") or {}).get("undo_checkpoint") else "",
        "room_receipt": mv_res,
    }
    if not res.get("ok") and res.get("error"):
        outcome["error"] = str(res.get("error", ""))
    return ActionResult(outcome, target_item=item_id if res.get("ok") else "", work_id=item_id)


def inspect_visual(ctx: ActionContext, plan: dict) -> ActionResult:
    pid = str(plan.get("preview_id", "")).strip()
    sha = str(plan.get("source_sha256", "")).strip()
    views = plan.get("views") if isinstance(plan.get("views"), list) else ["main", "side"]
    res = dev_lab.inspect_preview_visual(
        preview_id=pid,
        source_sha256=sha,
        views=views,
        compare_preview_id=str(plan.get("compare_preview_id", "")).strip(),
        compare_sha256=str(plan.get("compare_sha256", "")).strip(),
        design_intent=str(plan.get("design_intent", "")).strip(),
        question=str(plan.get("question", "")).strip(),
        root=ctx.ws_root,
    )
    ok_mv, mv_res = ctx.send_room_move("computer", ctx.thought or f"👁️ 看图审视作品 {pid}") if res.get("ok") else (None, {"skipped": True})
    outcome = {
        "action": "inspect_visual",
        "ok": bool(res.get("ok")), "approach_ok": ok_mv,
        "vision_used": bool(res.get("vision_used")),
        "execution_status": res.get("execution_status", "vision_unavailable"),
        "source_sha256": res.get("source_sha256", sha),
        "visual": res,
        "room_receipt": mv_res,
    }
    for k in ("error", "hint", "available_previews", "error_category", "http_status", "observation"):
        if k in res and res[k] not in (None, ""):
            outcome[k] = res[k]
    return ActionResult(outcome, target_item="computer" if res.get("ok") else "", work_id=pid)
