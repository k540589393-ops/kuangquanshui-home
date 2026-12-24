"""Passive measurements for the three physical needs. Never makes a room request."""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
from collections import deque

from . import need_details as detail

RATES = {"satiety": 8, "energy": 5, "cleanliness": 2}
# Hand washing deliberately leaves the whole-body meter alone.
FIXTURES = {"dining_table": ("eat", "satiety", 40),
            "washbasin": ("wash_hands", "cleanliness", 0),
            "shower": ("shower", "cleanliness", 45)}


def instant(text):
    if not isinstance(text, str):
        raise ValueError("invalid_time")
    return dt.datetime.fromisoformat(text.removesuffix("Z") + ("+00:00" if text.endswith("Z") else "")).timestamp()


def bounded(value):
    return min(100, max(0, value))


def number(value):
    return type(value) in (int, float) and math.isfinite(value)


def band(value):
    value = round(value, 8)  # Equal durations split across ticks must have the same band.
    return "comfortable" if value >= 60 else "noticeable" if value >= 30 else "strong"


def available(overview):
    # Rest in place also works in a room without a bed.
    usable = {"energy"}
    if not overview.get("navigation_error"):
        for room in overview.get("rooms", []):
            if room.get("reachable") is False:
                continue
            for item in room.get("items", []):
                if item.get("reachable") is True:
                    if item.get("type") == "dining_table":
                        usable.add("satiety")
                    if item.get("type") == "lounge_sofa":
                        usable.add("water")
                    if item.get("type") == "shower":
                        usable.add("cleanliness")
    return sorted(usable)


def clock(live):
    raw = live.get("need_clock")
    if not isinstance(raw, dict) or not isinstance(raw.get("session"), str) or not raw["session"]:
        return None
    if not all(number(raw.get(k)) and raw[k] >= 0 for k in ("online_s", "rest_s", "room_visit")):
        return None
    if raw["rest_s"] > raw["online_s"]:
        return None
    out = {k: raw[k] for k in ("session", "online_s", "rest_s", "room_visit")}
    out.update({k:raw[k] for k in detail.COUNTERS if number(raw.get(k)) and raw[k] >= 0})
    return out


def advance(state, live, when, usable, mode):
    """Accumulate deltas from one observed Godot session; never infer sleep from an appointment."""
    prev = state.get("clock")
    now = clock(live)
    state["clock"] = None
    if not now or mode == "freeze" or not live.get("home_live") or live.get("autonomy_paused") is not False:
        return
    now.update(at=when.timestamp(), usable=usable, mode=mode)
    state["clock"] = now
    if not prev or prev["session"] != now["session"]:
        return
    wall = now["at"] - prev["at"]
    total = now["online_s"] - prev["online_s"]
    rest = now["rest_s"] - prev["rest_s"]
    # Corrections to the wall clock, long gaps and backwards counters never incur debt.
    if (wall < 0 or wall > 660 or not 0 <= rest <= total + 1e-5 or total < 0
            or total > wall + 2 or now["room_visit"] < prev["room_visit"]):
        return
    awake = max(0, total - rest) if mode == prev["mode"] == "active" else 0
    state["active_s"] += awake
    bed, moving, focus = detail.elapsed(state, prev, now, awake, min(rest, total))
    for key in state["enabled"]:
        if key not in RATES:
            continue
        value = state["values"][key]
        if key in usable and key in prev["usable"]:
            extra = {"satiety": moving*.4, "energy": moving + focus*.5, "cleanliness": moving*2}
            value -= state["rates"][key] * (awake + extra[key]) / 3600
        if key == "energy":
            value += (12 * min(rest, total) + 2 * bed) / 3600
        state["values"][key] = bounded(value)


def _cell(x):
    return (isinstance(x, list) and len(x) == 2
            and all(number(v) and v >= 0 and v == int(v) for v in x))


