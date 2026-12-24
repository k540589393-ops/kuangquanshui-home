"""Offer recent local experiences for optional feedback, without exporting their contents."""
from __future__ import annotations

from datetime import datetime, timedelta
import hashlib
from pathlib import Path
import re

import canvas_studio
from .state import read_jsonl

_FEEDBACK = {"fun": "enjoyed", "company": "felt_connected"}
_EFFECTS = {
    "painting": {"fun": 18},
    "reading": {"fun": 8},
    "cat_watch": {"fun": 8},
    "cat_response": {"fun": 8, "company": 12},
    "dialogue": {"company": 16},
    "together": {"company": 12},
    "play": {"fun": 12, "company": 8},
    "making": {"fun": 12},
    "meeting": {"company": 8},
    "bird": {"fun": 8},
    "scenery": {"fun": 4},
    "gardening": {"fun": 6},
    "coding": {"fun": 10},
    "woodwork": {"fun": 12},
}


def effects(kind: str, feedback: dict) -> dict:
    """Only explicit, independent evaluations produce increments on a verified token."""
    if not isinstance(feedback, dict) or not isinstance(kind, str):
        return {}
    return {key: amount for key, amount in _EFFECTS.get(kind, {}).items()
            if feedback.get(_FEEDBACK[key]) is True}


def _stamp(value):
    # Godot records local dates. Normalise explicit offsets before testing the hour window.
    if isinstance(value, str) and len(value) >= 19:
        try:
            instant = datetime.fromisoformat(value.replace("Z", "+00:00"))
            return instant.astimezone().replace(tzinfo=None) if instant.tzinfo else instant
        except (OSError, ValueError, OverflowError):
            pass
    return datetime.min


def _text(value):
    return value if isinstance(value, str) and value.strip() else ""


def _rows(path):
    try:
        if path.is_symlink() or path.parent.is_symlink():
            return []
        rows = read_jsonl(path, limit=256)
    except (OSError, ValueError, RecursionError):
        return []
    return [r for r in rows if isinstance(r, dict) and not any(r.get(k) for k in ("test","is_test","demo","synthetic","replay","degraded"))]


def _unique(rows, field):
    """Ambiguous identifiers cannot establish identity. Replayed identical rows count once."""
    index = {}
    for row in rows:
        key = _text(row.get(field))
        if key and index.setdefault(key, row) != row:
            index[key] = None
    return {k: r for k, r in index.items() if r}


def _decisions(base, start, end, isolated):
    eligible = {}
    rows = _unique(_rows(base / "studio_history.jsonl"), "decision_id")
    for did, row in rows.items():
        if not (row.get("isolated") is isolated and row.get("decided_by") == "kuangquanshui_llm"
                and row.get("ok") is True and row.get("degraded") is False
                and start <= _stamp(row.get("timestamp")) <= end):
            continue
        out = row.get("outcome")
        if not isinstance(out, dict) or any(
            isinstance(proof, dict) and (proof.get("isolated", isolated) is not isolated
                                         or any(proof.get(k) for k in ("test","is_test","demo","synthetic","replay","degraded")))
            for proof in (out, out.get("room_receipt"), out.get("canvas_receipt"))
        ):
            continue
        trigger = row.get("trigger_source")
        if trigger == "focus_continuation":
            root = eligible.get(_text(row.get("focus_root_decision_id")), {})
            if (root.get("trigger_source") != "scheduled_heartbeat"
                    or _stamp(root["timestamp"]) > _stamp(row["timestamp"])):
                continue
        elif trigger != "scheduled_heartbeat":
            continue
        eligible[did] = row
    return eligible


def _painting(row):
    out = row["outcome"]
    receipt = out.get("canvas_receipt")
    if not isinstance(receipt, dict):
        return False
    count, executed = receipt.get("stroke_count"), receipt.get("executed_strokes")
    # The canvas writer returns executed_strokes only after BOTH copies were saved.
    # One decision can represent many strokes, not one experience per pixel.
    return (row.get("action") == out.get("action") == "paint_canvas"
            and row.get("execution_status") in ("canvas_saved", "accepted")
            and row["execution_status"] == out.get("execution_status")
            and out.get("ok") is True and receipt.get("ok") is True
            and out.get("mode") in ("new", "resume", "reopen", "complete", "completed")
            and _text(row.get("work_id")) and row["work_id"] == out.get("artwork_id")
            and receipt.get("artwork_id") == canvas_studio._canvas_path(row["work_id"]).stem
            and type(count) is int and type(executed) is int and 0 < executed <= count
            and receipt.get("next_stroke_index") == count + 1
            and bool(re.fullmatch(r"[a-f0-9]{16}", _text(receipt.get("pixel_version")))))


