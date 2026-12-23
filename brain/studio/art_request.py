"""Optional resident-to-player request on an existing, private studio turn."""
import audience_feed
import home_life
import resident_window
from . import kitchen

PROMPT = """
art_request 是你主动向玩家要画室参考图的独立入口，可忽略。只有真想问时才在本轮 JSON 顶层加 art_request={"op":"ask","text":"你明确愿意给玩家看的简短请求，最多60字"}。不得转述私人材料、路径、来信、目标或未公开内容。pending 可 edit 改正文，pending 或 later 可 withdraw 撤回。later 表示玩家稍后处理，declined 已婉拒，removed 已收回，不要催或重复问。provided 只代表参考已送到，仍由你决定是否去画架看、使用或另画。想结束用 close。操作都只针对当前一条，与玩家目标无关。
"""


def social_allowed(base, live):
    return (live.get("autonomy_paused") is False and not (live.get("silent_mode") or {}).get("active")
            and not home_life.private_activity(live) and live.get("active_room_id") != "bathroom"
            and not resident_window.read(base)["closed"])


def prepare(base, live, view, payload):
    if not isinstance(view, dict) or view.get("available") is not True:
        return None
    if (not isinstance(view.get("id"), str) or type(view.get("rev")) not in (int, float)
            or view["rev"] < 0 or view.get("state") not in
            ("empty", "pending", "later", "provided", "withdrawn", "declined", "removed", "closed")):
        return None
    if not social_allowed(base, live):
        return None
    payload["art_request"] = {k: view[k] for k in ("state", "text") if k in view}
    return {"id": view["id"], "rev": view["rev"]}


def finish(http, auth, ticket, choice, record):
    if (not ticket or not isinstance(choice, dict) or not record.get("ok")
            or record.get("degraded") or not record.get("decision_id")):
        return
    op = choice.get("op")
    if op not in ("ask", "edit", "withdraw", "close"):
        return
    order = dict(ticket, op=op)
    if op in ("ask", "edit"):
        text = choice.get("text")
        if not isinstance(text, str) or not text or not text.isprintable() or audience_feed.sanitize_public_text(text, 60) != text:
            return
        order["text"] = text
    kitchen._call(http, auth, "art_request", decision=record["decision_id"], order=order)