def remember_use(state, record):
    """Arm only after an accepted, correlated studio request. No effect until the terminal fact."""
    if (record.get("action") != "daily_activity" or record.get("ok") is not True
            or record.get("decided_by") != "kuangquanshui_llm"
            or record.get("trigger_source") not in ("scheduled_heartbeat", "focus_continuation")
            or record.get("execution_status") != "accepted" or record.get("degraded") is not False
            or record.get("isolated") is not state["isolated"]):
        return
    outcome = record["outcome"]
    kind = outcome.get("item_type")
    op = outcome.get("facility_op")
    mode = outcome.get("interaction_mode")
    if detail.enabled(state) and kind == "lounge_sofa" and mode in ("water_sip","tea_sip"):
        action, key = mode, "satiety"
    elif detail.enabled(state) and mode == "inspect_low" and op in ("wear_look","bath_soak","tidy_keepsake","use_keepsake"):
        action, key = mode, "satiety" if op == "use_keepsake" else "cleanliness"
    elif kind in FIXTURES and not op:
        action, key, _ = FIXTURES[kind]
    else:
        return
    receipt = outcome.get("room_receipt") or {}
    did, obj, rid = record["decision_id"], record["target_item"], outcome.get("room_id")
    target = receipt.get("target_interact_cell")
    if (not did or not rid or not obj or key not in state["enabled"] or not _cell(target)
            or outcome.get("interaction_mode") != action or outcome.get("item_id") != obj
            or receipt.get("ok") is not True or receipt.get("execution_status") != "in_transit"
            or receipt.get("decision_id") != did
            or receipt.get("item_id") != obj or receipt.get("active_room_id") != rid):
        return
    if (kind=="dining_table" and not op and state.get("policy",{}).get("mode")=="living"
            and receipt.get("meal_managed") is not True):
        return
    state["pending"][did] = dict(room_id=rid, object_id=obj, item=kind, target=target,
                                requested=action, actual=action, since=record["timestamp"])
    state["pending"][did].update(channel=key, operation=op)
    if kind == "dining_table" and not op and receipt.get("meal_managed") is True:
        state["pending"][did]["meal_managed"] = True


def _kitchen_receipts(base, key, isolated):
    """Only accept receipts committed in the same ledger write as consumption."""
    path = base / ".kitchen" / "state.json"
    if base.is_symlink() or path.parent.is_symlink() or path.is_symlink() or not path.is_file():
        return
    try:
        with path.open("rb") as stream:
            raw = stream.read(8 * 1024 * 1024 + 1)
        if len(raw) > 8 * 1024 * 1024:
            return
        # Godot's compact JSON orders "_checksum" first. Verify the original
        # bytes to preserve Godot's escaping and numeric format.
        prefix, comma, body = raw.partition(b",")
        expected = hashlib.sha256(b"{" + body).hexdigest().encode("ascii")
        if not comma or prefix != b'{"_checksum":"' + expected + b'"':
            return
        ledger = json.loads(raw)
    except (OSError, ValueError, RecursionError):
        return
    if not isinstance(ledger, dict) or not number(ledger.get("version")) or ledger["version"] != 1:
        return
    rows, used = ledger.get(key), ledger.get("used")
    if not isinstance(rows, list) or not isinstance(used, dict):
        return
    for item in rows[-64:]:
        row = item.get("row") if isinstance(item, dict) else None
        if not isinstance(row, str) or len(row) > 8192:
            continue
        try:
            if item.get("sha256") != hashlib.sha256(row.encode("utf-8")).hexdigest():
                continue
            event = json.loads(row)
            if not isinstance(event, dict) or event.get("isolated") is not isolated:
                continue
            did = event.get("decision_id")
            if (isinstance(did, str) and used.get(hashlib.sha256(did.encode()).hexdigest()) is True
                    and event.get("status") == "completed"):
                yield event
        except (ValueError, RecursionError):
            continue


def _meal_outbox(base, pending, isolated):
    """Read only the bounded recovery receipts committed with plate consumption."""
    if not any(m.get("meal_managed") is True for m in pending.values()):
        return
    for event in _kitchen_receipts(base, "meal_outbox", isolated):
        arm = pending.get(event["decision_id"])
        if (arm and arm.get("meal_managed") is True and arm["item"] == "dining_table"
                and arm["room_id"] == event.get("room_id") and arm["since"] == event.get("pending_since")):
            yield event


def credit(state, key, amount, kind, ended):
    before = state["values"][key]
    state["values"][key] = bounded(before + amount)
    if state.get("policy", {}).get("mode") == "living":
        state.setdefault("recent", {})[kind] = dict(
            at=ended, channel=key, gain=round(state["values"][key] - before, 1), portion=amount)


def settle_taps(state, base, now):
    """Keep local meals separate from autonomous events and their armed decisions."""
    if "satiety" not in state.get("enabled", ()) or not state.get("since", {}).get("satiety"):
        return False
    changed = False
    for ev in _kitchen_receipts(base, "tap_meals", state["isolated"]):
        key = ev["decision_id"]
        amount = ev.get("meal_satiety")
        if (not key.startswith("tap-") or key != ev.get("event_id") or key in state.get("tap_settled", ())
                or ev.get("mode") != state.get("policy", {}).get("mode", "optional")
                or ev.get("source") != "player_click" or ev.get("pending_since") != state["since"]["satiety"]
                or ev.get("item") != "dining_table" or ev.get("actual") != "eat" or ev.get("requested") != "eat"
                or ev.get("contact") is not True or ev.get("reached_target") is not True
                or not _cell(ev.get("target")) or ev["target"] != ev.get("landed")
                or not number(amount) or amount not in (10, 20, 40)):
            continue
        try:
            if not (instant(ev["pending_since"]) <= instant(ev["started"])
                    <= instant(ev["ended"]) <= now.timestamp()):
                continue
        except (TypeError, ValueError, KeyError):
            continue
        credit(state, "satiety", amount, "eat", ev["ended"])
        detail.record(state, "satiety", "eat", ev)
        state["tap_settled"] = (state.get("tap_settled", []) + [key])[-128:]
        changed = True
    return changed