def _activity(row, event, end, living=False):
    out = row["outcome"]
    receipt = out.get("room_receipt")
    if not isinstance(receipt, dict):
        return None
    target, landed, expected = event.get("target"), event.get("landed"), receipt.get("target_interact_cell")
    if not (row.get("action") == out.get("action") == "daily_activity"
            and row.get("execution_status") == out.get("execution_status") == "accepted"
            and out.get("ok") is True and receipt.get("ok") is True
            and receipt.get("execution_status") == "in_transit"
            and row["decision_id"] == receipt.get("decision_id") == event.get("decision_id")
            and _text(row.get("target_item")) and _text(out.get("room_id"))
            and row["target_item"] == out.get("item_id") == receipt.get("item_id") == event.get("object_id")
            and out.get("item_type") == event.get("item")
            and out["room_id"] == receipt.get("active_room_id") == event.get("room_id")
            and event.get("source") == "autonomous_studio" and event.get("status") == "completed"
            and event.get("outcome") == "reached" and event.get("reached_target") is True
            and all(isinstance(c, list) and len(c) == 2 and all(type(x) is int and x >= 0 for x in c)
                    for c in (target, landed, expected))
            and target == landed == expected
            and out.get("interaction_mode") == event.get("requested") == event.get("actual")
            and _stamp(row["timestamp"]) <= _stamp(event.get("started")) <= _stamp(event.get("ended")) <= end):
        return None
    pair = event.get("item"), event.get("actual")
    if living and pair in (("window","window_gaze"), ("giant_fish_tank","window_gaze")):
        return "scenery"
    if living and event.get("contact") is True:
        if pair == ("sunny_cat","cat_play"):
            return "play"
        op = event.get("facility_op")
        if op and op == out.get("facility_op"):
            if op in ("gift_craft", "make_friend", "install_drip"):
                return "making"
            if op in ("greet_guest", "offer_water", "gift_accept"):
                return "meeting"
            if op in ("plant_seed","water_plant","plant_photo"):
                return "gardening"
            if op == "watch_bird":
                return "bird"
    if pair in (("bookshelf", "read"), ("diary", "diary_read")):
        return "reading"
    if pair == ("sunny_cat", "watch_cat"):
        return "cat_watch"
    if (pair == ("sunny_cat", "pet_cat") and event.get("contact") is True
            and event.get("effect") == "cat_purred_and_nuzzled"):
        return "cat_response"
    return None


def _conversations(base, start, end, isolated):
    messages = _unique(_rows(base / "dialogue_inbox.jsonl"), "message_id")
    owners = {}
    for msg in messages.values():
        sent = _stamp(msg.get("timestamp"))
        if (not start <= sent <= end or not _text(msg.get("text"))
                or msg.get("isolated", isolated) is not isolated):
            continue
        if msg.get("sender") == "owner" and msg.get("kind") == "chat":
            owners[msg["message_id"]] = sent
        elif (msg.get("sender") == "kuangquanshui" and msg.get("kind") in ("question", "reply")
              and msg.get("isolated") is isolated):
            parent = _text(msg.get("reply_to_message_id"))
            if parent in owners and owners[parent] <= sent:
                yield parent, sent
                del owners[parent]


def recent(base: Path, since_iso: str | dict, now_iso: str, *, isolated: bool = False,
           enabled=None, excluded=(), living=False) -> list[dict]:
    """At most five anonymous candidates since opt-in. No prompt, point or log write here."""
    end = _stamp(now_iso)
    if end < datetime.min + timedelta(hours=1) or type(isolated) is not bool:
        return []
    starts = {}
    for key in _FEEDBACK:
        if enabled is not None and (not isinstance(enabled, (list, tuple, set, frozenset)) or key not in enabled):
            continue
        since = _stamp(since_iso.get(key) if isinstance(since_iso, dict) else since_iso)
        if datetime.min < since <= end:
            starts[key] = max(since, end - timedelta(hours=1))
    if not starts:
        return []
    start = min(starts.values())
    base = Path(base)
    decisions = _decisions(base, start, end, isolated)
    candidates = []

    def offer(kind, ident, when):
        token = hashlib.sha256(f"{kind}:{ident}".encode()).hexdigest()
        if token not in excluded:
            candidates.append({"kind": kind, "token": token, "timestamp": when.isoformat(timespec="seconds")})

    if "fun" in starts:
        for did, row in decisions.items():
            when = _stamp(row["timestamp"])
            if when >= starts["fun"] and _painting(row):
                offer("painting", did, when)
            elif living and when >= starts["fun"] and row.get("action") in ("code_workspace","workshop"):
                from . import preferences
                domain = preferences._proof(row, isolated)
                if domain in ("coding", "woodwork"):
                    offer(domain, did, when)

    events = []
    for day in {start.date(), end.date()}:
        events.extend(_rows(base / ".home_life" / f"{day}.jsonl"))
    unique_events = _unique(events, "event_id")
    for did, event in _unique(unique_events.values(), "decision_id").items():
        if did not in decisions or event.get("isolated", isolated) is not isolated:
            continue
        kind = _activity(decisions[did], event, end, living)
        if kind and any(k in starts and _stamp(decisions[did]["timestamp"]) >= starts[k]
                        for k in _EFFECTS[kind]):
            offer(kind, did, _stamp(event["ended"]))
    if "company" in starts:
        for parent, sent in _conversations(base, starts["company"], end, isolated):
            offer("dialogue", parent, sent)
    return sorted(candidates, key=lambda x: (x["timestamp"], x["token"]), reverse=True)[:32 if living else 5]
