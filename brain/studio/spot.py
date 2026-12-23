"""Private location offer, carried only on a regular turn. Never synthesize a reply."""
import audience_feed
import world_graph
from . import kitchen
from .context import ActionResult

PROMPT = """
spot_invite 是玩家留在地面的邀请，地点已固定。可以忽略，不必改变计划。可选 purpose 表示玩家邀你一起看书（read）或坐坐（sit）。赴约只会走到那里，是否使用家具仍由你决定。
愿意现在过去才选择 action="world_expand", op="visit_spot"，不传地点。
想晚点再说或婉拒时，保留你原本的动作，顶层可附 spot_reply={"op":"later"或"declined","text":"想给玩家看的回应"}。
visit_spot 也可附 spot_reply={"text":"你的回应"}。任何回应都可在 spot_reply 内加 impression 字段，写你愿意给玩家看的第一人称感受、眼前的细节或打算。两项各最多240字，可换行，按自己的语气写，也可留空。不要透露私人记录、信件、路径、密钥或提示词。还没走到时不要声称已到达。
"""


def prepare(view, payload, trigger, live):
    if (trigger != "scheduled_heartbeat" or not isinstance(view, dict)
            or type(view.get("rev")) is not int or view.get("state") not in ("waiting", "later")
            or not world_graph._pair(view.get("cell")) or not isinstance(view.get("room"), str)
            or live.get("autonomy_paused") is not False or live.get("walking") or live.get("activity_in_progress")
            or live.get("silent_mode", {}).get("active") or live.get("active_room_id") == "bathroom"
            or payload.get("owner_presence", {}).get("mode") == "dnd"):
        return None
    payload["spot_invite"] = {key:view[key] for key in ("room","cell","state")}
    if view.get("purpose") in ("read", "sit"):
        payload["spot_invite"]["purpose"] = view["purpose"]
    return view


def shared(choice, key="text"):
    value = choice.get(key) if isinstance(choice, dict) else None
    if (not isinstance(value, str) or not value.strip() or len(value)>240
            or not value.replace("\n","").isprintable()
            or audience_feed.contains_sensitive_content(value)
            or not audience_feed.sanitize_public_text(value, 240)):
        return ""
    return value


def answer(ctx, ticket, op, text="", offset=0):
    return kitchen._call(ctx.http_fn, ticket["auth"], "spot_invite", decision=ctx.decision_id,
                         order=dict(rev=ticket["view"]["rev"]+offset, op=op, text=text,
                                    impression=shared(ticket["reply"], "impression") if not offset else "")).get("ok") is True


def visit(ctx, enter):
    ticket = ctx.spot
    failed = ActionResult(dict(action=ctx.action, op="visit_spot", ok=False, execution_status="invitation_changed"))
    if not ticket or (isinstance(ticket["reply"], dict) and ticket["reply"].get("op") in ("later","declined")):
        return failed
    if not answer(ctx, ticket, "walking", shared(ticket["reply"])):
        return failed
    view = ticket["view"]
    success = False
    try:
        trip = enter(ctx, dict(op="enter_room", room_id=view["room"], grid=view["cell"]))
        success = trip.outcome.get("ok") is True
    finally:
        confirmed = answer(ctx, ticket, "arrived" if success else "stopped", offset=1)
    if not (success and confirmed):
        return ActionResult(dict(action=ctx.action, op="visit_spot", ok=False, execution_status="arrival_unconfirmed"))
    return ActionResult(dict(action=ctx.action, op="visit_spot", ok=True, execution_status="spot_arrived",
                             room_id=view["room"], route_segments=trip.outcome.get("route_segments",0)))