def _terminal_events(base, pending, isolated):
    # A terminal journal entry (including interruption) takes precedence.
    days = set()
    for match in pending.values():
        day = dt.date.fromisoformat(match["since"][:10])
        days.update((day, day + dt.timedelta(days=1)))
    for day in sorted(days):
        # Decode one line at a time. A torn write must not hide an earlier
        # terminal entry (especially an interruption) from this same day.
        path = base / ".home_life" / f"{day}.jsonl"
        try:
            with path.open("rb") as stream:
                lines = deque((line for line in stream if line.strip()), maxlen=2048)
        except FileNotFoundError:
            continue
        for line in lines:
            try:
                yield json.loads(line.decode("utf-8"))
            except (ValueError, RecursionError):
                continue
    yield from _meal_outbox(base, pending, isolated)


def settle(state, base, now):
    settle_taps(state, base, now)
    pending = state["pending"]
    if not pending:
        return
    for ev in _terminal_events(base, pending, state["isolated"]):
        if not isinstance(ev, dict) or ev.get("test") or ev.get("is_test"):
            continue
        did, eid = ev.get("decision_id"), ev.get("event_id")
        if not isinstance(did, str) or did not in pending or not isinstance(eid, str) or not eid:
            continue
        match = pending[did]
        if (ev.get("source") != "autonomous_studio" or ev.get("isolated", state["isolated"]) is not state["isolated"]
                or not all(ev.get(k) == match[k] for k in ("room_id", "object_id", "item", "requested"))):
            continue
        try:
            start = instant(ev["started"])
            end = instant(ev["ended"])
            if not instant(match["since"]) <= start <= end <= now.timestamp():
                continue
        except (KeyError, TypeError, ValueError):
            continue
        # An incomplete success can be repaired by a committed consumption
        # receipt. A real interruption still terminates the attempt immediately.
        if (match.get("meal_managed") and ev.get("status") == "completed"
                and ev.get("outcome") == "reached" and ev.get("actual") == "eat"
                and (not number(ev.get("meal_satiety")) or ev["meal_satiety"] not in (10,20,40))):
            continue
        # Exactly one terminal attempt per decision, including interrupted attempts.
        del pending[did]
        if (eid in state["settled"] or ev.get("status") != "completed" or ev.get("outcome") != "reached"
                or ev.get("actual") != match["actual"] or ev.get("contact") is not True
                or ev.get("reached_target") is not True or not _cell(ev.get("target"))
                or not _cell(ev.get("landed")) or ev["landed"] != match["target"]
                or ev["target"] != match["target"]):
            continue
        kind = match["actual"]
        if match.get("operation"):
            if ev.get("facility_op") != match["operation"]:
                continue
            kind = match["operation"]
            if kind == "use_keepsake":
                if ev.get("consumed") not in ("cup_sip", "cookie"):
                    continue
                kind = ev["consumed"]
            key = match["channel"]
            amount = {"bath_soak": 35, "cookie": 5}.get(kind, 0)
        elif kind in ("tea_sip", "water_sip"):
            key, amount = "satiety", 0
        else:
            _, key, amount = FIXTURES[match["item"]]
        if key == "satiety" and match.get("meal_managed"):
            amount = ev.get("meal_satiety")
            if not number(amount) or amount not in (10, 20, 40):
                continue
        if key in state["enabled"]:
            credit(state, key, amount, kind, ev["ended"])
            detail.record(state, key, kind, ev)
            if kind in ("wash_hands", "shower", "bath_soak"):
                state["last_hand_wash"] = ev["ended"]
            state["settled"] = (state["settled"] + [eid])[-256:]
    # Keep the bounded set of armed meals available during an interrupted save.
    # Pausing or revoking satiety still clears these immediately in _select.
    retained = {k for k, v in list(pending.items())[-64:] if v.get("meal_managed")}
    state["pending"] = {k: v for k, v in pending.items()
                        if k in retained or now.timestamp() - instant(v["since"]) < 3600}
