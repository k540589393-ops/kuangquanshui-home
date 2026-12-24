"""Optional five-need journal. No scheduler, action dispatch, network or wish creation."""
from __future__ import annotations

import datetime as dt
import fcntl
import json
import logging
from contextlib import contextmanager

from home_storage import atomic_write_json
from . import need_body as body
from . import living_needs as living
from . import need_details, need_interests
from .state import read_jsonl

KEYS = ("satiety", "energy", "cleanliness", "fun", "company")
SUBJECTIVE = ("fun", "company")
# Static command reference only. A dormant resident gets no question, reminders,
# active need values, or repeated list of choices.
SETTINGS = """
本人设置入口（可选字段）needs.open_settings=true 可在下次自然思考时查看一次生活设置。未使用时保持原状。
"""
PROMPT = """
life_needs 仅供自己感受，和行动没有绑定。可忽略、拒绝、保持现状，不必回复。无论数值如何，如何生活由你决定。
可以在原有决定旁附上可选字段 needs。participate 是自己愿意保留的完整项目列表，[] 表示全部停用；项目名限 available。
satiety 饱腹、energy 精力、cleanliness 清洁初始为 85/100，清醒时每有效小时默认减少 8、5、2，实际休息时只恢复精力。
身体变化只在跨档时出现，comfortable 舒适，noticeable 可察觉，strong 明显。
若本来就想休息，rest 可附 in_place:true 选择留在原地。仅安排免打扰不算休息。
fun 乐趣、company 陪伴只按你的自评变化。可用 needs.ratings 给这两项分别填 0 到 100；也可选一条 experiences，
用 needs.feedback 的 token 和 enjoyed、felt_connected 布尔值表达实际感受，没评价就留空。首次明确肯定而尚未自评时从 50 起算。
needs.rates 可分别调整前三项每清醒小时消耗（0 到 20）。needs.notes 可写或用空字符串删除 place（此处感受）、
afterglow（短暂余韵）、preference（长期偏好）。只写适合记下的简短感受，勿含私人细节。不要把需求或自评复制到公开内容。
"""


LIVING_PROMPT = living.GUIDE + need_interests.GUIDE + """
饱腹、精力、清洁按实际清醒时间消耗，休息时恢复精力。changes 仅记录跨档，levels 是持续状态。0 不限制行动。
details 是可忽略的模拟细节。water 是水分，strain 和 sleepiness 越高越累。rest_minutes 和 bed_minutes 分别记录最近一段休息及其中的床上接触。food_groups 仅反映近期食物类别，口味用自己的评价。hands 和 clothes 分开。environment 是所处房间上次采样的模拟体感，受时段、灯具、天气、桌面空位、薄毯等影响，不代表个人感受。delta 为本轮净变化，recent 为已确认动作。
可在原有决定旁附 needs。participate 为希望保留的完整列表，限 available。rates 可以按身体项目调节每清醒小时消耗（0 到 20）。
fun 乐趣和 company 陪伴可分别自评 0 到 100。也可用 needs.feedback 给本轮某个 token 带 enjoyed、felt_connected 布尔值。
false 只撤销对应的估计增量，true 用明确反馈代替估计。你可以不回应。不要在公开内容引用数值、私密反馈或记录。
"""


# The proposal's 44/58/68/43/54 are fictional. A new subjective value stays unknown.
def _blank(isolated):
    return dict(version=1, isolated=isolated, enabled=[], values={}, rates=dict(body.RATES),
                since={}, notes={}, pending={}, settled=[], rated={}, seen={}, active_s=0.0,
                clock=None, offered=False, generation=0)


def _policy(base):
    path = base / "needs_policy.json"
    if not path.is_file() or path.is_symlink():
        return None
    policy = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(policy, dict) or policy.get("enabled") is not True:
        return None
    allowed = policy.get("allowed", list(KEYS))
    revision = policy.get("revision", 1)
    if not _selection(allowed, KEYS) or not allowed or type(revision) is not int or revision < 1:
        return None
    if policy.get("mode","optional") not in ("optional","living"):
        return None
    return {"allowed": [k for k in KEYS if k in allowed], "revision": revision,
            "mode":policy.get("mode","optional"),
            "mtime": path.stat().st_mtime_ns}


def _selection(items, allowed):
    return isinstance(items, list) and all(isinstance(k, str) and k in allowed for k in items)


