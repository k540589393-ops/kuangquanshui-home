"""真实 Mac 软件观察、QQ 一对一私聊与低风险软件迁移（如 TextEdit）动作。"""
import mac_ui_bridge
import qq_bridge

from .context import ActionContext, ActionResult


def qq_check_messages(ctx: ActionContext, plan: dict) -> ActionResult:
    decision = str(plan.get("decision", "read")).strip().lower()
    if decision in ("defer", "silence"):
        res = qq_bridge.qq_defer_or_silence(
            mode=decision,
            defer_minutes=float(plan.get("defer_minutes", 10.0)),
            reason=str(plan.get("reason") or ctx.thought or ""),
            decision_id=ctx.decision_id,
            data_dir=ctx.base_dir,
        )
        outcome = {
            "action": "qq_check_messages",
            "decision": decision,
            "ok": bool(res.get("ok")),
            "execution_status": res.get("execution_status", "failed"),
            "qq": res,
        }
        # Do NOT interrupt or move her away from her current work when deferring or staying silent!
        return ActionResult(outcome, target_item="")

    res = qq_bridge.qq_observe_and_sync(
        autonomy_paused=ctx.autonomy_paused,
        silent_active=ctx.silent_active,
        decision_id=ctx.decision_id,
        auto_dispatch_reply=True,
        data_dir=ctx.base_dir,
        workspace_root=ctx.ws_root,
        forward_to_dialogue=True,
    )
    outcome = {
        "action": "qq_check_messages",
        "decision": "read",
        "ok": bool(res.get("ok")),
        "execution_status": res.get("execution_status", "failed"),
        "qq": res,
    }
    return ActionResult(outcome, target_item="computer" if res.get("ok") else "")


def qq_send_owner(ctx: ActionContext, plan: dict) -> ActionResult:
    text = str(plan.get("text") or ctx.thought or "").strip()
    res = qq_bridge.qq_send_message(
        text=text,
        decision_id=ctx.decision_id,
        silent_active=ctx.silent_active,
        autonomy_paused=ctx.autonomy_paused,
        data_dir=ctx.base_dir,
    )
    outcome = {
        "action": "qq_send_owner",
        "ok": bool(res.get("ok")),
        "execution_status": res.get("execution_status", "failed"),
        "qq": res,
    }
    return ActionResult(outcome, target_item="computer" if res.get("ok") else "")


def mac_app_operate(ctx: ActionContext, plan: dict) -> ActionResult:
    if ctx.autonomy_paused:
        return ActionResult({"action": "mac_app_operate", "ok": False, "execution_status": "paused_or_takeover", "error": "Autonomy is paused"})
    app_name = str(plan.get("app", "")).strip()
    op = str(plan.get("op", "observe")).strip().lower()
    if op == "textedit_doc" and app_name == "TextEdit":
        rel_path = str(plan.get("path", "notes/test_doc.txt")).strip()
        content = str(plan.get("content", "")).strip()
        res = mac_ui_bridge.textedit_workspace_transfer(
            rel_filename=rel_path,
            content=content,
            workspace_root=ctx.ws_root,
            data_dir=ctx.base_dir,
        )
    else:
        res = mac_ui_bridge.observe_mac_app(app_name, data_dir=ctx.base_dir)
    outcome = {
        "action": "mac_app_operate",
        "app": app_name,
        "op": op,
        "ok": bool(res.get("ok")),
        "execution_status": res.get("execution_status", "failed"),
        "result": res,
    }
    return ActionResult(outcome, target_item="computer" if res.get("ok") else "")
