"""Walk an explicitly chosen room route. No scheduler, goal or destination selection."""
from __future__ import annotations

import json
import time

import world_graph as graph
from room_commit import serialized


def _grid(cell):
    return isinstance(cell, list) and len(cell) == 2 and all(type(v) is int for v in cell)


def _fail(reason):
    return ({"ok": False, "error": reason, "execution_status": reason},
            {"synced": False, "skipped": True})


def _walk(ctx, world, segment, pid):
    """A walk request is only an acknowledgement. Require the actual destination."""
    start, goal = segment["cells"][0], segment["cells"][-1]
    room = segment["room_id"]
    stamp = {"room_pid": pid, "active_room_id": room, "world_version": world["world_version"]}
    result = ctx.http_fn("POST", "/walk_segment", {
        **stamp, "start": start, "grid": goal, "decision_id": ctx.decision_id,
        "door_id": (segment["via_connection"] or {}).get("connection_id", ""),
    })
    if not isinstance(result, dict) or result.get("ok") is not True:
        # Keep only stable bridge reason codes. Never copy arbitrary response text.
        reason = result.get("error") if isinstance(result, dict) else None
        if reason in ("room_busy", "room_changed", "invalid_route", "blocked_landing",
                      "door_changed", "door_unreachable"):
            return reason, ""
        return "walk_rejected", ""
    crossing = result.get("crossing_id", "")
    if not isinstance(crossing, str) or (crossing and not segment["via_connection"]):
        return "invalid_crossing_id", ""
    _, error = _await_arrival(ctx, stamp, goal)
    return error, crossing


def _await_arrival(ctx, stamp, goal):
    deadline = time.monotonic() + 25
    while time.monotonic() < deadline:
        state = ctx.http_fn("GET", "/travel_status", None)
        if (not isinstance(state, dict) or state.get("ok") is not True
                or any(state.get(k) != v for k, v in stamp.items())
                or state.get("decision_id") != ctx.decision_id
                or state.get("autonomy_paused") is not False or state.get("activity_in_progress") is not False
                or type(state.get("walking")) is not bool):
            return {}, "walk_interrupted"
        if state.get("walking") is False:
            if not _grid(state.get("character_grid")) or state["character_grid"] != goal:
                return {}, "door_not_reached"
            if "crossing_id" in stamp and state.get("crossing_complete") is not True:
                return {}, "crossing_interrupted"
            return state, ""
        time.sleep(0.1)
    return {}, "walk_timeout"


def _cross(ctx, world, edge, pid, sync, token):
    # A room switch only starts the final step across the shared wall.
    # Old single-room renderers and non-adjacent portals retain direct sync.
    if not token:
        return sync(ctx)
    receipt = sync(ctx, {"crossing_id": token, "decision_id": ctx.decision_id, "room_pid": pid})
    ack = receipt.get("readback", {})
    stamp = {"room_pid": pid, "active_room_id": edge["to_room"],
             "world_version": world["world_version"], "crossing_id": token}
    if (not receipt.get("synced") or ack.get("execution_status") != "crossing_door"
            or ack.get("walking") is not True or ack.get("crossing_complete") is not False
            or ack.get("decision_id") != ctx.decision_id or any(ack.get(k) != v for k, v in stamp.items())):
        return {"synced": False, "error": receipt.get("error") or "crossing_rejected"}
    state, error = _await_arrival(ctx, stamp, edge["to_cell"])
    if error:
        return {"synced": False, "error": error}
    return {"synced": True, "readback": {**ack, **state, "execution_status": "crossed_door"}}


def enter(ctx, rid, cell, sync, verify):
    """Use existing single-room/world semantics for layouts without physical doors."""
    if cell is not None and not _grid(cell):
        return _fail("invalid_cell")
    try:
        physical = ctx.layout.get("home_suite") or graph.load_world_index(ctx.base_dir).get("home_suite")
        # Legacy offline world editing can select a room with the simulation frozen.
        # Never start a physical trip or move a paused live character.
        if ctx.autonomy_paused and (physical or not ctx.is_isolated):
            return _fail("paused")
        if not physical:
            res = graph.move_character_room(ctx.base_dir, rid, cell, observed_room=ctx.observed_room,
                                            observed_grid=ctx.observed_grid)
            return res, sync(ctx) if res.get("ok") else {"synced": False, "skipped": True}
        if not ctx.apply_to_room or (ctx.is_isolated and getattr(ctx.http_fn, "__name__", "") == "_http_json"):
            return _fail("room_observation_required")
        return _travel(ctx.base_dir, ctx, rid, cell, sync, verify)
    except (OSError, ValueError, KeyError, TypeError, IndexError, RuntimeError, AttributeError):
        return _fail("travel_state_unavailable")


