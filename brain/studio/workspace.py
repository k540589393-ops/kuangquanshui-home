"""Mac 工作区、查资料、编程和工具保存。"""
import ast
import hashlib

import dialogue_projects
import mac_workspace
from .context import ActionContext, ActionResult
from . import tool_learning


def _test_digest(content):
    """Legacy fingerprint for straight-line scripts. New runs record reached assertions."""
    try:
        checks = [ast.dump(n.test) for n in ast.parse(content).body if isinstance(n, ast.Assert)]
    except (SyntaxError, ValueError, TypeError, RecursionError):
        return ""
    return hashlib.sha256(repr(checks).encode()).hexdigest() if checks else ""



def _output_check(plan, root):
    """Freeze the optional comparison before running the script. Never compare truncated output."""
    if "expected_stdout_path" not in plan:
        return ""
    name = str(plan["expected_stdout_path"])
    target = mac_workspace._safe_resolve(root, name, allow_tools=False)
    target.relative_to((root / "workspace").resolve())
    if target.suffix not in (".txt", ".json") or target.stat().st_size > 61440:
        raise ValueError("expected_stdout_path requires a small text fixture")
    return hashlib.sha256(target.read_text(encoding="utf-8").encode()).hexdigest()


def _driver_plan(root, argv):
    """Bind a planned check even if the entrypoint fails before it can run."""
    path = mac_workspace._safe_resolve(root, str(argv[1]), allow_tools=False)
    rel = str(path.relative_to((root / "workspace").resolve()))
    if not path.is_file() or path.stat().st_size > 61440:
        return {}
    raw = path.read_bytes()
    try:
        checks = sorted((n for n in ast.walk(ast.parse(raw)) if isinstance(n, ast.Assert)
                         and not isinstance(n.test, ast.Constant)), key=lambda n: n.lineno)
    except (ValueError, SyntaxError, RecursionError):
        return {}
    if not checks:
        return {}
    return dict(not_started=True, script_rel_path=rel, script_sha256=hashlib.sha256(raw).hexdigest()[:16],
                run_argv=[str(a) for a in argv],
                planned_assert_digest=hashlib.sha256(repr([ast.dump(n.test) for n in checks]).encode()).hexdigest())


def _resolve_explicit_goal_id(ctx: ActionContext, plan: dict) -> str:
    """Resolve an explicit goal_id or registered project's stable linked_goal_id.
    NEVER substitute single-step decision_id as a long-term goal identity."""
    gid = str(plan.get("goal_id", "")).strip()
    if gid:
        return gid
    pid = str(plan.get("project_id", "")).strip()
    if pid:
        proj = dialogue_projects.load_project(pid, ctx.base_dir)
        if proj and proj.get("linked_goal_id"):
            return str(proj["linked_goal_id"]).strip()
    return ""


def web_search(ctx: ActionContext, plan: dict) -> ActionResult:
    query = str(plan.get("query", "")).strip()
    goal_id = _resolve_explicit_goal_id(ctx, plan)
    s_res = mac_workspace.web_search(query, limit=5, root=ctx.ws_root)
    target_item = "computer"
    ok_mv, mv_res = ctx.send_room_move("computer", ctx.thought or f"🔍 查一下：{query[:14]}", interaction_mode="computer_observe")
    mac_workspace.record_learning_experience(
        goal_id=goal_id,
        summary=f"搜索「{query}」获得 {len(s_res.get('results', []))} 条参考结果",
        sources=[r.get("url", "") for r in s_res.get("results", [])[:3]],
        result="searched" if s_res.get("ok") else "no_results",
        data_dir=ctx.base_dir,
        sync_mem0=False,
    )
    outcome = {
        "action": "web_search",
        "ok": bool(s_res.get("ok")), "approach_ok": ok_mv,
        "execution_status": "searched" if s_res.get("ok") else "search_failed",
        "search": s_res,
        "room_receipt": mv_res,
    }
    return ActionResult(outcome, target_item=target_item)


