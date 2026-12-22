"""A private, explicit selection. Never substitute a default brush."""
from . import kitchen


def resolve(ctx, plan, mode, easel, ops):
    sample = "sample_id" in plan
    if not sample and "pen" not in plan:
        return ops, None
    if not easel or not ctx.kitchen_pid or (sample and "pen" in plan) or mode in ("pause", "paused"):
        raise ValueError("invalid_drawing_tool")
    live = ctx.http_fn("GET", "/state", None)
    auth, view = kitchen.prepare(ctx.base_dir, live, ctx.http_fn)
    fixtures = view.get("facilities", {})
    if (auth.get("room_pid") != ctx.kitchen_pid or live.get("active_room_id") != ctx.observed_room
            or fixtures.get("rev") != ctx.facility_rev):
        raise ValueError("drawing_tools_changed")
    box = fixtures["atelier"]["penbox"]
    if sample:
        key = plan["sample_id"]
        pair = box["pairs"].get(key) if isinstance(key, str) else None
        if not pair or mode != "new" or not ops:
            raise ValueError("sample_needs_new_art")
        return ops, {"kind": "sample", "id": key, **pair}

    key = plan["pen"]
    pen = box["pens"].get(key) if isinstance(key, str) else None
    if (not pen or pen["stored"] or not pen["seen"] or pen["version"] != plan.get("version")
            or pen["test"].get("version") != pen["version"] or ops):
        raise ValueError("pen_unavailable")
    origin = plan.get("origin")
    if not isinstance(origin, list) or len(origin) != 2 or not all(type(n) is int and n >= 0 for n in origin):
        raise ValueError("missing_pen_origin")
    # Use the tested footprint, including the fitted nib, down to the last cell.
    dots = [dict(op="dot", x=origin[0]+int(k)%16, y=origin[1]+int(k)//16, color=c)
            for k, c in pen["test"]["marks"].items()]
    if not 0 < len(dots) <= 256:
        raise ValueError("empty_footprint")
    return dots, {"kind":"pen", "id":key, "version":pen["version"], "nib":pen["nib"], "origin":origin}
