"""日常活动、保持当前状态与绘画。"""
import datetime
from dataclasses import replace

import canvas_studio
import sleep_schedule
import world_graph

from . import folio, kitchen, penbox, rooms, world
from .context import ActionContext, ActionResult


def _parse_ctx_now(now_iso: str) -> datetime.datetime:
    try:
        return datetime.datetime.fromisoformat(str(now_iso))
    except ValueError:
        return datetime.datetime.now()


def _observed_rest(ctx: ActionContext) -> bool:
    # Internal provenance only. The model cannot declare elapsed rest in its plan.
    return bool(ctx.decision_id and ctx.trusted_provenance in ("scheduled_heartbeat", "focus_continuation"))


def no_op(ctx: ActionContext, plan: dict) -> ActionResult:
    # Respect non-action strictly: NEVER call /use_furniture, NEVER move, NEVER force speech!
    # When connected to a live room, register an authoritative hold lock so local_idle_fallback cannot hijack her!
    hold_duration = 360.0
    parsed_sleep = sleep_schedule.parse_voluntary_wake_time(plan, _parse_ctx_now(ctx.now_iso))
    if parsed_sleep is not None:
        hold_duration = max(360.0, min(1800.0, parsed_sleep[1] * 60.0))
    hold_res: dict = {"skipped": True}
    hold_ok = True
    if ctx.apply_to_room:
        try:
            hold_res = ctx.http_fn("POST", "/hold_decision", {
                "decision_id": ctx.decision_id,
                "decision_source": "autonomous_studio",
                "mode": ctx.action,
                "duration_seconds": hold_duration,
                "observed_rest": ctx.action == "rest" and _observed_rest(ctx),
            })
            hold_ok = isinstance(hold_res, dict) and bool(hold_res.get("ok", False))
        except Exception as exc:
            hold_ok = False
            hold_res = {"ok": False, "error": str(exc)}
    outcome = {
        "action": ctx.action,
        "ok": hold_ok,
        "execution_status": "no_op_respected" if hold_ok else "hold_failed",
        "interrupted_current": False,
        "room_hold": hold_res,
        **({"rest_place": "here" if plan.get("in_place") is True else "here_unspecified"}
           if ctx.action == "rest" else {}),
    }
    return ActionResult(outcome)


def rest(ctx: ActionContext, plan: dict) -> ActionResult:
    if ctx.autonomy_paused:
        return ActionResult({"action": ctx.action, "ok": False, "execution_status": "autonomy_paused"})
    if plan.get("in_place") is True:
        return no_op(ctx, plan)
    if plan.get("item_id") and not plan.get("room_id") and (ctx.base_dir / "world_index.json").exists():
        if not any(it.get("id") == plan["item_id"] and it.get("type") == "bed"
                   for it in ctx.layout.get("items", [])):
            return ActionResult(dict(action="rest", ok=False, execution_status="bed_room_required"))
    if (ctx.base_dir / "world_index.json").exists() and not str(plan.get("room_id") or "").strip():
        if not rooms.fixture_id(ctx.layout, "bed"):
            # Rest in place. The existence of a bedroom is not consent to move.
            return no_op(ctx, plan)
    return _use_item(ctx, plan, "bed")


def daily_activity(ctx: ActionContext, plan: dict) -> ActionResult:
    return _use_item(ctx, plan, str(plan.get("item_id") or "").strip())


def _ready(ctx, rid, cell, layout, version):
    state = ctx.http_fn("GET", "/state", None)
    if (world_graph._pair(cell) and isinstance(state, dict) and state.get("ok") is True
            and state.get("active_room_id") == rid and state.get("character_grid") == cell
            and state.get("room_layout") == layout and state.get("world_version") == version
            and state.get("autonomy_paused") is False and state.get("walking") is False
            and state.get("activity_in_progress") is False):
        return state
    return {}


