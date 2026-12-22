#!/usr/bin/env python3
"""《矿泉水的家》自主专注工作模式 (Autonomous Focus Session)

职责：
  - 由矿泉水自己选择进入（focus_mode="enter"）、继续（"continue"）、退出（"exit"）或恢复专注工作，
    在合理的步数、时间与连续报错预算内连续执行多个自主决策步骤，避免独立研发被数分钟一次的心跳切碎。
  - 严格防止并发覆盖（原子 PID 锁 + 陈旧锁回收），每步前检查主人暂停、接管与降级状态，
    绝不妨碍 QQ 消息感知、隐私遮挡或用户一键暂停。
  - 绝不强制进入专注、不设次数阈值强行开工、不预写流程。
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import time
from pathlib import Path
from typing import Callable

import mac_ui_bridge
from home_storage import atomic_write_json

MAX_FOCUS_STEPS = 6
DEFAULT_FOCUS_STEPS = 4
MAX_FOCUS_SECONDS = 180.0
MAX_CONSECUTIVE_ERRORS = 3
STALE_LOCK_SECONDS = 300.0
EXIT_ACTIONS = frozenset({"do_nothing", "keep_current", "rest", "daily_activity"})


def _now_iso() -> str:
    return datetime.datetime.now().isoformat(timespec="seconds")


def _session_path(data_dir: Path) -> Path:
    return data_dir / "focus_session.json"


def _lock_path(data_dir: Path) -> Path:
    d = data_dir / ".home_life"
    d.mkdir(parents=True, exist_ok=True)
    return d / "focus_session.lock"


def load_focus_session(data_dir: Path) -> dict:
    p = _session_path(data_dir)
    if not p.exists():
        return {}
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def save_focus_session(data_dir: Path, session: dict) -> None:
    atomic_write_json(_session_path(data_dir), session)


def acquire_focus_lock(data_dir: Path) -> tuple[bool, str]:
    lp = _lock_path(data_dir)
    now = time.time()
    payload = json.dumps({"pid": os.getpid(), "acquired_at": now, "iso": _now_iso()}, ensure_ascii=False)
    for _ in range(2):
        try:
            fd = os.open(str(lp), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
            try:
                os.write(fd, payload.encode("utf-8"))
            finally:
                os.close(fd)
            return True, "acquired"
        except FileExistsError:
            try:
                existing = json.loads(lp.read_text(encoding="utf-8"))
                acq = float(existing.get("acquired_at", 0))
                pid = int(existing.get("pid", 0))
                stale = (now - acq) > STALE_LOCK_SECONDS
                dead = False
                if pid > 0 and pid != os.getpid():
                    try:
                        os.kill(pid, 0)
                    except ProcessLookupError:
                        dead = True
                    except PermissionError:
                        dead = False
                if stale or dead:
                    lp.unlink(missing_ok=True)
                    continue
                return False, f"focus_lock_held_by_pid_{pid}"
            except Exception:
                lp.unlink(missing_ok=True)
                continue
    return False, "focus_lock_busy"


def release_focus_lock(data_dir: Path) -> None:
    lp = _lock_path(data_dir)
    try:
        if lp.exists():
            existing = json.loads(lp.read_text(encoding="utf-8"))
            if int(existing.get("pid", 0)) == os.getpid():
                lp.unlink(missing_ok=True)
    except Exception:
        lp.unlink(missing_ok=True)


def should_interrupt_focus(
    data_dir: Path,
    http_fn: Callable | None = None,
    apply_to_room: bool = True,
) -> tuple[bool, str]:
    ctrl = mac_ui_bridge.get_automation_control(data_dir)
    if ctrl.get("paused"):
        return True, "owner_automation_paused"
    if apply_to_room and http_fn is not None:
        try:
            st = http_fn("GET", "/state", None)
            if isinstance(st, dict) and st.get("autonomy_paused"):
                return True, "room_autonomy_paused"
        except Exception:
            pass
    return False, ""


def _make_session_id(goal: str) -> str:
    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    h = hashlib.sha256(f"{ts}:{goal}:{os.getpid()}".encode()).hexdigest()[:6]
    return f"focus_{ts}_{h}"


def run_with_focus(
    step_fn: Callable[..., dict],
    *,
    base_dir: Path,
    apply_to_room: bool = True,
    http_callable: Callable | None = None,
    trigger: str = "scheduled_heartbeat",
    step_delay_sec: float = 1.2,
    max_seconds: float = MAX_FOCUS_SECONDS,
) -> dict:
    """Execute one heartbeat step; if the model explicitly elects to enter/continue
    focus mode, continue bounded autonomous steps until she exits, pauses, or hits budget."""
    locked, lock_reason = acquire_focus_lock(base_dir)
    if not locked:
        return {
            "ok": False,
            "skipped": True,
            "execution_status": "focus_lock_held",
            "reason": lock_reason,
        }

    started = time.monotonic()
    try:
        first_res = step_fn(trigger=trigger)
        if not isinstance(first_res, dict) or first_res.get("degraded"):
            return first_res

        fc = first_res.get("focus_control") if isinstance(first_res.get("focus_control"), dict) else {}
        req_mode = str(fc.get("mode", "")).strip().lower()
        first_action = str(first_res.get("action", "")).strip()

        existing = load_focus_session(base_dir)
        if req_mode == "exit" or first_action in EXIT_ACTIONS:
            if existing and existing.get("status") in ("active", "paused", "budget_paused"):
                existing["status"] = "exited"
                existing["updated_at"] = _now_iso()
                existing["exit_reason"] = "model_exited" if req_mode == "exit" else f"action_{first_action}"
                save_focus_session(base_dir, existing)
            return first_res

        if req_mode not in ("enter", "continue"):
            return first_res

        raw_max = fc.get("max_steps", DEFAULT_FOCUS_STEPS)
        try:
            max_steps = max(2, min(MAX_FOCUS_STEPS, int(raw_max)))
        except Exception:
            max_steps = DEFAULT_FOCUS_STEPS

        # An unrelated new focus must never inherit the last project's identity.
        if req_mode != "continue" or existing.get("status") not in ("active", "paused", "budget_paused") or any(
                fc.get(k) and existing.get(k) and fc[k] != existing[k] for k in ("project_id", "goal_id")):
            existing = {}
        goal = str(fc.get("goal") or existing.get("goal") or first_res.get("thought") or "").strip()[:140]
        goal_id = str(first_res.get("goal_id") or fc.get("goal_id") or existing.get("goal_id") or "")
        project_id = str(fc.get("project_id") or existing.get("project_id") or "")

        resuming = (
            req_mode == "continue"
            and bool(existing.get("session_id"))
            and existing.get("status") in ("paused", "budget_paused", "active")
        )
        session = {
            "session_id": existing["session_id"] if resuming else _make_session_id(goal),
            "status": "active",
            "goal": goal,
            "goal_id": goal_id,
            "project_id": project_id,
            "started_at": existing.get("started_at", _now_iso()) if resuming else _now_iso(),
            "updated_at": _now_iso(),
            "step_index": 1,
            "max_steps": max_steps,
            "total_steps_lifetime": int(existing.get("total_steps_lifetime", 0)) + 1 if resuming else 1,
            "step_decision_ids": (list(existing.get("step_decision_ids", []))[-12:] if resuming else []) + [str(first_res.get("decision_id", ""))],
            "consecutive_errors": 0 if first_res.get("ok") else 1,
            "last_action": first_action,
            "last_status": str(first_res.get("execution_status", "")),
            "pause_reason": "",
            "exit_reason": "",
        }
        save_focus_session(base_dir, session)

        latest = first_res
        steps_run = 1
        while session["step_index"] < max_steps:
            if (time.monotonic() - started) >= max_seconds:
                session["status"] = "budget_paused"
                session["pause_reason"] = "time_budget_reached"
                session["updated_at"] = _now_iso()
                save_focus_session(base_dir, session)
                break

            if session["consecutive_errors"] >= MAX_CONSECUTIVE_ERRORS:
                session["status"] = "paused"
                session["pause_reason"] = "consecutive_errors_limit"
                session["updated_at"] = _now_iso()
                save_focus_session(base_dir, session)
                break

            interrupted, intr_reason = should_interrupt_focus(base_dir, http_callable, apply_to_room)
            if interrupted:
                session["status"] = "paused"
                session["pause_reason"] = intr_reason
                session["updated_at"] = _now_iso()
                save_focus_session(base_dir, session)
                break

            if step_delay_sec > 0:
                time.sleep(step_delay_sec)

            cont_trigger = "focus_continuation" if trigger == "scheduled_heartbeat" else f"{trigger}_continuation"
            nxt = step_fn(trigger=cont_trigger)
            steps_run += 1
            latest = nxt
            session["step_index"] += 1
            session["total_steps_lifetime"] += 1
            session["updated_at"] = _now_iso()
            if isinstance(nxt, dict) and nxt.get("decision_id"):
                session["step_decision_ids"] = (session["step_decision_ids"] + [str(nxt["decision_id"])])[-16:]

            if not isinstance(nxt, dict) or nxt.get("degraded"):
                session["status"] = "paused"
                session["pause_reason"] = "llm_degraded"
                save_focus_session(base_dir, session)
                break

            act = str(nxt.get("action", "")).strip()
            nfc = nxt.get("focus_control") if isinstance(nxt.get("focus_control"), dict) else {}
            nmode = str(nfc.get("mode", "")).strip().lower()
            session["last_action"] = act
            session["last_status"] = str(nxt.get("execution_status", ""))
            session["consecutive_errors"] = 0 if nxt.get("ok") else (session["consecutive_errors"] + 1)

            if nmode == "exit" or act in EXIT_ACTIONS:
                session["status"] = "exited"
                session["exit_reason"] = "model_exited" if nmode == "exit" else f"action_{act}"
                save_focus_session(base_dir, session)
                break

            if session["step_index"] >= max_steps:
                session["status"] = "budget_paused"
                session["pause_reason"] = "step_budget_reached"
            save_focus_session(base_dir, session)

        out = dict(latest)
        out["focus_summary"] = {
            "session_id": session["session_id"],
            "status": session["status"],
            "steps_in_burst": steps_run,
            "step_decision_ids": session["step_decision_ids"][-steps_run:],
            "pause_reason": session.get("pause_reason", ""),
            "exit_reason": session.get("exit_reason", ""),
        }
        return out
    finally:
        release_focus_lock(base_dir)