@serialized
def _travel(data_dir, ctx, rid, cell, sync, verify):
    base = data_dir
    index = base / "world_index.json"
    world = json.loads(index.read_text(encoding="utf-8"))
    start = ctx.observed_room
    # Same-room walks require a specific accepted offer or the desktop mat.
    spot = (getattr(ctx, "spot", None) or {}).get("view", {})
    accepted = spot.get("room") == rid and spot.get("cell") == cell and cell is not None
    if start == rid and not accepted and not (getattr(ctx, "desktop_entry", None) and cell is not None and rid == "gallery"):
        return _fail("already_in_room")
    if (not ctx.decision_id or ctx.autonomy_paused or not _grid(ctx.observed_grid)
            or world["active_room_id"] != start or world["character_pose"]["room_id"] != start):
        return _fail("world_sync_pending")
    if rid not in world["rooms"]:
        return _fail("unknown_room")
    # A broken room file must not be interpreted as an empty, traversable room.
    layouts = {}
    for key, meta in world["rooms"].items():
        path = (base / meta["layout_file"]).resolve()
        path.relative_to(base.resolve())
        layout = json.loads(path.read_text(encoding="utf-8"))
        if layout.get("room_id", key) != key or not isinstance(layout.get("items"), list):
            return _fail("invalid_room_layout")
        layouts[key] = layout
    if layouts[start] != ctx.layout:
        return _fail("layout_changed")
    live = ctx.http_fn("GET", "/state", None)
    pid = live.get("room_pid")
    if not pid or live.get("active_room_id") != start or live.get("room_layout") != layouts[start]:
        return _fail("live_room_mismatch")
    # An unspecified landing means stop just inside the last door. Find a
    # reachable door first, including when the middle of the room is occupied.
    goals = [cell] if cell is not None else []
    if cell is None:
        for link in world["connections"]:
            if link["to_room"] == rid:
                goals.append(link["to_cell"])
            elif link["from_room"] == rid and link.get("bidirectional", True):
                goals.append(link["from_cell"])
    for goal in goals:
        route = graph.plan_cross_room_route(base, start, ctx.observed_grid, rid, goal,
                                            world=world, layouts=layouts, verify_roundtrip=True)
        if route.get("ok"):
            break
    else:
        return _fail("route_blocked")
    hops = 0
    for segment in route["segments"]:
        edge = segment["via_connection"]
        crossing = ""
        if edge is None and cell is None:
            break
        if len(segment["cells"]) > 1 or edge:
            error, crossing = _walk(ctx, world, segment, pid)
            if error:
                return _fail(error)
        if json.loads(index.read_text(encoding="utf-8")) != world:
            return _fail("world_changed")
        if edge is None:
            # Explicit destination reached by walking, never by relocating on sync.
            moved = world["character_pose"]["grid"] != cell
            if moved:
                world["character_pose"]["grid"] = cell
                graph.save_world_index(base, world)
            if moved or start == rid:
                receipt = sync(ctx)
                valid, error = verify(base, receipt, expected_character_grid=cell)
                if not valid or receipt.get("skipped"):
                    return _fail(error or "room_readback_failed")
            break
        nxt = edge["to_room"]
        for key in (segment["room_id"], nxt):
            path = base / world["rooms"][key]["layout_file"]
            if json.loads(path.read_text(encoding="utf-8")) != layouts[key]:
                return _fail("layout_changed")
        # Commit only the adjacent landing. A pause or failure never commits
        # the rest of a multi-door trip, nor sends a furniture command.
        world.update(active_room_id=nxt, active_floor=world["rooms"][nxt]["floor"],
                     character_pose={"room_id": nxt, "grid": edge["to_cell"], "yaw_deg": 0.0})
        graph.save_world_index(base, world)
        receipt = _cross(ctx, world, edge, pid, sync, crossing)
        valid, error = verify(base, receipt, expected_character_grid=edge["to_cell"])
        if not valid or receipt.get("skipped"):
            # A pause can race the handoff. Only undo a rejected crossing if
            # the very same room process is still standing at the old door.
            current = ctx.http_fn("GET", "/state", None)
            origin = segment["room_id"]
            at_door = segment["cells"][-1]
            if (current.get("ok") and current.get("room_pid") == pid
                    and current.get("active_room_id") == origin and current.get("character_grid") == at_door
                    and current.get("world_version") == world["world_version"]
                    and json.loads(index.read_text(encoding="utf-8")) == world):
                world.update(active_room_id=origin, active_floor=world["rooms"][origin]["floor"],
                             character_pose={"room_id": origin, "grid": at_door, "yaw_deg": 0.0})
                graph.save_world_index(base, world)
            return _fail(error or "room_readback_failed")
        hops += 1
    return {"ok": True, "execution_status": "entered_room", "room_id": rid,
            "grid": world["character_pose"]["grid"], "floor": world["active_floor"],
            "walked_doors": hops, "route": route}, receipt