def web_read(ctx: ActionContext, plan: dict) -> ActionResult:
    url = str(plan.get("url", "")).strip()
    goal_id = _resolve_explicit_goal_id(ctx, plan)
    r_res = mac_workspace.web_read(url, root=ctx.ws_root)
    target_item = "computer"
    ok_mv, mv_res = ctx.send_room_move("computer", ctx.thought or "📖 正在阅读参考资料", interaction_mode="computer_observe")
    mac_workspace.record_learning_experience(
        goal_id=goal_id,
        summary=f"阅读网页「{r_res.get('title', url)}」",
        sources=[url],
        result="read" if r_res.get("ok") else "read_failed",
        data_dir=ctx.base_dir,
        sync_mem0=False,
    )
    outcome = {
        "action": "web_read",
        "ok": bool(r_res.get("ok")), "approach_ok": ok_mv,
        "execution_status": "read" if r_res.get("ok") else "read_failed",
        "web_page": {k: v for k, v in r_res.items() if k != "content"},
        "content_preview": str(r_res.get("content", ""))[:600],
        "room_receipt": mv_res,
    }
    return ActionResult(outcome, target_item=target_item)


def read_workspace(ctx: ActionContext, plan: dict) -> ActionResult:
    if plan.get("op")=="tool_card":
        return tool_learning.choose(ctx,plan,inspect=True)
    target_item = ""
    rel_path = str(plan.get("path", "")).strip()
    try:
        rd = mac_workspace.workspace_read(
            rel_path, root=ctx.ws_root, max_chars=mac_workspace.READ_PAGE_CHARS,
            offset=plan.get("offset", 0), expected_sha256=plan.get("expected_sha256", ""),
        )
        target_item = "computer"
        ok_mv, mv_res = ctx.send_room_move("computer", ctx.thought or f"📖 查看 {rel_path}", interaction_mode="computer_observe")
        outcome = {
            "action": "read_workspace",
            "ok": bool(rd.get("ok")), "approach_ok": ok_mv,
            "execution_status": "read" if rd.get("ok") else "read_failed",
            "file": rd,
            "room_receipt": mv_res,
        }
    except Exception as exc:
        outcome = {"action": "read_workspace", "ok": False, "execution_status": "workspace_error", "error": str(exc)}
    return ActionResult(outcome, target_item=target_item)