def _use_item(ctx: ActionContext, plan: dict, item_id: str) -> ActionResult:
    """Only an explicit room selection may lead to travel. Entry is never proof of use."""
    from . import kitchen
    extra = {}
    outcome = {"action": ctx.action, "item_id": item_id, "ok": False}

    def reject(reason):
        return ActionResult({**outcome, "execution_status": reason, "error": reason})

    if ctx.autonomy_paused:
        return reject("autonomy_paused")
    indexed = (ctx.base_dir / "world_index.json").exists()
    index = world_graph.load_world_index(ctx.base_dir)
    start = index.get("active_room_id")
    rid = str(plan.get("room_id") or "").strip() or start
    outcome["room_id"] = rid
    if not start or (ctx.observed_room and indexed and start != ctx.observed_room):
        return reject("world_sync_pending")
    if rid not in index["rooms"]:
        return reject("unknown_room")
    remote = rid != start
    if ctx.action == "daily_activity" and "facility" in plan and ctx.facility_view is not None:
        from . import facilities
        if "item_id" in plan and not isinstance(plan["item_id"], str):
            return reject("facility_item_required")
        item_id, spec, reason = facilities.bind(ctx.facility_view, rid, item_id, plan["facility"])
        outcome["item_id"] = item_id
        if reason:
            return reject(reason)
        plan = dict(plan, facility=spec)
    layout = ctx.layout
    try:
        if remote:
            if (not ctx.apply_to_room or not ctx.observed_room or not ctx.decision_id
                    or not world_graph._pair(ctx.observed_grid)):
                return reject("room_observation_required")
            layouts = {r: rooms.read_layout(ctx.base_dir, r, m) for r, m in index["rooms"].items()}
            layout = layouts[rid]
        if ctx.action == "rest" and indexed:
            item_id = str(plan.get("item_id") or "").strip() or rooms.fixture_id(layout, "bed")
            outcome["item_id"] = item_id
        matches = [it for it in layout["items"] if it.get("id") == item_id]
        if ctx.action == "rest" and not indexed and not matches:
            matches = [{"type": "bed"}]  # Legacy single-room bridge resolves the built-in bed.
        if not item_id or len(matches) != 1 or (ctx.action == "rest" and matches[0].get("type") != "bed"):
            return reject("rejected_invalid_item")
        item = matches[0]
        if rooms.retired(item):
            return reject("rejected_invalid_item")
        outcome["item_type"] = item.get("type", "")
        if item.get("type") == "custom":
            for field in ("piece_id", "install_id", "purpose"):
                if item.get(field):
                    outcome[field] = item[field]
        mode = str(plan.get("interaction_mode") or "").strip()
        if mode and mode not in rooms.modes(item):
            return reject("rejected_invalid_interaction")
        if not mode:
            mode = rooms.default_mode(item)
        outcome["interaction_mode"] = mode
        require_readback = remote or (ctx.apply_to_room and ctx.layout.get("home_suite"))
        kind = item.get("type", "")
        kitchen_item = kind in kitchen.KINDS and ctx.action == "daily_activity"
        if "cooking" in plan and (not kitchen_item or not require_readback or not isinstance(plan["cooking"], dict)):
            return reject("invalid_kitchen_request")
        if mode == "check_mail" and (not require_readback or kind != "photo_wall" or ctx.action != "daily_activity"
                                     or not ctx.kitchen_pid or not ctx.decision_id or ctx.silent_active):
            return reject("foyer_unavailable")
        if mode in kitchen.LOUNGE and (not require_readback or ctx.action != "daily_activity" or kind != kitchen.LOUNGE[mode]):
            return reject("invalid_lounge_request")
        if "facility" in plan:
            from . import facilities
            # Some plans echo the advertised inspection pose alongside an
            # explicit control. A pose alone must never imply a control.
            spec = plan["facility"]
            op = spec.get("op") if isinstance(spec, dict) else None
            same_pose = (isinstance(op,str) and (
                (kind == "custom" and op in facilities.CONTROL_OPS)
                or (kind == "linen_rack" and op in facilities.LINEN_OPS))
                and plan.get("interaction_mode") == facilities.POSES[op])
            if (not require_readback or ctx.action != "daily_activity" or "cooking" in plan
                    or (plan.get("interaction_mode") and not same_pose)):
                return reject("invalid_facility_request")
        if require_readback:
            state = _ready(ctx, start, ctx.observed_grid, ctx.layout, index["world_version"])
            if not state:
                return reject("room_changed_or_busy")
            if "facility" in plan:
                extra=facilities.request(ctx,state,rid,item_id,plan["facility"],item.get("install_id",""))
                if not extra:
                    return reject("facility_unavailable_or_changed")
                mode=facilities.POSES[plan["facility"]["op"]]
                outcome.update(interaction_mode=mode,facility_op=plan["facility"]["op"])
            if mode == "check_mail":
                extra = kitchen._credentials(ctx.base_dir, state)
                if (not extra or state.get("room_pid") != ctx.kitchen_pid
                        or not kitchen._call(ctx.http_fn, extra, "foyer_check").get("ok")):
                    return reject("foyer_unavailable")
            if mode in kitchen.LOUNGE:
                extra, error = kitchen.lounge_request(ctx, state, kind, mode)
                if error:
                    return reject(error)
            if kitchen_item and kind == "stove" and ctx.kitchen_pid and "cooking" not in plan:
                return reject("recipe_required")
            if kitchen_item and "facility" not in plan and ("cooking" in plan or (state.get("kitchen_available") and kind == "dining_table")):
                mode = kitchen.KINDS[kind]
                op = plan.get("cooking", {}).get("op")
                if kind == "dining_table" and op in ("sit", "arrange", "park_bowl", "lift_bowl", "carry_plate", "halve_loaf"):
                    mode = "table_sit" if op == "sit" else "plate_food"
                elif kind == "stove" and op == "split":
                    mode = "split_food"
                outcome["interaction_mode"] = mode
                extra, error = kitchen.request(ctx, state, kind, plan.get("cooking", {"op": "simple"}))
                if error:
                    return reject(error)
            if remote:
                route = rooms.route_to_item(ctx.base_dir, index, layouts, start, ctx.observed_grid, rid, item)
                if not route.get("ok"):
                    return reject("route_blocked")
                landing = route["segments"][-1]["cells"][0]
                entry = world.world_expand(ctx, {"op": "enter_room", "room_id": rid, "grid": landing}).outcome
                outcome["room_entry"] = {k: entry.get(k) for k in (
                    "ok", "room_id", "execution_status", "sync_state", "transition_mode", "route_segments")}
                if not entry.get("ok") or entry.get("sync_state") != "synced":
                    return reject("room_entry_failed")
                verified, error = world._verify_live_world_readback(
                    ctx.base_dir, entry["live_sync"], expected_character_grid=landing, expected_item_id=item_id)
                if not verified:
                    return reject(error)
                pid = state.get("room_pid")
                state = _ready(ctx, rid, landing, layout, index["world_version"])
                if not state or not pid or state.get("room_pid") != pid:
                    return reject("room_changed_or_busy")
            ctx = replace(ctx, observed_room=rid, observed_grid=state["character_grid"], layout=layout,
                          silent_active=ctx.silent_active or bool((state.get("silent_mode") or {}).get("active")))
    except (OSError, ValueError, KeyError, TypeError, IndexError, RuntimeError):
        return reject("room_state_unavailable")
    bubble = "" if "facility" in extra or mode == "check_mail" or item.get("type") in rooms.PRIVATE_ITEMS or item_id in rooms.PRIVATE_ITEMS else ctx.thought
    rest = item.get("type") == "bed" and mode == "sleep" and _observed_rest(ctx)
    if rest:
        extra["observed_rest"] = True
    ok, receipt = ctx.send_room_move(item_id, bubble, interaction_mode=mode, extra=extra or None)
    if require_readback and ok and (
            receipt.get("active_room_id") != rid or receipt.get("item_id") != item_id
            or receipt.get("decision_id") != ctx.decision_id):
        return reject("invalid_room_receipt")
    if remote and ok and item.get("type") == "bed" and mode == "sleep":
        outcome["arrival_layout_version"] = layout.get("layout_version", 1)
    return ActionResult({**outcome, "ok": ok, "execution_status": "accepted" if ok else "failed",
                         "room_receipt": receipt}, target_item=item_id if ok else "")


