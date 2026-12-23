"""Keep only explicit links. A title or chronological proximity is not a link."""
import hashlib
import json

import canvas_studio
from . import kitchen


def source(ctx, plan, ops, mode, easel):
    if "inspired_by" not in plan and "reinterpret" not in plan:
        return {}
    title = str(plan.get("title","")).strip()
    if not title or mode != "new" or not ops or not easel or not ctx.kitchen_pid:
        raise ValueError("source_needs_titled_new_art")
    if "inspired_by" in plan and "reinterpret" in plan:
        raise ValueError("choose_one_source")
    if "inspired_by" in plan:
        ref = plan["inspired_by"]
        if not isinstance(ref, dict) or not isinstance(ref.get("art"),str):
            raise ValueError("invalid_source_art")
        key = ref["art"]
        version = (ctx.canvas_versions or {}).get(key)
        path = canvas_studio._canvas_path(key, ctx.base_dir)
        if not version or version != ref.get("version") or path.is_symlink() or not path.is_file():
            raise ValueError("unknown_source_version")
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != version:
            raise ValueError("source_version_changed")
        c = json.loads(raw)
        if (c["artwork_id"] != key or str(c.get("title","")).strip()==title
                or not c["strokes"] or not any(any(row) for row in c["pixels"])):
            raise ValueError("needs_other_subject")
        return {"inspired_by":{"art":key,"version":version}}
    token = plan["reinterpret"]
    live = ctx.http_fn("GET","/state",None)
    auth, latest = kitchen.prepare(ctx.base_dir,live,ctx.http_fn)
    if not isinstance(token,str) or auth.get("room_pid")!=ctx.kitchen_pid or live.get("active_room_id")!=ctx.observed_room:
        raise ValueError("source_unavailable")
    card = latest.get("art_studio",{})
    if token and token == card.get("token") and card.get("request_id") and card.get("grid"):
        return {"changed_topic":{"kind":"card","token":token,"subject":title,"request_id":card["request_id"]}}
    if token and token == card.get("token") and card.get("topic","").strip() not in ("",title):
        return {"changed_topic":{"kind":"card","token":token,"subject":title}}
    for idea in latest.get("foyer",{}).get("ideas",[]):
        if idea["token"] == token and idea["subject"] == title:
            return {"changed_topic":{"kind":"letter","token":token,"subject":title}}
    raise ValueError("unknown_topic_source")