def code_workspace(ctx: ActionContext, plan: dict) -> ActionResult:
    if plan.get("op")=="use_tool":
        return tool_learning.choose(ctx,plan)
    target_item = ""
    work_id = ""
    rel_path = str(plan.get("path", "")).strip()
    content = plan.get("content")
    run_argv = plan.get("run_argv")
    goal_id = _resolve_explicit_goal_id(ctx, plan)
    write_res = {"skipped": True}
    run_res = {"skipped": True}
    did_write = False
    did_run = False
    ok_write = True
    ok_run = False
    try:
        options = {}
        if plan.get("read_shared_items") is True:
            if ctx.shared_items is None:
                raise ValueError("shared_items_unavailable")
            options["shared_items"] = ctx.shared_items
        if plan.get("read_surfaces") is True:
            if ctx.surfaces is None:
                raise ValueError("surfaces_unavailable")
            options["surfaces"] = ctx.surfaces
        if plan.get("read_observations") is True:
            if ctx.observations is None:
                raise ValueError("observations_unavailable")
            options["observations"] = ctx.observations
        if plan.get("read_kitchen_stock") is True:
            if ctx.kitchen_stock is None:
                raise ValueError("kitchen_stock_unavailable")
            options["kitchen_stock"] = ctx.kitchen_stock
        expected = _output_check(plan, ctx.ws_root)
        test_argv = plan.get("test_argv")
        if test_argv is not None and (expected or not isinstance(test_argv, list) or len(test_argv) < 2
                or test_argv[0] != "python3" or not str(test_argv[1]).endswith(".py")
                or not isinstance(run_argv, list) or len(run_argv) < 2 or run_argv[0] != "python3"
                or not str(run_argv[1]).endswith(".py") or (content is not None and not rel_path.endswith(".py"))):
            raise ValueError("test_argv needs a separate Python test script and a written Python entrypoint")
        driver_plan = _driver_plan(ctx.ws_root, test_argv) if test_argv else {}
        if rel_path and content is not None:
            write_res = mac_workspace.workspace_write(rel_path, str(content), root=ctx.ws_root)
            did_write = True
            ok_write = bool(write_res.get("ok"))
            work_id = rel_path
        if ok_write and isinstance(run_argv, list) and len(run_argv) > 0:
            run_res = mac_workspace.workspace_run(
                run_argv,
                root=ctx.ws_root,
                provenance=ctx.trusted_provenance,
                decision_id=ctx.decision_id,
                project_id=str(plan.get("project_id", "")).strip(),
                **options,
            )
            did_run = True
            ok_run = bool(run_res.get("ok"))
            if expected and run_res.get("stdout_sha256"):
                run_res["expected_stdout_sha256"] = expected
                run_res["output_matches"] = expected == run_res["stdout_sha256"]
                ok_run = ok_run and run_res["output_matches"]

        target_item = "computer"
        comp_mode = "computer_type" if did_write else "computer_observe"
        ok_mv, mv_res = ctx.send_room_move("computer", ctx.thought or f"💻 编辑 {rel_path}", interaction_mode=comp_mode)

        # TRUTHFULNESS: bind BOTH canonical entrypoint path AND source SHA-256!
        # Identical-content different-entrypoint (e.g. write new.py + run other.py) is NEVER verified!
        write_sha = str(write_res.get("source_sha256") or "").strip() if did_write else ""
        run_sha = str(run_res.get("script_sha256") or "").strip() if did_run else ""
        written_rel = str(write_res.get("written_rel_path") or rel_path or "").strip().removeprefix("workspace/").lstrip("./") if did_write else ""
        run_rel = str(run_res.get("script_rel_path") or "").strip().removeprefix("workspace/").lstrip("./") if did_run else ""
        same_entry = bool(written_rel and run_rel and written_rel == run_rel)
        ran_written_version = bool(write_sha and run_sha and write_sha == run_sha and same_entry) if (did_write and did_run) else (did_run and not did_write)
        run_target_mismatch = bool(did_write and did_run and not ran_written_version)

        check = {}
        digest = ""
        if ran_written_version and run_rel and run_sha:
            if test_argv is not None and ok_run:
                check = mac_workspace.workspace_run(test_argv, root=ctx.ws_root,
                                                    observe_module=run_rel, provenance="test_driver",
                                                    decision_id=ctx.decision_id)
                if (check.get("observed_module") == {"path": run_rel, "sha256": run_sha}
                        and check.get("script_rel_path") != run_rel and check.get("script_sha256")
                        and check.get("assert_digest")):
                    digest = "driver:" + check["script_sha256"]
                ok_run = bool(digest and check.get("ok"))
            elif (driver_plan and driver_plan["script_rel_path"] != run_rel
                  and run_res.get("returncode", -1) > 0):
                check = driver_plan
                digest = "driver:" + check["script_sha256"]
            elif expected and run_res.get("stdout_sha256"):
                digest = "stdout:" + expected
            elif test_argv is None:
                digest = run_res.get("assert_digest") or run_res.get("unreached_assert_digest", "")
        if not ok_write:
            exec_status = "write_failed"
            overall_ok = False
            tested = False
            test_passed = False
            learn_result = "write_failed"
        elif did_write and did_run and not ran_written_version:
            exec_status = "written_unverified_other_ran" if run_rel else "written_run_unconfirmed"
            overall_ok = ok_run
            tested = False
            test_passed = False
            learn_result = exec_status
        elif did_run:
            exec_status = "executed_passed" if ok_run else "executed_failed"
            overall_ok = ok_run
            tested = True
            test_passed = ok_run
            learn_result = "executed_passed" if ok_run else "executed_failed"
        elif did_write:
            exec_status = "written_untested"
            overall_ok = True
            tested = False
            test_passed = False
            learn_result = "written_untested"
        else:
            exec_status = "no_code_or_cmd"
            overall_ok = False
            tested = False
            test_passed = False
            learn_result = "rejected"

        mac_workspace.record_learning_experience(
            goal_id=goal_id,
            summary=f"工作区操作 {rel_path or run_argv}（状态：{exec_status}）",
            difficulty=str(check.get("stderr") or check.get("error") or run_res.get("stderr")
                           or run_res.get("error") or ("stdout_mismatch" if run_res.get("output_matches") is False else ""))[:200] if (did_run and not ok_run) else ("运行了其他脚本，新写入版本尚未验证" if run_target_mismatch else ""),
            files=[rel_path] if rel_path else [],
            result=learn_result,
            decision_id=ctx.decision_id,
            source_sha256=str(write_sha or run_sha),
            reused_tools=run_res.get("reused_tools", []) if isinstance(run_res, dict) else [],
            data_dir=ctx.base_dir,
            sync_mem0=False,
        )
        outcome = {
            "action": "code_workspace",
            "ok": overall_ok,
            "tested": tested,
            "test_passed": test_passed,
            "execution_status": exec_status,
            "goal_id": goal_id,
            "source_sha256": str(write_sha or run_sha),
            "written_sha256": write_sha,
            "approach_ok": ok_mv,
            "test_digest": digest,
            "test_run": check,
            "error": ("stdout_mismatch" if run_res.get("output_matches") is False and run_res.get("ok")
                      else "test_target_unconfirmed" if check and not digest
                      else str(check.get("stderr") or check.get("error") or "")[-220:] if check and not ok_run else ""),
            "written_rel_path": written_rel,
            "run_script_sha256": run_sha,
            "run_script_rel_path": run_rel,
            "run_argv": run_res.get("run_argv", list(run_argv or [])) if isinstance(run_res, dict) else [],
            "ran_written_version": ran_written_version,
            "run_target_mismatch": run_target_mismatch,
            "reused_tools": run_res.get("reused_tools", []) if isinstance(run_res, dict) else [],
            "write": write_res,
            "run": run_res,
            "room_receipt": mv_res,
        }
    except Exception as exc:
        outcome = {
            "action": "code_workspace",
            "ok": False,
            "tested": False,
            "test_passed": False,
            "execution_status": "workspace_error",
            "error": f"{type(exc).__name__}: {exc}",
        }
    return ActionResult(outcome, target_item=target_item, work_id=work_id)