def respond_owner(ctx: ActionContext, plan: dict) -> ActionResult:
    """Expressive non-blocking response to an owner click/presence/showcase event,
    or explicit decline/silence (`mode="none"`). Never forces speech or wakes sleep."""
    mode = str(plan.get("mode", "none")).strip().lower()
    if mode not in ("glance", "nod", "tilt", "wave", "showcase", "none"):
        mode = "none"
    say = "" if ctx.silent_active else str(plan.get("say") or plan.get("text") or "").strip()[:80]
    imode = str(plan.get("interaction_mode", "")).strip()
    if not ctx.apply_to_room:
        return ActionResult({
            "action": "respond_owner",
            "mode": mode,
            "say": say,
            "ok": True,
            "isolated": True,
            "execution_status": "expressed" if mode != "none" else "silent_or_declined",
        })
    try:
        res = ctx.http_fn("POST", "/character_express", {
            "mode": mode,
            "text": say,
            "trigger": "model_choice",
            "interaction_mode": imode,
        })
        ok = isinstance(res, dict) and bool(res.get("ok", False))
        return ActionResult({
            "action": "respond_owner",
            "mode": mode,
            "say": say,
            "ok": ok,
            "execution_status": "expressed" if (ok and res.get("expressed")) else "silent_or_declined",
            "room_receipt": res,
        })
    except Exception as exc:
        return ActionResult({
            "action": "respond_owner",
            "mode": mode,
            "ok": False,
            "execution_status": "express_failed",
            "error": str(exc),
        })


