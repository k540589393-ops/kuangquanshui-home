"""Read muika's NAS diaries. Only dates, topic labels and activity choices leave this process."""

from __future__ import annotations

import datetime as dt
import http.client
import json
import plistlib
import re
import subprocess
import urllib.request
from pathlib import Path

PLIST = Path.home() / "Library/LaunchAgents/com.muika.server.plist"
NAS = "http://nas.invalid:8000"
# Labels, not diary text, are shared with the decision model and the room.
TOPICS = {
    "殖民地往事": ("殖民|环世界|袭击|小人|营养属性|冷库", ("easel", "diary")),
    "名字和自我": ("名字|我叫矿泉水|我是谁|叫我矿泉水|称呼", ("diary", "bookshelf")),
    "绘画与配色": ("画画|画笔|画稿|配色|颜色|像素|素描|绘画|画一", ("easel", "bookshelf")),
    "学习和动手做东西": ("学习|编程|代码|建模|家具|搭建|[Rr]ust|练习", ("computer", "bookshelf")),
    "牵挂和等待": (
        "想问|惦记|挂念|想念|回音|等.*回复|没下文|心里挂",
        ("diary", "window", "sunny_cat"),
    ),
    "小动物和鱼缸": ("鱼缸|换水|喂鱼|小猫|橘猫|养鱼", ("sunny_cat", "window")),
    "疲惫和休息": ("困了|睡觉|累了|睡不着|休息|先睡|熬夜", ("bed", "window")),
    "想找点陪伴": ("没人来|安静过头|孤单|寂寞|想说话|一个人待", ("sunny_cat", "window")),
}
ITEMS = {
    "easel": "画画",
    "bookshelf": "翻书",
    "computer": "在电脑桌前整理思路",
    "diary": "翻日记",
    "bed": "休息",
    "window": "看窗外",
    "sunny_cat": "陪小猫",
}
WISH_MAP = {
    "wish_rimworld_painting": ("画殖民地纪念画", "殖民地往事"),
    "wish_learn_pixel_art": ("练习配色和体素建模", "绘画与配色"),
    "wish_name_origin": ("了解自己名字的来历", "名字和自我"),
}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def connect(config):
    # Never send the existing login to a URL supplied by a room layout or an HTTP redirect.
    if config.get("base_url") != NAS or config.get("user_id") != "muika":
        raise ValueError("Unexpected identity or NAS")
    env = plistlib.loads(PLIST.read_bytes())["EnvironmentVariables"]
    client = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())

    def post(route, body, token=None):
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = "Bearer " + token
        req = urllib.request.Request(NAS + route, json.dumps(body).encode(), headers)
        with client.open(req, timeout=6) as response:
            return json.load(response)

    token = post(
        "/auth/login",
        {"email": env.get("MEM0_EMAIL", "admin@local.host"), "password": env["MEM0_PASSWORD"]},
    )["access_token"]

    def request(route, body):
        return post(route, body, token)

    return request


def fetch(config):
    request = connect(config)
    today = dt.date.today()
    days = [(today - dt.timedelta(days=i)).isoformat() for i in range(8)]
    data = request(
        "/search",
        {
            "user_id": "muika",
            "query": "矿泉水的睡前日记、经历、想做的事和愿望",
            "filters": {"kind": "diary", "day": {"in": days}},
            "top_k": 256,
        },
    )
    rows = data if isinstance(data, list) else data["results"]
    if not isinstance(rows, list):
        raise TypeError("Unexpected memory response")
    return summarize(rows, days)


def topics(text):
    return [t for t, (pattern, _) in TOPICS.items() if re.search(pattern, text)]


ALLOWED_MEMORY_KINDS = ("diary", "home_experience", "home_creation")


_MAX_FACTS_PER_BATCH = 128
_MAX_EVENT_IDS_PER_BATCH = 128


def _parse_sanitized_facts(raw_facts) -> tuple[list[dict], int]:
    if isinstance(raw_facts, str):
        try:
            raw_facts = json.loads(raw_facts)
        except ValueError:
            return [], 0
    if not isinstance(raw_facts, list):
        return [], 0
    safe_keys = (
        "event_id",
        "source",
        "decision_id",
        "item",
        "object_id",
        "requested",
        "actual",
        "interaction_mode",
        "contact",
        "outcome",
        "status",
        "effect",
        "interrupt_reason",
        "started",
        "ended",
        "target",
        "landed",
    )
    valid_items = [item for item in raw_facts if isinstance(item, dict)]
    total = len(valid_items)
    out = []
    for item in valid_items[:_MAX_FACTS_PER_BATCH]:
        if (item.get("visibility") in ("private", "local") or item.get("record_eligible") is False
                or item.get("item_type") in ("shower", "toilet")
                or any(item.get(k) for k in ("is_test", "test", "deleted", "retracted", "private_period", "isolated"))):
            continue
        src = str(item.get("source", "")).strip().lower()
        if src in ("test", "isolated_test"):
            continue
        rec = {k: item[k] for k in safe_keys if k in item and item[k] not in (None, "")}
        if rec:
            out.append(rec)
    return out, total