def save_reusable_tool(ctx: ActionContext, plan: dict) -> ActionResult:
    tid = str(plan.get("tool_id", "")).strip()
    tname = str(plan.get("name", tid)).strip()
    src_path = str(plan.get("src_path", "")).strip()
    desc = str(plan.get("description", "")).strip()
    verify_argv = plan.get("verify_argv")
    goal_id = _resolve_explicit_goal_id(ctx, plan)
    if plan.get("op") == "recover_transaction":
        from studio.tool_versions import recover_tool
        res = recover_tool(ctx.ws_root, tid)
        return ActionResult({"action": "save_reusable_tool", **res,
                             "execution_status": "tool_recovered" if res["ok"] else "recovery_refused"}, work_id=tid)
    if plan.get("op") == "restore_version":
        from studio.tool_versions import publish
        restored = publish(mac_workspace.ensure_workspace(ctx.ws_root), {"id": tid},
                           expected=str(plan.get("expected_sha256", "")),
                           restore=str(plan.get("version_sha256", "")))
        moved, receipt = tool_learning.desk(ctx,"restore" if restored.get("ok") else "failure")
        return ActionResult({"action": "save_reusable_tool", "ok": bool(restored.get("ok")),
                             "approach_ok":moved,"room_receipt":receipt,
                             "execution_status": "tool_restored" if restored.get("ok") else "restore_refused",
                             "source_sha256": restored.get("tool", {}).get("source_sha256", ""),
                             "goal_id": goal_id, "tool": restored}, target_item="computer", work_id=tid)
    t_res = mac_workspace.tool_save(tid, tname, src_path, desc, verified_cmd=verify_argv, root=ctx.ws_root,
                                    cases=plan.get("cases"),expected_sha256=plan.get("expected_sha256"))
    work_id = str((t_res.get("tool") or {}).get("id") or tid)
    target_item = "computer"
    step = ("verify" if t_res.get("verified") else "draft") if t_res.get("ok") else "failure"
    ok_mv, mv_res = tool_learning.desk(ctx,step)
    is_verified = bool(t_res.get("verified", False))
    learn_res = {}
    if t_res.get("ok"):
        # TRUTHFULNESS: only verified tools get result="solved" & Mem0 sync; unverified drafts stay draft_unverified!
        learn_res = mac_workspace.record_learning_experience(
            goal_id=goal_id,
            summary=f"{'验证并入库' if is_verified else '保存未验证草稿'}工具「{tname}」：{desc}",
            files=[src_path, t_res["tool"]["file"]],
            result="solved" if is_verified else "draft_unverified",
            tool_id=work_id,
            decision_id=ctx.decision_id,
            source_sha256=str(t_res.get("tool", {}).get("source_sha256", "")),
            data_dir=ctx.base_dir,
            sync_mem0=bool(is_verified and not ctx.is_isolated),
        )
    exec_status = (
        "tool_verified_saved"
        if (t_res.get("ok") and is_verified)
        else ("draft_saved_unverified" if t_res.get("ok") else str(t_res.get("status", "tool_verify_failed")))
    )
    outcome = {
        "action": "save_reusable_tool",
        "ok": bool(t_res.get("ok")), "approach_ok": ok_mv,
        "verified": is_verified,
        "error": str(t_res.get("error", ""))[:150],
        "execution_status": exec_status,
        "goal_id": goal_id,
        "source_sha256": str(t_res.get("tool", {}).get("source_sha256", "")),
        "tool": t_res,
        "learning": learn_res,
        "room_receipt": mv_res,
    }
    return ActionResult(outcome, target_item=target_item, work_id=work_id)
