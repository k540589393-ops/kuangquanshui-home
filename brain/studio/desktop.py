"""Only a live, private session can project the existing rig onto the desktop."""

from . import kitchen, world
from .context import ActionResult


def visit(ctx, op, activity):
    ticket = ctx.desktop_entry
    leaving = op == "desktop_visit"

    def result(ok, status):
        return ActionResult(dict(action=ctx.action, op=op, ok=ok, execution_status=status))

    if (not ctx.apply_to_room or not ctx.kitchen_pid or not ctx.decision_id or ctx.autonomy_paused
            or ctx.silent_active or not ctx.layout.get("home_suite") or not isinstance(ticket, dict)
            or ticket.get("state") != ("home" if leaving else "outside") or type(ticket.get("rev")) is not int):
        return result(False, "desktop_unavailable")
    if not isinstance(activity, str) or activity not in ("idle","stroll","sit","show") or (leaving and activity=="show"):
        return result(False, "desktop_activity_unavailable")
    live = ctx.http_fn("GET", "/state", None)
    auth = kitchen._credentials(ctx.base_dir, live)
    if (not auth or auth["room_pid"] != ctx.kitchen_pid or live.get("active_room_id") != ctx.observed_room
            or live.get("character_grid") != ctx.observed_grid or live.get("walking") or live.get("activity_in_progress")):
        return result(False, "desktop_busy")
    if leaving:
        grid = ticket.get("grid")
        if not isinstance(grid, list) or len(grid) != 2 or any(type(v) is not int for v in grid):
            return result(False, "entry_changed")
        fresh = kitchen._call(ctx.http_fn, auth, "context").get("view", {}).get("desktop_entry")
        if fresh != ticket:
            return result(False, "entry_changed")
        route = world.world_expand(ctx, dict(op="enter_room", room_id="gallery", grid=grid))
        if not route.outcome.get("ok"):
            return result(False, "entry_unreachable")
    order = {"op": op, "activity": activity, "rev": ticket["rev"], "grid": ticket.get("grid")}
    answer = kitchen._call(ctx.http_fn, auth, "desktop_entry", decision=ctx.decision_id, order=order)
    if answer.get("ok") is not True:
        return result(False, "entry_changed")
    if op=="desktop_activity":
        return result(True, "desktop_"+activity)
    return result(True, "opening_entry" if leaving else "returning_home")