def fetch_scoped(config, kinds=ALLOWED_MEMORY_KINDS):
    """Retrieve allowed memory scopes separately, keeping unretrieved/offline distinct from didn't-happen."""
    today = dt.date.today()
    if not config.get("enabled"):
        return {
            "status": "disabled",
            "unretrieved_means_unknown": True,
            "by_kind": {k: {"status": "disabled", "items": []} for k in kinds},
        }
    try:
        request = connect(config)
    except (
        OSError,
        http.client.HTTPException,
        ValueError,
        LookupError,
        TypeError,
        AttributeError,
        plistlib.InvalidFileException,
    ) as exc:
        return {
            "status": "offline:" + type(exc).__name__,
            "unretrieved_means_unknown": True,
            "by_kind": {k: {"status": "offline:" + type(exc).__name__, "items": []} for k in kinds},
        }
    queries = {
        "diary": "矿泉水的睡前日记、经历、想做的事和愿望",
        "home_experience": "矿泉水在体素小屋里的日常互动、接触与经历结果",
        "home_creation": "矿泉水在小屋里创作、安装、评价或撤销的作品经历",
    }
    by_kind = {}
    for kind in kinds:
        if kind not in ALLOWED_MEMORY_KINDS:
            by_kind[kind] = {"status": "forbidden_kind", "items": []}
            continue
        # Widen only the historical experience scope. Same call count and result cap.
        horizon = 30 if kind == "home_experience" else 8
        days = [(today - dt.timedelta(days=i)).isoformat() for i in range(horizon)]
        try:
            data = request(
                "/search",
                {
                    "user_id": "muika",
                    "query": queries.get(kind, "矿泉水的小屋记忆"),
                    "filters": {"kind": kind, "day": {"in": days}},
                    "top_k": 128,
                },
            )
            rows = data if isinstance(data, list) else data.get("results", [])
            if not isinstance(rows, list):
                raise TypeError("Unexpected memory response")
            items = summarize(rows, days, allowed_kinds=(kind,))
            by_kind[kind] = {
                "status": "retrieved" if items else "empty_not_retrieved",
                "items": items,
            }
        except (
            OSError,
            http.client.HTTPException,
            ValueError,
            LookupError,
            TypeError,
            AttributeError,
            plistlib.InvalidFileException,
        ) as exc:
            by_kind[kind] = {"status": "offline:" + type(exc).__name__, "items": []}
    overall = (
        "online"
        if any(v["status"] == "retrieved" for v in by_kind.values())
        else (
            "offline"
            if all(str(v["status"]).startswith("offline:") for v in by_kind.values())
            else "empty_not_retrieved"
        )
    )
    return {
        "status": overall,
        "unretrieved_means_unknown": True,
        "by_kind": by_kind,
    }


def _parse_event_ids(raw) -> tuple[list[str], int]:
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            return [], 0
    if not isinstance(raw, list):
        return [], 0
    cleaned = [str(x).strip()[:80] for x in raw if str(x).strip()]
    return cleaned[:_MAX_EVENT_IDS_PER_BATCH], len(cleaned)