def paint_canvas(ctx: ActionContext, plan: dict) -> ActionResult:
    target_item = ""
    work_id = ""
    mode = str(plan.get("mode", "resume")).strip().lower()
    aid = str(plan.get("artwork_id", "")).strip()
    if mode != "new" and not aid and ctx.current_canvas.get("ok"):
        aid = str(ctx.current_canvas.get("artwork_id", ""))
    title = str(plan.get("title", "")).strip() or "无题"
    ops = plan.get("operations") or []
    easel = rooms.fixture_id(ctx.layout, "easel") if (ctx.base_dir / "world_index.json").exists() else "easel"
    if plan.get("room_id") and (plan["room_id"] != ctx.observed_room or not easel):
        return ActionResult({"action": "paint_canvas", "ok": False, "execution_status": "visit_easel_first"})
    sync_flag = ctx.sync_room and bool(easel)
    try:
        ops, tool = penbox.resolve(ctx, plan, mode, easel, ops)
        source = folio.source(ctx, plan, ops, mode, easel)
        meal = None
        if "meal_id" in plan:
            chosen = plan["meal_id"]
            fingerprint = (ctx.meal_sources or {}).get(chosen) if isinstance(chosen, str) else None
            if not (mode == "new" and easel and ops and fingerprint and ctx.kitchen_pid):
                raise ValueError("invalid_meal_sketch")
            live = ctx.http_fn("GET", "/state", None)
            auth, view = kitchen.prepare(ctx.base_dir, live, ctx.http_fn)
            if (auth.get("room_pid") != ctx.kitchen_pid or live.get("active_room_id") != ctx.observed_room
                    or kitchen.meal_sources(view).get(chosen) != fingerprint):
                raise ValueError("meal_changed")
            meal = {"serving": chosen, "source": fingerprint}
        expected = (ctx.canvas_versions or {}).get(aid)
        if "draft_version" in plan and (not expected or plan["draft_version"] != expected):
            raise ValueError("draft_changed")
        if mode == "new":
            if not aid:
                aid = f"art_{datetime.datetime.now():%Y%m%d_%H%M%S_%f}"
            c_res = canvas_studio.create_canvas(aid, title, data_dir=ctx.base_dir, sync_room=sync_flag, operations=ops, meal=meal, tool=tool, source=source,
                width=plan.get("width", canvas_studio.SIZE), height=plan.get("height", canvas_studio.SIZE))
            if c_res.get("ok"):
                aid = c_res.get("artwork_id") or c_res["canvas"]["artwork_id"]
                c_res.pop("canvas", None)
        elif mode == "resume":
            if not aid:
                raise ValueError("No active canvas to resume")
            c_res = canvas_studio.apply_strokes(aid, list(ops), data_dir=ctx.base_dir, sync_room=sync_flag, expected_version=expected, tool=tool)
        elif mode == "reopen":
            if not aid:
                raise ValueError("No canvas specified to reopen")
            if ops:
                c_res = canvas_studio.apply_strokes(aid, list(ops), data_dir=ctx.base_dir, sync_room=sync_flag, reopen=True, expected_version=expected, tool=tool)
            else:
                c_res = canvas_studio.set_canvas_status(aid, "in_progress", data_dir=ctx.base_dir, sync_room=sync_flag)
        elif mode in ("pause", "paused"):
            c_res = canvas_studio.set_canvas_status(aid, "paused", data_dir=ctx.base_dir, sync_room=sync_flag)
        elif mode in ("complete", "completed"):
            if ops:
                c_res = canvas_studio.apply_strokes(aid, list(ops), data_dir=ctx.base_dir, sync_room=sync_flag, complete=True, expected_version=expected, tool=tool)
            else:
                c_res = canvas_studio.set_canvas_status(aid, "completed", data_dir=ctx.base_dir, sync_room=sync_flag)
        else:
            raise ValueError(f"Unsupported paint_canvas mode: {mode}")

        path = c_res.pop("brush_path", [])
        work_id = aid
        if c_res.get("ok") and (not easel or c_res.get("room_sync",{}).get("ok") is False):
            return ActionResult({
                "action": "paint_canvas", "mode": mode, "artwork_id": aid, "ok": True,
                "execution_status": "canvas_saved", "canvas_receipt": c_res,
                "room_receipt": {"skipped": True, "reason": "easel_not_in_current_room" if not easel else "display_sync_failed"},
            }, work_id=aid)
        if c_res.get("ok"):
            target_item = easel
            if "pixels" not in c_res:
                full_c = canvas_studio.read_canvas(aid, data_dir=ctx.base_dir)
                if full_c.get("ok") and isinstance(full_c.get("pixels"), list):
                    c_res["pixels"] = full_c["pixels"]
            # Use the rasterized cells, including lines, fills and erasures.
            # At most 16 contacts fit the existing 13-second brush animation.
            if len(path) > 16:
                path = [path[round(i * (len(path)-1) / 15)] for i in range(16)]
            imode = "paint_strokes" if path else "paint_inspect"
            cells = [pt[:2] for pt in path] if len({pt[2] for pt in path}) == 1 else path
            extra = {"stroke_cells": cells, "stroke_color": path[0][2]} if path else None
            if mode == "new" and c_res.get("width") != c_res.get("height"):
                extra = extra or {}
                extra["paint_step"] = "wide" if c_res["width"] > c_res["height"] else "tall"
            if c_res.get("continued") or c_res.get("meal_sketch"):
                extra["paint_step"] = "continue" if c_res.get("continued") else "meal"
            elif source:
                extra["paint_step"] = c_res["new_subject"]
            elif tool:
                extra["paint_step"] = tool["kind"]
            elif mode in ("pause", "paused"):
                extra = {"paint_step": "pause"}
            ok_mv, mv_res = ctx.send_room_move(easel, ctx.thought, interaction_mode=imode, extra=extra)
            outcome = {
                "action": "paint_canvas",
                "mode": mode,
                "artwork_id": aid,
                "ok": True,
                "execution_status": "accepted" if ok_mv else "canvas_saved",
                "canvas_receipt": c_res,
                "room_receipt": mv_res,
            }
        else:
            outcome = {
                "action": "paint_canvas",
                "mode": mode,
                "artwork_id": aid,
                "ok": False,
                "execution_status": "canvas_error",
                "canvas_receipt": c_res,
            }
    except Exception as exc:
        if work_id and c_res.get("ok"):
            return ActionResult({"action":"paint_canvas", "mode":mode, "artwork_id":aid,
                "ok":True, "execution_status":"canvas_saved", "canvas_receipt":c_res,
                "room_receipt":{"ok":False, "error":type(exc).__name__}}, work_id=aid)
        outcome = {
            "action": "paint_canvas",
            "mode": mode,
            "artwork_id": aid,
            "ok": False,
            "execution_status": "canvas_error",
            "error": f"{type(exc).__name__}: {exc}",
        }
    return ActionResult(outcome, target_item=target_item, work_id=work_id)
