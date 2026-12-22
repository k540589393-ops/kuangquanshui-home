#!/usr/bin/env python3
"""《矿泉水的家》事件驱动自愿作息调度 (Event-Driven Voluntary Sleep/Wake Schedule)

原则：
  - 系统绝不替矿泉水规定作息时间、绝不强制早睡早起。
  - 当她在 `rest`、`do_nothing` 或 `keep_current` 中主动附带可选参数 `sleep_until`（如 "07:30" 或 ISO 时间）
    或 `sleep_minutes`（如 120）时，心跳引擎在醒来时间前跳过重复的 LLM 定时调用，避免夜间反复输出同一句“夜深了躺着”。
  - 睡眠期间一旦发生真实外部/环境事件（主人 QQ/小屋留言、主人互动、小猫或环境物件状态变化、
    房间布局变化、长期项目到期提醒或她自己设定的定时醒来），立即提前提供一次思考机会；
    醒来后她依然完全自由决定继续睡、保持沉默或起床行动。
"""
from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path

from home_storage import atomic_write_json

SCHEDULE_FILENAME = ".sleep_schedule.json"
MIN_SLEEP_MINUTES = 5.0
MAX_SLEEP_MINUTES = 720.0  # Safety ceiling: 12 hours max per voluntary sleep stretch


def _schedule_path(base_dir: Path) -> Path:
    return base_dir / SCHEDULE_FILENAME


def load_sleep_schedule(base_dir: Path) -> dict:
    p = _schedule_path(base_dir)
    if not p.exists():
        return {}
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (ValueError, OSError):
        return {}


def parse_voluntary_wake_time(plan: dict, now_dt: dt.datetime | None = None) -> tuple[dt.datetime, float] | None:
    """Parse optional voluntary sleep_until / wake_at / sleep_minutes from a model plan.
    Returns (wake_dt, duration_minutes) or None if the model did not set a sleep schedule."""
    if not isinstance(plan, dict):
        return None
    now = now_dt or dt.datetime.now()
    raw_until = str(plan.get("sleep_until") or plan.get("wake_at") or "").strip()
    raw_mins = plan.get("sleep_minutes")
    if raw_mins is None:
        raw_mins = plan.get("wake_in_minutes")

    wake_dt: dt.datetime | None = None
    if raw_until:
        # 1) "HH:MM" or "HH:MM:SS"
        m = re.fullmatch(r"(\d{1,2}):(\d{2})(?::(\d{2}))?", raw_until)
        if m:
            hh, mm, ss = int(m.group(1)), int(m.group(2)), int(m.group(3) or 0)
            if 0 <= hh <= 23 and 0 <= mm <= 59 and 0 <= ss <= 59:
                cand = now.replace(hour=hh, minute=mm, second=ss, microsecond=0)
                if cand <= now + dt.timedelta(minutes=1):
                    cand += dt.timedelta(days=1)
                wake_dt = cand
        else:
            # 2) ISO datetime string
            try:
                cand = dt.datetime.fromisoformat(raw_until.replace("Z", "+00:00"))
                if cand.tzinfo is not None and now.tzinfo is None:
                    cand = cand.astimezone().replace(tzinfo=None)
                elif cand.tzinfo is None and now.tzinfo is not None:
                    cand = cand.replace(tzinfo=now.tzinfo)
                wake_dt = cand
            except ValueError:
                wake_dt = None
    elif raw_mins is not None and raw_mins != "":
        try:
            mins = float(raw_mins)
            if mins > 0:
                wake_dt = now + dt.timedelta(minutes=mins)
        except (TypeError, ValueError):
            wake_dt = None

    if wake_dt is None:
        return None
    delta_min = (wake_dt - now).total_seconds() / 60.0
    if delta_min < MIN_SLEEP_MINUTES:
        return None
    clamped_min = min(MAX_SLEEP_MINUTES, delta_min)
    clamped_dt = now + dt.timedelta(minutes=clamped_min)
    return clamped_dt.replace(microsecond=0), round(clamped_min, 1)


def _snapshot_env_versions(live_state: dict) -> dict[str, int | str | None]:
    env = live_state.get("environment_objects") if isinstance(live_state.get("environment_objects"), dict) else {}
    out: dict[str, int | str | None] = {}
    for oid, rec in env.items():
        if not isinstance(rec, dict):
            continue
        st = rec.get("state")
        if isinstance(st, dict) and "state_version" in st:
            out[str(oid)] = st.get("state_version")
        elif isinstance(rec.get("last_observed_state"), dict) and "state_version" in rec["last_observed_state"]:
            out[str(oid)] = rec["last_observed_state"].get("state_version")
        else:
            out[str(oid)] = str(rec.get("visibility", "unknown"))
    return out