def summarize(rows, days, allowed_kinds=ALLOWED_MEMORY_KINDS):
    latest = {}
    allowed_set = set(allowed_kinds) & set(ALLOWED_MEMORY_KINDS)
    for r in rows:
        if not isinstance(r, dict) or not isinstance(r.get("metadata"), dict):
            continue
        m = r["metadata"]
        day = m.get("day")
        kind = m.get("kind")
        vis = m.get("visibility")
        if kind == "diary":
            vis_blocked = vis in ("private", "local")
        else:
            vis_blocked = vis == "private"
        if (
            r.get("user_id") != "muika"
            or kind not in allowed_set
            or day not in days
            or r.get("role") != "assistant"
            or not isinstance(r.get("memory"), str)
            or not r["memory"].strip()
            or m.get("source") in ("test", "isolated_test")
            or vis_blocked
            or any(m.get(k) for k in ("test", "is_test", "deleted", "retracted", "private_period", "isolated"))
        ):
            continue
        stamp = (r.get("updated_at") or r.get("created_at") or "", str(r.get("id", "")))
        if kind == "diary":
            key = (day, kind, "")
        else:
            batch_id = str(m.get("home_id") or m.get("creation_id") or r.get("id") or "")
            key = (day, kind, batch_id)
        if key not in latest or stamp > latest[key][0]:
            latest[key] = (stamp, r)
    output = []
    seen_diary = False
    for key in sorted(latest, key=lambda k: (k[0], latest[k][0], k[1]), reverse=True):
        day, kind, _ = key
        r = latest[key][1]
        m = r["metadata"]
        intentions = m.get("intentions") or []
        if isinstance(intentions, str):
            try:
                intentions = json.loads(intentions)
            except ValueError:
                intentions = []
        goals = []
        if kind == "diary" and not seen_diary and isinstance(intentions, list):
            for goal in intentions:
                if isinstance(goal, dict) and goal.get("status") in (
                    "forming",
                    "active",
                    "pursuing",
                ):
                    goals.extend(topics(str(goal.get("description", ""))))
        if kind == "diary":
            seen_diary = True
            output.append({"day": day, "topics": topics(r["memory"]), "goals": sorted(set(goals))})
        else:
            entry = {
                "day": day,
                "kind": kind,
                "topics": topics(r["memory"]),
                "goals": sorted(set(goals)),
            }
            # Preserve verifiable archived facts & IDs ONLY; never fabricate missing fields on legacy 5-field rows!
            facts, facts_total = _parse_sanitized_facts(m.get("facts"))
            if facts:
                entry["facts"] = facts
                if facts_total > len(facts):
                    entry["facts_total"] = facts_total
            eids, eids_total = _parse_event_ids(m.get("event_ids"))
            if eids:
                entry["event_ids"] = eids
                if eids_total > len(eids):
                    entry["event_ids_total"] = eids_total
            for meta_key in ("work_id", "project_id", "home_id", "creation_id", "stage", "source"):
                if m.get(meta_key):
                    entry[meta_key] = str(m.get(meta_key))[:80]
            output.append(entry)
    return output


def candidates(state, memories, recent):
    items = {
        i["id"]: i["type"]
        for i in state["room_layout"]["items"]
        if i.get("type") in ITEMS and not str(i.get("binding", "")).startswith("nas")
    }
    wishes = [w for w in state["wishes"] if w.get("status", "active") == "active"]
    options = {}
    for index, memory in enumerate(memories):
        for topic in dict.fromkeys(memory["goals"] + memory["topics"]):
            for item, typ in items.items():
                matching = []
                for w in wishes:
                    if item not in w.get("target_items", []):
                        continue
                    label, primary = WISH_MAP.get(w["id"], ("房间里的小打算", ""))
                    if topic == primary or topic in topics(str(w.get("title", ""))):
                        matching.append((w["id"], label))
                if not matching and typ not in TOPICS[topic][1]:
                    continue
                for wid, label in matching or [("", "照顾自己的心情")]:
                    goal = topic in memory["goals"]
                    score = (
                        10
                        - index
                        + 4 * bool(wid)
                        + 4 * goal
                        - 5 * (item == state["current_item_id"])
                    )
                    score -= sum(5 - j for j, o in enumerate(recent[:4]) if item == o.get("item"))
                    score -= sum(4 for o in recent[:2] if topic == o.get("topic"))
                    key = (item, topic, wid)
                    if key not in options:
                        options[key] = {
                            "item": item,
                            "activity": ITEMS[typ],
                            "day": memory["day"],
                            "topic": topic,
                            "intention": goal,
                            "wish_id": wid,
                            "aim": label,
                            "score": score,
                        }
    ranked = sorted(options.values(), key=lambda o: -o["score"])
    selected = []
    # Give distinct interests a turn before repeating a theme.
    for unique in (True, False):
        for c in ranked:
            if any(
                x["item"] == c["item"] or (unique and x["topic"] == c["topic"]) for x in selected
            ):
                continue
            selected.append(c)
    return selected


def local_thought(choice):
    if choice["wish_id"] == "wish_rimworld_painting":
        if choice["activity"] == "画画":
            return "还记得那片殖民地。今天给纪念画添几笔吧。"
        return "画之前，想再理一理关于殖民地的回忆。"
    if choice["wish_id"] == "wish_name_origin":
        return "想再翻一翻，找找最早叫我矿泉水的那一页。"
    if choice["wish_id"] == "wish_learn_pixel_art":
        return "今天想试试，哪两种颜色放在一起最舒服。"
    if choice["intention"]:
        return "那件事还没放下。先{}吧。".format(choice["activity"])
    return "想起{}那天的事了，想{}。".format(choice["day"][5:], choice["activity"])


