"""主动与主人对话及长期项目档案管理动作。"""
import dialogue_projects
import home_life

from .context import ActionContext, ActionResult


def chat_owner(ctx: ActionContext, plan: dict) -> ActionResult:
    text = str(plan.get("text") or ctx.thought or "").strip()
    kind = str(plan.get("kind", "chat")).strip()
    project_id = str(plan.get("project_id", "")).strip()
    res = dialogue_projects.send_ai_message(
        text=text,
        kind=kind,
        project_id=project_id,
        decision_id=ctx.decision_id,
        respect_presence=True,
        data_dir=ctx.base_dir,
    )
    outcome = {
        "action": "chat_owner",
        "ok": bool(res.get("ok")),
        "deferred": bool(res.get("deferred", False)),
        "execution_status": res.get("execution_status", "failed"),
        "dialogue": res,
    }
    return ActionResult(outcome, work_id=project_id)


def update_long_project(ctx: ActionContext, plan: dict) -> ActionResult:
    patch = plan.get("project") if isinstance(plan.get("project"), dict) else dict(plan)
    patch = dict(patch)
    wish_ops = plan.get("wish_ops") if "wish_ops" in plan else patch.pop("wish_ops", None)
    patch.pop("wish_ops", None)
    patch.pop("action", None)
    patch.pop("thought", None)
    patch.setdefault("linked_decisions", [ctx.decision_id])
    if ctx.thought and not patch.get("change_note"):
        patch["change_note"] = ctx.thought

    has_project_fields = any(
        k in patch
        for k in (
            "project_id",
            "title",
            "plan",
            "next_step",
            "status",
            "link_wish_ids",
            "unlink_wish_ids",
            "link_artifacts",
            "unlink_artifacts",
            "add_sub_goals",
            "sub_goals",
        )
    )

    if isinstance(wish_ops, dict):
        wish_ops = [wish_ops]
    elif not isinstance(wish_ops, list):
        wish_ops = []

    succeeded_parts: list[dict] = []
    failed_parts: list[dict] = []
    retryable_failed_parts: list[dict] = []

    # 1) Execute project save independently so its receipt is never hidden by wish failures (and vice versa)
    saved = None
    project_receipt: dict = {"attempted": bool(has_project_fields), "ok": False}
    if has_project_fields:
        try:
            refs = ctx.references or {}
            receipt = {
                "decision_id": ctx.decision_id,
                "event_ids": [f["event_id"] for f in refs.get("cited_facts", []) if f.get("event_id")],
                "suggestion_id": refs.get("suggestion_id") or "",
                "reference_ids": [r["decision_id"] for r in refs.get("web_reads", []) if r.get("decision_id")],
            }
            saved = dialogue_projects.save_project(patch, data_dir=ctx.base_dir, workspace_root=ctx.ws_root,
                                                    _reference_receipt=receipt)
            project_receipt = {
                "attempted": True,
                "ok": True,
                "project_id": saved.get("project_id", ""),
                "goal_id": saved.get("linked_goal_id", ""),
            }
            succeeded_parts.append({
                "part": "project",
                "project_id": saved.get("project_id", ""),
                "status": "saved",
            })
        except Exception as exc:
            err_msg = f"{type(exc).__name__}: {exc}"
            is_retryable = isinstance(exc, OSError)
            project_receipt = {
                "attempted": True,
                "ok": False,
                "error": err_msg,
                "error_code": "io_error" if is_retryable else "project_save_error",
                "retryable": is_retryable,
            }
            fail_entry = {
                "part": "project",
                "project_id": str(patch.get("project_id", "")),
                "error": err_msg,
                "error_code": project_receipt["error_code"],
                "retryable": is_retryable,
            }
            failed_parts.append(fail_entry)
            if is_retryable:
                retryable_failed_parts.append(fail_entry)

    # 2) Execute each wish_op with granular per-op receipts
    wish_results: list[dict] = []
    for idx, wop in enumerate(wish_ops[:3]):
        if not isinstance(wop, dict):
            wres = {"ok": False, "op": "invalid", "index": idx, "error": "Invalid wish_op item", "error_code": "invalid_payload", "retryable": False}
        else:
            wres = dict(home_life.apply_character_wish_decision(ctx.base_dir, wop, now_iso=ctx.now_iso))
            wres["index"] = idx
        wish_results.append(wres)
        if wres.get("ok"):
            succeeded_parts.append({
                "part": "wish_op",
                "index": idx,
                "op": wres.get("op", ""),
                "wish_id": wres.get("wish_id") or (wres.get("wish") or {}).get("id", ""),
                "already_applied": bool(wres.get("already_applied", False)),
            })
        else:
            fail_entry = {
                "part": "wish_op",
                "index": idx,
                "op": wres.get("op", str((wop or {}).get("op", "")) if isinstance(wop, dict) else ""),
                "wish_id": wres.get("wish_id") or (str(wop.get("wish_id") or wop.get("id") or "") if isinstance(wop, dict) else ""),
                "error": str(wres.get("error", "wish_op failed")),
                "error_code": str(wres.get("error_code", "wish_error")),
                "retryable": bool(wres.get("retryable", False)),
            }
            failed_parts.append(fail_entry)
            if fail_entry["retryable"]:
                retryable_failed_parts.append(fail_entry)

    # 3) Honest top-level status: NEVER report ok=True when ANY sub-operation failed!
    attempted_any = bool(has_project_fields or wish_results)
    if not attempted_any:
        return ActionResult({
            "action": "update_long_project",
            "ok": False,
            "partial_success": False,
            "execution_status": "empty_update_rejected",
            "error": "No project fields or wish_ops supplied",
            "project_receipt": project_receipt,
            "wish_results": [],
            "succeeded_parts": [],
            "failed_parts": [{"part": "request", "error": "No project fields or wish_ops supplied", "retryable": False}],
            "retryable_failed_parts": [],
        })

    all_ok = len(failed_parts) == 0 and len(succeeded_parts) > 0
    partial_success = len(succeeded_parts) > 0 and len(failed_parts) > 0

    if all_ok:
        exec_status = "project_saved" if has_project_fields else "wish_updated"
    elif partial_success:
        exec_status = "partial_success"
    else:
        if has_project_fields and wish_results:
            exec_status = "project_and_wish_failed"
        elif has_project_fields:
            exec_status = "project_save_failed"
        else:
            exec_status = "wish_update_failed"

    err_summary = "; ".join(f"{f.get('part')}:{f.get('error')}" for f in failed_parts)[:240]
    next_retry_hint = ""
    if partial_success:
        done_desc = ", ".join(
            f"project:{s['project_id']}" if s["part"] == "project" else f"wish_op[{s['index']}]:{s['op']}"
            for s in succeeded_parts
        )
        fail_desc = ", ".join(
            f"{f['part']}[{f.get('index', '-')}] {f.get('op', '')}({f.get('wish_id', '')}): {f['error']} (retryable={f['retryable']})"
            for f in failed_parts
        )
        next_retry_hint = f"已完成部分({done_desc})无需重复写入；仅按需修正或重试失败部分({fail_desc})。"

    outcome: dict = {
        "action": "update_long_project",
        "ok": all_ok,
        "partial_success": partial_success,
        "execution_status": exec_status,
        "project_receipt": project_receipt,
        "wish_results": wish_results,
        "succeeded_parts": succeeded_parts,
        "failed_parts": failed_parts,
        "retryable_failed_parts": retryable_failed_parts,
    }
    if saved is not None:
        outcome["goal_id"] = saved.get("linked_goal_id", "")
        outcome["project"] = saved
    if err_summary:
        outcome["error"] = err_summary
    if next_retry_hint:
        outcome["next_retry_hint"] = next_retry_hint

    work_id = saved["project_id"] if saved is not None else str(patch.get("project_id", ""))
    return ActionResult(outcome, work_id=work_id)