def _latest_owner_dialogue_ts(base_dir: Path) -> str:
    p = base_dir / "dialogue.jsonl"
    if not p.exists():
        return ""
    latest = ""
    try:
        for line in p.read_text(encoding="utf-8").splitlines()[-40:]:
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict) and str(row.get("sender", "")).lower() in ("owner", "user", "visitor"):
                ts = str(row.get("timestamp", ""))
                if ts > latest:
                    latest = ts
    except OSError:
        return ""
    return latest


def _pending_qq_ids(base_dir: Path) -> list[str]:
    p = base_dir / "perception_events.json"
    if not p.exists():
        return []
    try:
        doc = json.loads(p.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return []
    evs = doc.get("events") if isinstance(doc, dict) else []
    if not isinstance(evs, list):
        return []
    return [str(e.get("event_id", "")) for e in evs if isinstance(e, dict) and e.get("status") == "pending" and e.get("event_id")]


def _has_due_deferred_qq(base_dir: Path, now_dt: dt.datetime) -> bool:
    p = base_dir / "perception_events.json"
    if not p.exists():
        return False
    try:
        doc = json.loads(p.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return False
    evs = doc.get("events") if isinstance(doc, dict) else []
    now_iso = now_dt.isoformat(timespec="seconds")
    for e in evs or []:
        if not isinstance(e, dict) or e.get("status") != "model_deferred":
            continue
        rev = str(e.get("revisit_after", "")).strip()
        if rev and rev <= now_iso:
            return True
    return False


def _find_due_projects(base_dir: Path, set_at_iso: str, now_dt: dt.datetime) -> list[str]:
    pdir = base_dir / "projects"
    if not pdir.exists():
        return []
    now_iso = now_dt.isoformat(timespec="seconds")
    due = []
    for pf in sorted(pdir.glob("*.json")):
        if pf.name == "registry.json":
            continue
        try:
            proj = json.loads(pf.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            continue
        if not isinstance(proj, dict) or proj.get("status") not in ("active", "clarifying", "paused"):
            continue
        for key in ("remind_at", "due_at", "wake_at"):
            val = str(proj.get(key, "")).strip()
            if val and val <= now_iso and (not set_at_iso or val >= set_at_iso):
                due.append(str(proj.get("project_id") or pf.stem))
                break
    return due


def set_voluntary_sleep(
    base_dir: Path,
    *,
    decision_id: str,
    action: str,
    plan: dict,
    live_state: dict | None = None,
    now_dt: dt.datetime | None = None,
) -> dict | None:
    """Persist a voluntary sleep schedule when the model explicitly chooses sleep_until / sleep_minutes."""
    now = (now_dt or dt.datetime.now()).replace(microsecond=0)
    parsed = parse_voluntary_wake_time(plan, now)
    if parsed is None:
        return None
    wake_dt, duration_min = parsed
    st = live_state if isinstance(live_state, dict) else {}
    rec = {
        "active": True,
        "set_by_decision_id": str(decision_id),
        "action": str(action),
        "set_at": now.isoformat(timespec="seconds"),
        "set_at_ts": round(now.timestamp(), 3),
        "wake_at": wake_dt.isoformat(timespec="seconds"),
        "wake_at_ts": round(wake_dt.timestamp(), 3),
        "duration_minutes": duration_min,
        "wake_note": str(plan.get("wake_note") or plan.get("thought") or "").strip()[:100],
        "baseline": {
            "env_versions": _snapshot_env_versions(st),
            "layout_version": int((st.get("room_layout") or {}).get("layout_version", 1)),
            "pending_qq_ids": _pending_qq_ids(base_dir),
            "last_owner_dialogue_ts": _latest_owner_dialogue_ts(base_dir),
        },
        "last_wake": {},
    }
    atomic_write_json(_schedule_path(base_dir), rec)
    return rec


def clear_voluntary_sleep(base_dir: Path, reason: str = "active_action", now_dt: dt.datetime | None = None) -> None:
    existing = load_sleep_schedule(base_dir)
    if not existing or not existing.get("active"):
        return
    now = (now_dt or dt.datetime.now()).replace(microsecond=0)
    existing["active"] = False
    existing["last_wake"] = {
        "reason": str(reason),
        "woke_at": now.isoformat(timespec="seconds"),
        "planned_wake_at": existing.get("wake_at", ""),
        "acknowledged": True,
    }
    atomic_write_json(_schedule_path(base_dir), existing)


def check_wake_gate(
    base_dir: Path,
    live_state: dict | None = None,
    now_dt: dt.datetime | None = None,
) -> dict:
    """Evaluate whether a scheduled heartbeat should skip LLM call (voluntary sleep active)
    or wake up (scheduled wake time reached or real event occurred)."""
    sched = load_sleep_schedule(base_dir)
    if not sched or not sched.get("active"):
        return {"should_run": True, "sleeping": False, "wake_reason": ""}

    now = (now_dt or dt.datetime.now()).replace(microsecond=0)
    now_ts = now.timestamp()
    wake_at_ts = float(sched.get("wake_at_ts", 0))
    baseline = sched.get("baseline") if isinstance(sched.get("baseline"), dict) else {}
    st = live_state if isinstance(live_state, dict) else {}

    wake_reason = ""
    wake_detail: dict = {}

    # 1) Planned wake time reached
    if now_ts >= wake_at_ts:
        wake_reason = "scheduled_wake_time"
    else:
        # 2) New pending QQ message from owner
        prev_qq = set(baseline.get("pending_qq_ids") or [])
        cur_qq = _pending_qq_ids(base_dir)
        new_qq = [eid for eid in cur_qq if eid not in prev_qq]
        if new_qq:
            wake_reason = "owner_qq_message"
            wake_detail = {"new_event_ids": new_qq[:4]}
        # 3) New owner dialogue message in home chat
        elif _latest_owner_dialogue_ts(base_dir) > max(str(baseline.get("last_owner_dialogue_ts", "")), str(sched.get("set_at", ""))):
            wake_reason = "owner_dialogue"
        # 4) Pending owner room click/interaction
        elif isinstance(st.get("pending_owner_interaction"), dict) and bool(st.get("pending_owner_interaction")):
            wake_reason = "owner_interaction"
        # 5) Deferred QQ revisit due
        elif _has_due_deferred_qq(base_dir, now):
            wake_reason = "deferred_message_due"
        else:
            # 6) Cat / environment object state change or room layout change
            prev_env = baseline.get("env_versions") if isinstance(baseline.get("env_versions"), dict) else {}
            cur_env = _snapshot_env_versions(st)
            changed_objs = [
                oid for oid, val in cur_env.items()
                if oid in prev_env and prev_env[oid] != val and val != "unobserved"
            ]
            cur_lv = int((st.get("room_layout") or {}).get("layout_version", 1)) if st.get("room_layout") else None
            prev_lv = baseline.get("layout_version")
            if changed_objs:
                wake_reason = "environment_state_changed"
                wake_detail = {"changed_objects": changed_objs[:6]}
            elif cur_lv is not None and prev_lv is not None and int(cur_lv) != int(prev_lv):
                wake_reason = "room_layout_changed"
                wake_detail = {"layout_version": cur_lv}
            else:
                # 7) Long-term project reminder / due date reached
                due_projs = _find_due_projects(base_dir, str(sched.get("set_at", "")), now)
                if due_projs:
                    wake_reason = "project_milestone_due"
                    wake_detail = {"project_ids": due_projs[:4]}

    if wake_reason:
        sched["active"] = False
        sched["last_wake"] = {
            "reason": wake_reason,
            "woke_at": now.isoformat(timespec="seconds"),
            "planned_wake_at": sched.get("wake_at", ""),
            "early_wake": wake_reason != "scheduled_wake_time",
            "detail": wake_detail,
            "acknowledged": False,
        }
        atomic_write_json(_schedule_path(base_dir), sched)
        return {
            "should_run": True,
            "sleeping": False,
            "woke_up": True,
            "wake_reason": wake_reason,
            "detail": wake_detail,
        }

    rem_min = max(0.0, round((wake_at_ts - now_ts) / 60.0, 1))
    return {
        "should_run": False,
        "sleeping": True,
        "reason": "voluntary_sleep",
        "wake_at": sched.get("wake_at", ""),
        "remaining_minutes": rem_min,
        "wake_note": sched.get("wake_note", ""),
        "set_by_decision_id": sched.get("set_by_decision_id", ""),
    }


def summarize_sleep_status_for_model(base_dir: Path) -> dict:
    """Compact neutral status exposed to planning.py (does not nag or prescribe wake/sleep)."""
    sched = load_sleep_schedule(base_dir)
    if not sched:
        return {"voluntary_sleep_active": False}
    if sched.get("active"):
        return {
            "voluntary_sleep_active": True,
            "wake_at": sched.get("wake_at", ""),
            "wake_note": sched.get("wake_note", ""),
        }
    lw = sched.get("last_wake") if isinstance(sched.get("last_wake"), dict) else {}
    if lw and not lw.get("acknowledged"):
        return {
            "voluntary_sleep_active": False,
            "just_woke_up": True,
            "wake_reason": lw.get("reason", ""),
            "early_wake": bool(lw.get("early_wake", False)),
            "planned_wake_at": lw.get("planned_wake_at", ""),
            "detail": lw.get("detail") or {},
        }
    return {"voluntary_sleep_active": False}


def acknowledge_wake(base_dir: Path) -> None:
    sched = load_sleep_schedule(base_dir)
    lw = sched.get("last_wake") if isinstance(sched.get("last_wake"), dict) else {}
    if lw and not lw.get("acknowledged"):
        lw["acknowledged"] = True
        sched["last_wake"] = lw
        atomic_write_json(_schedule_path(base_dir), sched)