def view_context(state):
    view = state.get("observer_view", {})
    side = view.get("from", "")
    item = state.get("current_item_id", "")
    return {
        "room": "我的体素小屋",
        "near": item if item in ITEMS else "room",
        "viewer_side": side
        if side in ("东", "西", "南", "北", "东北", "东南", "西南", "西北")
        else "",
        "viewer_elevation": max(0, min(90, int(view.get("elevation", 0)))),
        "in_frame": bool(view.get("in_frame", False)),
    }


def model_choice(options, recent, state=None):
    # Fixed vocabulary only. No names, arbitrary wish text, logs, raw diaries, or credentials.
    public = [{k: c[k] for k in ("activity", "topic", "intention", "aim")} for c in options]
    context = {
        "hour": dt.datetime.now().hour,
        "view": view_context(state or {}),
        "choices": public,
        "recent": [o["topic"] for o in recent[:3] if o.get("topic") in TOPICS],
    }
    result = ask_persona(context)
    return validate_choice(result, options)


def ask_persona(context, task="choice"):
    from studio import primary
    node = plistlib.loads(PLIST.read_bytes())["ProgramArguments"][0]
    route = primary.auxiliary_route(Path(__file__).resolve().parents[1] / "data")
    proc = subprocess.run(
        [node, str(Path(__file__).with_name("room_choice.mjs")), task, *route],
        input=json.dumps(context),
        capture_output=True,
        text=True,
        timeout=10,
        check=True,
    )
    return json.loads(proc.stdout)


def validate_choice(result, options):
    i = result["choice"]
    thought = result["thought"]
    if (
        type(i) is not int
        or not 0 <= i < len(options)
        or not isinstance(thought, str)
        or not 2 <= len(thought.strip()) <= 36
        or re.search(r"[\x00-\x1f<>]|https?://", thought)
    ):
        raise ValueError("Bad model response")
    return i, thought.strip()


def plan(state, config, recent, use_model):
    enabled = bool(config.get("enabled"))
    diary_status = "disabled"
    try:
        memories = fetch(config) if enabled else []
        status = "online" if memories else ("empty" if enabled else "disabled")
        diary_status = "retrieved" if memories else ("empty_not_retrieved" if enabled else "disabled")
    except (
        OSError,
        http.client.HTTPException,
        ValueError,
        LookupError,
        TypeError,
        AttributeError,
        plistlib.InvalidFileException,
    ) as exc:
        status = "unavailable:" + type(exc).__name__
        diary_status = "offline:" + type(exc).__name__
        memories = []

    if not enabled:
        scoped_memories = {
            "status": "disabled",
            "unretrieved_means_unknown": True,
            "by_kind": {k: {"status": "disabled", "items": []} for k in ALLOWED_MEMORY_KINDS},
        }
    elif status.startswith("unavailable:"):
        scoped_memories = {
            "status": "offline:" + status.split(":", 1)[1],
            "unretrieved_means_unknown": True,
            "by_kind": {k: {"status": diary_status, "items": []} for k in ALLOWED_MEMORY_KINDS},
        }
    else:
        extra = fetch_scoped(config, kinds=("home_experience", "home_creation"))
        by_kind = {
            "diary": {"status": diary_status, "items": memories},
            "home_experience": extra["by_kind"].get("home_experience", {"status": "empty_not_retrieved", "items": []}),
            "home_creation": extra["by_kind"].get("home_creation", {"status": "empty_not_retrieved", "items": []}),
        }
        scoped_overall = (
            "online"
            if any(v["status"] == "retrieved" for v in by_kind.values())
            else (
                "offline"
                if all(str(v["status"]).startswith("offline:") for v in by_kind.values())
                else "empty_not_retrieved"
            )
        )
        scoped_memories = {
            "status": scoped_overall,
            "unretrieved_means_unknown": True,
            "by_kind": by_kind,
        }

    options = candidates(state, memories, recent)
    mode = "local_memory" if options else "local_wishes"
    model = "idle"
    if options and use_model:
        try:
            i, thought = model_choice(options, recent, state)
            chosen = options.pop(i)
            chosen["thought"] = thought
            options.insert(0, chosen)
            mode, model = "persona", "ok"
        except (
            OSError,
            subprocess.SubprocessError,
            ValueError,
            LookupError,
            TypeError,
            plistlib.InvalidFileException,
        ) as exc:
            model = "fallback:" + type(exc).__name__
    for c in options:
        c.setdefault("thought", local_thought(c))
    return {
        "status": status,
        "memories": memories,
        "scoped_memories": scoped_memories,
        "choices": options,
        "mode": mode,
        "model": model,
    }