@contextmanager
def _journal(base, isolated):
    # Owner opt-out is also a zero-write path. Malformed state must never be replaced by defaults.
    policy = _policy(base)
    if not policy:
        yield None
        return
    root = base / ".needs"
    if root.is_symlink():
        raise ValueError("unsafe needs directory")
    root.mkdir(mode=0o700, exist_ok=True)
    simulated = policy["mode"] == "living"
    path = root / ("living.json" if simulated else "state.json")
    if path.is_symlink() or (root / ".lock").is_symlink():
        raise ValueError("unsafe needs file")
    with (root / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        st = _blank(isolated)
        if path.exists():
            saved = json.loads(path.read_text(encoding="utf-8"))
            if (not isinstance(saved, dict) or saved.get("version") != 1
                    or saved.get("isolated") is not isolated or not set(st) <= set(saved)
                    or not _selection(saved["enabled"], KEYS)
                    or not all(k in KEYS and body.number(v) and 0 <= v <= 100
                               for k, v in saved["values"].items())):
                raise ValueError("invalid needs state")
            st = saved
        elif simulated:
            old_path = root / "state.json"
            if old_path.is_symlink():
                raise ValueError("unsafe legacy needs")
            old = json.loads(old_path.read_text(encoding="utf-8")) if old_path.exists() else {}
            if old and (old.get("version") != 1 or old.get("isolated") is not isolated):
                raise ValueError("invalid legacy needs")
            living.initial(st, policy, old)
        if simulated and any(k not in st["values"] for k in st["enabled"]):
            raise ValueError("missing simulation values")
        if st.get("policy") and "mode" not in st["policy"] and not simulated:
            st["policy"]["mode"] = "optional"
        changed = st.get("policy") != policy
        if changed:
            previous = st.get("policy", {})
            if any(previous.get(k) != policy[k] for k in ("allowed", "revision")):
                st.update(offered=False, seen={})
            st.update(policy=policy, clock=None, pending={}, reset_window=True)
            _select(st, [k for k in st["enabled"] if k in policy["allowed"]], None)
            if simulated and not st["enabled"]:
                st["offered"] = True
        generation = st["generation"]
        yield st
        if (changed or generation != st["generation"]) and policy == _policy(base):
            atomic_write_json(path, st)


def _select(st, selection, when):
    enabled = [k for k in KEYS if k in selection]
    for k in set(enabled) - set(st["enabled"]):
        st["since"][k] = when
        if k in body.RATES:
            st["values"].setdefault(k, 85)
        elif st["policy"].get("mode") == "living":
            st["values"].setdefault(k, 50)
    for k in set(st["enabled"]) - set(enabled):
        st["seen"].pop(k, None)
        st["since"].pop(k, None)
        if k == "cleanliness":
            st.pop("environment", None)
        st.get("details", {}).pop(k, None)
        st.get("readings", {}).pop(k, None)
        st.get("experience", {}).pop(k, None)
        if "recent" in st:
            st["recent"] = {op:v for op,v in st["recent"].items() if v["channel"] != k}
        if k == "fun" and st["notes"].get("afterglow", {}).get("source") == "painting":
            st["notes"].pop("afterglow")
    st["enabled"] = enabled
    st["pending"] = {d: v for d, v in st["pending"].items()
                     if (v.get("channel") or body.FIXTURES[v["item"]][1]) in enabled}
    if not enabled:
        st["notes"].clear()


def _place(live):
    timer = body.clock(live)
    if timer and not live.get("walking") and live.get("active_room_id") and live.get("character_grid"):
        return [timer["session"], timer["room_visit"], live.get("need_clock", {}).get("cell_visit"),
                live["active_room_id"], live["character_grid"]]


def _expire(st, live):
    notes = st["notes"]
    if notes.get("place", {}).get("where") != _place(live):
        notes.pop("place", None)
    if notes.get("afterglow", {}).get("until", 0) <= st["active_s"]:
        notes.pop("afterglow", None)


def _update(st, live, when, choice):
    selection = choice.get("participate")
    if _selection(selection, st["policy"]["allowed"]):
        _select(st, selection, when)
        st["selection_explicit"] = True
    if not st["enabled"]:
        return
    for key, value in _pairs(choice.get("rates")):
        if key in st["enabled"] and key in body.RATES and body.number(value) and 0 <= value <= 20:
            st["rates"][key] = value
    for key, note in _pairs(choice.get("notes")):
        if key not in ("place", "afterglow", "preference") or not isinstance(note, str):
            continue
        if not note.strip():
            st["notes"].pop(key, None)
            continue
        entry = {"text": " ".join(note.split())[:64]}
        if key == "place":
            entry["where"] = _place(live)
            if not entry["where"]:
                continue
        if key == "afterglow":
            entry["until"] = st["active_s"] + 1800
        st["notes"][key] = entry


def _pairs(obj):
    return obj.items() if isinstance(obj, dict) else ()


def _experiences(base, st, when):
    from . import need_experiences
    if not any(k in st["enabled"] for k in SUBJECTIVE):
        return []
    return need_experiences.recent(base, st["since"], when, isolated=st["isolated"],
                                   enabled=st["enabled"], excluded=st["rated"], living=st["policy"].get("mode")=="living")


def _evaluate(st, choice, offered, when, prior=()):
    from . import need_experiences
    response = choice.get("feedback")
    if isinstance(response, dict):
        for e in offered:
            if response.get("token") != e["token"] or e["token"] in st["rated"]:
                continue
            channels = need_experiences.effects(e["kind"], {"enjoyed":True,"felt_connected":True})
            answers = {k for k in channels if k in (prior or st["enabled"])
                       and type(response.get("enjoyed" if k=="fun" else "felt_connected")) is bool}
            if not answers:
                continue
            for k, amount in e.get("estimate", {}).items():
                answer = response.get("enjoyed" if k=="fun" else "felt_connected")
                if k in answers and k in st["values"] and (k in st["enabled"] or answer is False):
                    st["values"][k] = body.bounded(st["values"][k] - amount)
            for k, amount in need_experiences.effects(e["kind"], response).items():
                if k in answers and k in st["enabled"] and e["timestamp"] >= st["since"][k]:
                    st["values"][k] = body.bounded(st["values"].get(k, 50) + amount)
                    if (e["kind"] == "painting" and k == "fun"
                            and "afterglow" not in dict(_pairs(choice.get("notes")))):
                        st["notes"]["afterglow"] = {"text": "画得尽兴", "source": "painting",
                                                    "until": st["active_s"] + 1800}
            if any(type(response.get(k)) is bool for k in ("enjoyed", "felt_connected")):
                st["rated"][e["token"]] = when
    # An explicit self-assessment supersedes the example delta. Never infer it from prose.
    for key, value in _pairs(choice.get("ratings")):
        if key in SUBJECTIVE and key in st["enabled"] and body.number(value) and 0 <= value <= 100:
            st["values"][key] = value


def _optional(fn):
    """A damaged private ledger must not abort the household's independent decision."""
    from functools import wraps

    @wraps(fn)
    def guard(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError, OverflowError,
                RecursionError) as exc:
            logging.warning("life_needs.%s unavailable (%s)", fn.__name__, type(exc).__name__)
            return None
    return guard


attach_environment = _optional(need_details.attach)
offer_interests = _optional(need_interests.offer)


def _valid_root(base, trigger, root, isolated):
    if trigger == "scheduled_heartbeat":
        return True
    return bool(trigger == "focus_continuation" and root and any(
        isinstance(e, dict) and e.get("decision_id") == root and e.get("isolated") is isolated
        and e.get("trigger_source") == "scheduled_heartbeat" and e.get("ok") is True
        and e.get("decided_by") == "kuangquanshui_llm" and e.get("degraded") is False
        for e in read_jsonl(base / "studio_history.jsonl", limit=64)))


@_optional
def observe(base, live, now_iso, mode, *, isolated=False):
    """Observe a skipped turn without calling the model or presenting a notice."""
    if not any((base / ".needs" / name).is_file() for name in ("state.json", "living.json")):
        return
    with _journal(base, isolated) as st:
        if not st or not st["enabled"]:
            return
        now = dt.datetime.fromisoformat(now_iso)
        last = st.get("clock") or {}
        body.advance(st, live, now, last.get("usable", []), mode)
        body.settle(st, base, now)
        if need_details.enabled(st):
            need_details.present(st, now, live)
        _expire(st, live)
        st["generation"] += 1


@_optional
def prepare(base, live, payload, now_iso, trigger, root="", *, isolated=False):
    """Sample only at a real studio opportunity. No automatic opt-in and no action suggestion."""
    if (not (base / "needs_policy.json").is_file() or live.get("home_live") is not True
            or live.get("autonomy_paused") is not False
            or not _valid_root(base, trigger, root, isolated)):
        return None
    with _journal(base, isolated) as st:
        if not st:
            return None
        if not st["enabled"] and st["offered"]:
            return dict(dormant=True, generation=st["generation"], policy=st["policy"],
                        when=now_iso, isolated=isolated, trigger=trigger)
        if st.pop("reset_window", False):
            # An opt-out interval cannot supply new experiences after a policy change.
            st["since"] = {k: now_iso for k in st["enabled"]}
        now = dt.datetime.fromisoformat(now_iso)
        usable = body.available(payload.get("world_overview") or {})
        previous = st["values"].copy()
        before = st["active_s"]
        body.advance(st, live, now, usable, "active")
        body.settle(st, base, now)
        _expire(st, live)
        st["generation"] += 1
        st["rated"] = {k: v for k, v in st["rated"].items()
                       if dt.timedelta(0) <= now - dt.datetime.fromisoformat(v) <= dt.timedelta(hours=2)}
        view = {"available": st["policy"]["allowed"], "participating": st["enabled"]}
        bands = {k: body.band(st["values"][k]) for k in st["enabled"] if k in body.RATES}
        changes = {k: v for k, v in bands.items() if v != st["seen"].get(k)}
        experiences = _experiences(base, st, now_iso)
        if st["policy"]["mode"] == "living":
            # Automatic readings are not a claim that she opted in or rated anything.
            view.pop("participating")
            view["tracking"] = list(st["enabled"])
            experiences = living.sample(base, st, now, experiences, st["active_s"] - before)[-5:]
            view.update(living.view(st))
            view["details"] = need_details.present(st, now, live)
            view["experience"] = need_interests.describe(st, now)
            view["delta"] = {k:round(st["values"][k]-previous[k], 2) for k in st["enabled"]}
            view["recent"] = {op:v for op,v in st.get("recent", {}).items()
                              if v["channel"] in st["enabled"] and
                              dt.timedelta(0) <= now-dt.datetime.fromisoformat(v["at"]) < dt.timedelta(days=1)}
        if st["enabled"]:
            view.update(changes=changes, experiences=experiences,
                        rates={k: st["rates"][k] for k in st["enabled"] if k in body.RATES},
                        notes={k: n["text"] for k, n in st["notes"].items()},
                        ratings={k: st["values"].get(k) for k in st["enabled"] if k in SUBJECTIVE})
        if st["policy"]["mode"] == "living":
            view.pop("ratings", None)
        return dict(generation=st["generation"], policy=st["policy"], view=view, bands=bands,
                    experiences=experiences, when=now_iso, isolated=isolated,
                    pursuit=st.get("details", {}).get("fun", {}).get("pursuit"))


@_optional
def finish(base, live, ticket, choice, record):
    """Apply only the optional fields of this response. Never log self-reports in shared history."""
    if not ticket or not isinstance(record, dict) or not record.get("decision_id"):
        return
    dormant = ticket.get("dormant", False)
    if dormant and (not isinstance(choice, dict) or choice.get("open_settings") is not True
                    or record.get("ok") is not True or record.get("trigger_source") != ticket["trigger"]):
        return
    with _journal(base, ticket["isolated"]) as st:
        if not st or st["policy"] != ticket["policy"] or st["generation"] != ticket["generation"]:
            return
        if (record.get("degraded") is not False or record.get("decided_by") != "kuangquanshui_llm"
                or record.get("isolated") is not ticket["isolated"]
                or record.get("timestamp") != ticket["when"]):
            if not dormant:
                st["generation"] += 1
                st["clock"] = None
            return
        if dormant:
            if st["enabled"] or not st["offered"]:
                return
            if "participate" not in choice:
                # No extra call. Only the next normal opportunity shows the settings.
                st.update(offered=False, clock=None, generation=st["generation"] + 1)
                return
            if not _selection(choice["participate"], st["policy"]["allowed"]) or not choice["participate"]:
                return
            st.pop("reset_window", None)
            st["clock"] = None
        st["generation"] += 1
        st["seen"] = ticket.get("bands", {})
        st["offered"] = True
        if isinstance(choice, dict):
            prior = tuple(st["enabled"])
            _update(st, live, ticket["when"], choice)
            _evaluate(st, choice, ticket.get("experiences", []), ticket["when"], prior)
        if need_details.enabled(st) and "cleanliness" in st["enabled"]:
            st["environment"] = ticket.get("environment", {})
        need_interests.update(st, choice if isinstance(choice,dict) else {}, ticket)
        body.remember_use(st, record)
