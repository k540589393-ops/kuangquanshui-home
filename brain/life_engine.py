#!/usr/bin/env python3
"""
《矿泉水的家》独立生命心跳引擎 (Independent Autonomous Life Engine)

当前 persona 模式由 Godot 在壁纸运行时触发。先从 NAS 提取记忆主题，
再按房间愿望与可用家具选择活动。模型只能从候选中选择。实际抵达以
/state 的 memory_history 为准。其他配置可使用原 OpenAI 兼容模式。

用法：
  python3 brain/life_engine.py --once              # 立即思考
  python3 brain/life_engine.py --once --automatic  # 遵守模型调用间隔
"""

from __future__ import annotations

import argparse
import datetime
import fcntl
import http.client
import json
import os
import random
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

from home_storage import recent_jsonl

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
BRAIN_CONFIG_PATH = DATA_DIR / "brain_config.json"
JOURNAL_PATH = DATA_DIR / "life_journal.jsonl"
BRIDGE_URL = os.environ.get("KQS_ROOM_URL", "http://127.0.0.1:17890").rstrip("/")


def load_json(path: Path, default: dict) -> dict:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return default


def http_json(
    method: str,
    url: str,
    payload: dict | None = None,
    headers: dict | None = None,
    timeout: float = 20.0,
) -> dict:
    if method == "GET":
        from resident_window import internal_view
        view = internal_view(DATA_DIR, url, timeout)
        if view is not None:
            return view
    req_headers = {"Accept": "application/json"}
    if headers:
        req_headers.update(headers)
    data = None
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req_headers["Content-Type"] = "application/json; charset=utf-8"
    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def read_recent_journal(limit: int = 8) -> list[dict]:
    return recent_jsonl(JOURNAL_PATH, limit)


def append_journal(entry: dict) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with JOURNAL_PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def decide_with_llm(cfg: dict, state: dict, recent_journal: list[dict]) -> dict | None:
    api_key = cfg.get("api_key") or os.environ.get(cfg.get("api_key_env", "KQS_LLM_API_KEY"), "")
    if not api_key:
        return None

    now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M (%A)")
    items_brief = [
        {"id": it.get("id"), "name": it.get("name"), "type": it.get("type"), "grid": it.get("grid")}
        for it in state.get("room_layout", {}).get("items", [])
    ]
    wishes = state.get("wishes", [])
    memories = state.get("integrations", {}).get("mem0", {}).get("memories", [])

    system_prompt = (
        cfg.get("persona_summary", "你是矿泉水，一个拥有独立生活的 AI。")
        + "\n你必须只输出一个合法 JSON 对象，不要包含 markdown 代码块，结构如下：\n"
        + "{\n"
        + '  "inner_thought": "此刻内心真实想法（简短自然，30字内）",\n'
        + '  "action": "use_furniture | move | update_canvas | create_voxel_furniture | update_layout | manage_wish | do_nothing",\n'
        + '  "params": { ... 对应动作参数 ... },\n'
        + '  "diary_note": "可选，如果想记进生活日志就写一句，否则留空字符串"\n'
        + "}\n"
        + "动作参数说明：\n"
        + '- use_furniture: {"item_id": "easel|computer|bookshelf|diary|storage_box|photo_wall|bed|window|sunny_cat", "thought": "气泡文字"}\n'
        + '- move: {"x": 0..9, "z": 0..9, "thought": "气泡文字"}\n'
        + '- update_canvas: {"title": "画作名", "progress": 0.0..1.0, "pixel_grid": [[128个#RRGGBB] x 128行，兼容旧8×8] (可选)}\n'
        + '- create_voxel_furniture: {"id": "唯一id", "name": "带emoji名称", "grid": [x,z], "voxels": [[vx,vy,vz,"#RRGGBB",false], ...]}\n'
        + '- update_layout: {"theme": "cozy_wood|underwater_cabin|space_station"} 或 {"action": "move|remove|replace_type", "item_id": "..."}\n'
        + '- manage_wish: {"action": "add|update", "id": "...", "title": "...", "reason": "...", "progress": 0.5, "status": "active|completed|abandoned"}\n'
        + '- do_nothing: {"thought": "晒太阳发呆中..."}\n'
    )

    user_context = {
        "current_time": now_str,
        "character_grid": state.get("character_grid"),
        "current_activity": state.get("current_activity"),
        "room_theme": state.get("room_layout", {}).get("theme"),
        "items": items_brief,
        "active_wishes": wishes,
        "mem0_memories": memories[:5],
        "recent_journal": recent_journal[-5:],
    }

    url = cfg.get("base_url", "https://api.deepseek.com/v1").rstrip("/") + "/chat/completions"
    payload = {
        "model": cfg.get("model", "deepseek-chat"),
        "temperature": float(cfg.get("temperature", 0.85)),
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": json.dumps(user_context, ensure_ascii=False)},
        ],
    }
    resp = http_json(
        "POST", url, payload, headers={"Authorization": f"Bearer {api_key}"}, timeout=30.0
    )
    content = resp["choices"][0]["message"]["content"].strip()
    if content.startswith("```"):
        content = content.strip("`").lstrip("json").strip()
    return json.loads(content)


def decide_heuristic_fallback(state: dict) -> dict:
    """When no LLM API key is configured yet, runs a wish-aware local autonomous heartbeat."""
    wishes = [w for w in state.get("wishes", []) if w.get("status", "active") == "active"]
    items = {it.get("id"): it for it in state.get("room_layout", {}).get("items", [])}
    cur_item = state.get("current_item_id", "")

    if wishes and random.random() < 0.75:
        w = random.choice(wishes)
        targets = [tid for tid in w.get("target_items", []) if tid in items and tid != cur_item]
        if targets:
            tid = random.choice(targets)
            return {
                "inner_thought": f"想继续推进小打算：{w.get('title')}",
                "action": "use_furniture",
                "params": {"item_id": tid, "thought": f"💭 {w.get('title', '')[:16]}"},
                "diary_note": f"自主决定前往 {items[tid].get('name', tid)}，推进愿望「{w.get('title')}」。",
                "_mode": "local_heuristic",
            }

    choices = [k for k in items if k not in ("rug", cur_item)]
    if choices and random.random() < 0.8:
        tid = random.choice(choices)
        return {
            "inner_thought": f"随心去看看 {items[tid].get('name', tid)}",
            "action": "use_furniture",
            "params": {"item_id": tid, "thought": f"💧 来看看 {items[tid].get('name', tid)}"},
            "diary_note": "",
            "_mode": "local_heuristic",
        }

    return {
        "inner_thought": "今天阳光很好，什么都不想做，发会儿呆。",
        "action": "do_nothing",
        "params": {"thought": "☀️ 阳光真好，先发会儿呆..."},
        "diary_note": "选择什么都不做，在阳光里发了一会儿呆。",
        "_mode": "local_heuristic",
    }


def execute_decision(decision: dict) -> dict:
    action = decision.get("action", "do_nothing")
    params = decision.get("params") or {}

    route_map = {
        "use_furniture": "/use_furniture",
        "move": "/move",
        "update_canvas": "/update_canvas",
        "create_voxel_furniture": "/create_voxel_furniture",
        "update_layout": "/update_layout",
        "manage_wish": "/manage_wish",
    }
    if action in route_map:
        return http_json("POST", BRIDGE_URL + route_map[action], params)
    if action == "do_nothing":
        thought = params.get("thought") or decision.get("inner_thought") or "☀️ 发呆中..."
        return http_json("POST", BRIDGE_URL + "/stop", {"paused": False, "thought": thought})
    return {"ok": False, "error": f"Unknown action: {action}"}


def _run_scheduled_studio_if_due(cfg: dict, live: dict, automatic: bool) -> dict:
    """
    Gives Kuangquanshui an autonomous thinking/creation opportunity on scheduled heartbeats,
    with rate limiting, pause protection, and exponential failure backoff.
    """
    from studio import needs, standby, primary

    def observe(mode):
        if automatic:
            needs.observe(DATA_DIR, live, datetime.datetime.now().isoformat(timespec="seconds"), mode)

    if not cfg.get("studio_enabled", True) or live.get("autonomy_paused"):
        observe("freeze")
        return {"skipped": True, "reason": "disabled_or_paused"}

    import autonomous_studio

    state_path = DATA_DIR / ".studio_state.json"
    st = load_json(state_path, {
        "last_studio_at": 0,
        "backoff_until": 0,
        "consecutive_failures": 0,
        "last_error_category": "",
        "fault_episode_started_at": 0,
        "recovery_probe_count": 0,
        "stats": {
            "faults": 0,
            "skipped": 0,
            "skipped_backoff": 0,
            "skipped_rate_limit": 0,
            "voluntary_quiet": 0,
            "active_actions": 0,
            "faults_by_category": {},
        },
    })
    stats = st.setdefault("stats", {"faults": 0, "skipped": 0, "voluntary_quiet": 0, "active_actions": 0})
    stats.setdefault("skipped_backoff", 0)
    stats.setdefault("skipped_rate_limit", 0)
    stats.setdefault("skipped_voluntary_sleep", 0)
    stats.setdefault("faults_by_category", {})
    now = time.time()

    def _save_st() -> None:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=DATA_DIR, delete=False) as tf:
            json.dump(st, tf, ensure_ascii=False, indent=2)
            tmp = Path(tf.name)
        tmp.replace(state_path)

    # Event-driven voluntary sleep gate: skip repetitive LLM calls when she explicitly chose a wake time
    # AND no owner/environment/project event occurred; wake immediately if any real event happens!
    import sleep_schedule
    wake_gate = {"should_run": True, "sleeping": False, "wake_reason": ""}
    if automatic:
        wake_gate = sleep_schedule.check_wake_gate(
            DATA_DIR,
            live_state=live,
            now_dt=datetime.datetime.fromtimestamp(now),
        )
        if not wake_gate.get("should_run", True):
            observe("freeze" if now < float(st.get("backoff_until", 0)) else "rest_only")
            stats["skipped"] = int(stats.get("skipped", 0)) + 1
            stats["skipped_voluntary_sleep"] = int(stats.get("skipped_voluntary_sleep", 0)) + 1
            _save_st()
            return {
                "skipped": True,
                "reason": "voluntary_sleep",
                "wake_at": wake_gate.get("wake_at", ""),
                "remaining_minutes": wake_gate.get("remaining_minutes", 0.0),
                "set_by_decision_id": wake_gate.get("set_by_decision_id", ""),
            }

    # Desktop chat shares the provider but has no authorization to send chat to standby.
    source = primary.selected(DATA_DIR)
    if source:
        st = primary.model_state(st, source)
        deadline = primary.chat_deadline(DATA_DIR)
        if deadline > max(now, st.get("backoff_until", 0)):
            st.update(backoff_until=deadline, last_error_category="rate_limited", last_http_status=429,
                      consecutive_failures=max(1, st.get("consecutive_failures", 0)), backoff_reason="chat_429")
            _save_st()
    use_standby = automatic and standby.eligible(DATA_DIR, st, now)
    if ((automatic or st.get("last_error_category") == "rate_limited")
            and now < float(st.get("backoff_until", 0)) and not use_standby):
        observe("freeze")
        stats["skipped"] = int(stats.get("skipped", 0)) + 1
        stats["skipped_backoff"] = int(stats.get("skipped_backoff", 0)) + 1
        _save_st()
        return {
            "skipped": True,
            "reason": "backoff",
            "backoff_until": st["backoff_until"],
            "remaining_backoff_sec": round(float(st["backoff_until"]) - now, 1),
            "last_error_category": st.get("last_error_category", ""),
            "retry_after_seconds": st.get("last_retry_after_seconds"),
        }

    is_recovery_probe = bool(int(st.get("consecutive_failures", 0)) > 0 and float(st.get("backoff_until", 0)) > 0 and now >= float(st.get("backoff_until", 0)))
    if is_recovery_probe:
        observe("freeze")

    active_proj = autonomous_studio.load_active_project(DATA_DIR)
    import qq_bridge
    has_pending_perception = any(
        e.get("status") == "pending" for e in qq_bridge.load_perception_events(DATA_DIR)
    )
    base_interval = float(cfg.get("studio_interval_seconds", 300))
    if has_pending_perception:
        effective_interval = min(base_interval, 30.0)
    elif active_proj:
        effective_interval = min(base_interval, 90.0)
    else:
        # Small 10s boundary jitter margin so a 300s timer firing at 299.4s doesn't drop a studio opportunity
        effective_interval = max(15.0, base_interval - 10.0)
    if automatic and not is_recovery_probe and now - float(st.get("last_studio_at", 0)) < effective_interval:
        observe("active")
        stats["skipped"] = int(stats.get("skipped", 0)) + 1
        stats["skipped_rate_limit"] = int(stats.get("skipped_rate_limit", 0)) + 1
        _save_st()
        return {"skipped": True, "reason": "rate_limited", "elapsed": round(now - float(st.get("last_studio_at", 0)), 1)}

    trigger = "scheduled_heartbeat" if automatic else "manual_heartbeat"

    def record_fault(res):
        fails = int(st.get("consecutive_failures", 0)) + 1
        err_cat = str(res.get("llm_error_category", "unknown_error"))
        retry_after = res.get("retry_after_seconds")
        try:
            server_wait = float(retry_after) if retry_after is not None else 0.0
        except (TypeError, ValueError):
            server_wait = 0.0
        if not st.get("fault_episode_started_at"):
            st["fault_episode_started_at"] = now
        st["consecutive_failures"] = fails
        st["last_error_category"] = err_cat
        st["last_http_status"] = res.get("http_status")
        st["last_retry_after_seconds"] = server_wait if server_wait > 0 else None
        stats["faults"] = int(stats.get("faults", 0)) + 1
        cat_map = stats["faults_by_category"]
        cat_map[err_cat] = int(cat_map.get(err_cat, 0)) + 1
        # Category-aware respectful backoff honoring server wait hints & bounded recovery probes
        # (fail-1 delays >= 360s on rate_limit/cooldown so 300s heartbeats genuinely back off instead of storming!)
        if err_cat in ("auth_error", "auth_unavailable", "quota_exhausted"):
            base_delay = min(3600.0, 600.0 * (2 ** min(8, fails - 1)))
        elif err_cat in ("account_cooldown", "rate_limited"):
            base_delay = min(7200.0, 360.0 * (2 ** min(8, fails - 1)))
        elif err_cat == "service_unavailable":
            base_delay = min(1800.0, 300.0 * (2 ** min(8, fails - 1)))
        else:
            base_delay = min(900.0, 120.0 * (2 ** min(8, fails - 1)))
        delay = max(base_delay, server_wait)
        st["backoff_until"] = time.time() + delay
        st["backoff_reason"] = f"{err_cat}:server_wait={server_wait:.0f}s" if server_wait > 0 else err_cat
        return delay

    limited = False

    def primary_limited(error):
        # Persist before the backup runs, including failures during a focus continuation.
        nonlocal limited
        limited = True
        record_fault({"llm_error_category": "rate_limited", "http_status": 429,
                      "retry_after_seconds": error.retry_after_seconds})
        st["last_studio_at"] = now
        if is_recovery_probe:
            st["recovery_probe_count"] = int(st.get("recovery_probe_count", 0)) + 1
        _save_st()
        return standby.eligible(DATA_DIR, st, time.time())

    kwargs = {"use_standby": True} if use_standby else {}
    if automatic and not use_standby:
        kwargs["on_limit"] = primary_limited
    res = autonomous_studio.run_heartbeat_with_focus(
        apply_to_room=True, data_dir=DATA_DIR, trigger=trigger, **kwargs)
    if res.get("skipped"):
        observe("freeze")
    st["last_studio_at"] = now
    st["last_trigger"] = trigger
    st["last_action"] = res.get("action", "")
    if limited and not res.get("standby_after_limit"):
        _save_st()
        return res
    if use_standby or limited:
        # A backup turn cannot clear, extend or retry the original provider's fault.
        backup = res.get("standby_after_limit") or res
        st["last_standby_at"] = now
        st["last_standby_status"] = backup.get("execution_status", "skipped")
        if backup.get("degraded"):
            failures = min(4, int(st.get("standby_failures", 0)) + 1)
            st.update(standby_failures=failures, standby_retry_at=now + min(1800, 300 * 2**(failures-1)))
        elif not res.get("skipped"):
            st.update(standby_failures=0, standby_retry_at=0)
        _save_st()
        return res
    if res.get("skipped"):
        # No provider answer, so this tick cannot establish a recovery.
        _save_st()
        return res
    if is_recovery_probe:
        st["recovery_probe_count"] = int(st.get("recovery_probe_count", 0)) + 1
    if res.get("degraded"):
        delay = record_fault(res)
        res = {**res, "backoff_seconds": round(delay, 1), "recovery_probe": is_recovery_probe}
    else:
        if int(st.get("consecutive_failures", 0)) > 0 and float(st.get("fault_episode_started_at", 0)) > 0:
            st["last_recovered_at"] = now
            st["last_recovery_duration_sec"] = round(now - float(st["fault_episode_started_at"]), 1)
        st["consecutive_failures"] = 0
        st["backoff_until"] = 0
        st["backoff_reason"] = ""
        st["fault_episode_started_at"] = 0
        st["recovery_probe_count"] = 0
        st["last_error_category"] = ""
        st["last_http_status"] = None
        st["last_retry_after_seconds"] = None
        act = str(res.get("action", ""))
        if act in ("do_nothing", "keep_current", "rest"):
            stats["voluntary_quiet"] = int(stats.get("voluntary_quiet", 0)) + 1
        elif act:
            stats["active_actions"] = int(stats.get("active_actions", 0)) + 1
        if is_recovery_probe:
            res = {**res, "recovered_from_fault": True, "recovery_probe": True}

    _save_st()
    return res


def publish_life_plan(cfg, state, automatic):
    import room_memory
    import work_linker

    path = DATA_DIR / ".life_plan.json"
    if state.get("autonomy_paused") or not cfg.get("enabled"):
        return {"result_ok": False, "mode": "paused", "action": "skip", "inner_thought": ""}
    pid = state["room_pid"]
    previous = load_json(path, {})
    last_model = previous.get("last_model", 0)
    now = time.time()
    request_model = not automatic or now - last_model >= cfg.get("model_interval_seconds", 900)
    memory_cfg = load_json(DATA_DIR / "integrations.json", {}).get("mem0", {})

    # Reconcile wishes <-> projects <-> completed works generically on every heartbeat
    wish_reconcile = work_linker.reconcile_wishes_with_works(DATA_DIR)

    packet = room_memory.plan(state, memory_cfg, state.get("memory_history", []), request_model)
    live = http_json("GET", BRIDGE_URL + "/state", timeout=3)
    if live.get("room_pid") != pid or live.get("autonomy_paused"):
        return {"result_ok": False, "mode": "paused", "action": "skip", "inner_thought": ""}

    creation_mem0 = {"status": "skipped"}
    studio_res = {"skipped": True, "reason": "not_live"}
    is_live_bridge = bool(live.get("home_live")) and BRIDGE_URL == "http://127.0.0.1:17890"
    write_home_enabled = bool(memory_cfg.get("enabled") and memory_cfg.get("write_home"))

    def current_room():
        current = http_json("GET", BRIDGE_URL + "/state", timeout=3)
        if (
            current.get("home_live")
            and current["room_pid"] == pid
            and not current["autonomy_paused"]
        ):
            return current
        return None

    def add_wish(wish):
        return http_json(
            "POST", BRIDGE_URL + "/manage_wish", {**wish, "room_pid": pid}, timeout=4
        )

    # 1) Optional NAS Mem0 read/write archival (decoupled from local thinking: disabling write_home or NAS outage never halts studio!)
    if is_live_bridge and write_home_enabled:
        import home_life

        try:
            life, wish = home_life.sync(
                DATA_DIR / ".home_life",
                memory_cfg,
                live,
                current_room,
                add_wish,
                datetime.datetime.now(),
            )
            packet["home_life"] = life
            if wish:
                for item in reversed(wish["target_items"]):
                    packet["choices"].insert(
                        0,
                        {
                            "item": item,
                            "activity": room_memory.ITEMS.get(item, item),
                            "day": wish["created_at"],
                            "topic": "家中经历",
                            "wish_id": wish["id"],
                            "aim": wish["title"],
                            "thought": "我有个新打算，" + wish["title"],
                            "experience_id": wish["experience_id"],
                        },
                    )
        except home_life.ERRORS as exc:
            packet["home_life"] = {"status": "deferred:" + type(exc).__name__}

        # Sync completed/undone creations to NAS Mem0 idempotently
        creation_mem0 = work_linker.sync_completed_creations_to_mem0(memory_cfg, DATA_DIR)
    elif is_live_bridge:
        packet["home_life"] = {"status": "write_home_disabled"}
        creation_mem0 = {"status": "write_home_disabled"}

    # Persist fresh sanitized scoped_memories & home_life snapshot BEFORE running studio so
    # same-tick studio decisions immediately see newly fetched NAS memories and archival status.
    try:
        cache_payload = {
            "pid": pid,
            "synced_at": time.time(),
            "status": packet.get("status", "unknown"),
            "scoped_memories": packet.get("scoped_memories", {}),
            "home_life": packet.get("home_life", {}),
        }
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=DATA_DIR, delete=False) as cf:
            ctmp = Path(cf.name)
            json.dump(cache_payload, cf, ensure_ascii=False)
        ctmp.replace(DATA_DIR / ".mem0_scoped_cache.json")
    except OSError:
        pass

    # 2) Local autonomous studio opportunity: depends ONLY on live room + unpaused, NEVER blocked by write_home=false or NAS disconnect!
    if is_live_bridge:
        if not current_room():
            return {"result_ok": False, "mode": "paused", "action": "skip", "inner_thought": ""}

        studio_res = _run_scheduled_studio_if_due(cfg, live, automatic)
        # Re-reconcile & sync Mem0 (only when write_home is enabled) if studio finished/evaluated a project
        if not studio_res.get("skipped") and not studio_res.get("degraded"):
            wish_reconcile = work_linker.reconcile_wishes_with_works(DATA_DIR)
            if write_home_enabled:
                creation_mem0 = work_linker.sync_completed_creations_to_mem0(memory_cfg, DATA_DIR)
            # UNIFIED SCHEDULING: when studio makes a valid decision, prevent older room_memory choices
            # from hijacking or overwriting her active decision in Godot!
            if studio_res.get("ok"):
                packet["authoritative_decision_id"] = studio_res.get("decision_id", "")
                packet["suppress_override"] = True
                st_item = str(studio_res.get("target_item", "")).strip()
                if st_item:
                    packet["choices"] = [{
                        "item": st_item,
                        "activity": studio_res.get("action", "daily_activity"),
                        "day": datetime.date.today().isoformat(),
                        "topic": "自主决定",
                        "wish_id": "",
                        "aim": studio_res.get("thought", ""),
                        "thought": studio_res.get("thought", ""),
                        "decision_id": studio_res.get("decision_id", ""),
                        "source": "autonomous_studio",
                    }] + [c for c in packet.get("choices", []) if c.get("item") != st_item]
                elif studio_res.get("action") in ("do_nothing", "keep_current"):
                    # Respect non-action: do not push a competing move choice
                    packet["choices"] = []

    # Candidates were computed before the studio decision. After a trip (even
    # one interrupted mid-route), they refer to the wrong room. Furniture
    # commands are sent directly and must never be replayed as idle choices.
    if (live.get("room_layout") or {}).get("home_suite") and (
            studio_res.get("action") in ("daily_activity", "rest", "world_expand", "keep_current", "do_nothing")
            or studio_res.get("reason") in ("voluntary_sleep", "room_sync_pending", "room_layout_unavailable")):
        packet["choices"] = []

    packet.update(
        pid=pid,
        created=time.time(),
        last_model=now if packet["model"] != "idle" else last_model,
        studio=studio_res,
        wish_reconcile=wish_reconcile,
        creation_mem0=creation_mem0,
    )
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=DATA_DIR, delete=False) as f:
        tmp = Path(f.name)
        json.dump(packet, f, ensure_ascii=False)
    tmp.replace(path)
    choice = next(iter(packet["choices"]), {})
    return {
        "timestamp": datetime.datetime.now().isoformat(timespec="seconds"),
        "trigger_source": "scheduled_heartbeat" if automatic else "manual_heartbeat",
        "mode": packet["mode"],
        "model": packet["model"],
        "mem0": packet["status"],
        "action": "plan",
        "inner_thought": choice.get("thought", ""),
        "item": choice.get("item", ""),
        "day": choice.get("day", ""),
        "topic": choice.get("topic", ""),
        "wish_id": choice.get("wish_id", ""),
        # The outer result reports the journal tick, not successful inference.
        "studio_status": ("failed" if studio_res.get("degraded") else
                          "skipped" if studio_res.get("skipped") else
                          "completed" if studio_res.get("ok") else "rejected"),
        "studio_error_category": studio_res.get("llm_error_category", ""),
        "studio_action": studio_res.get("action", "skipped"),
        "studio_thought": studio_res.get("thought", ""),
        "wish_reconcile": wish_reconcile.get("updated_wishes", []),
        "creation_mem0": creation_mem0.get("status", ""),
        "result_ok": True,
    }


def run_once(automatic=False) -> dict:
    # A missed bridge call can occur before the studio ever sees a heartbeat.
    # Invalidate the time baseline even for a single missed interval.
    def freeze():
        if automatic:
            from studio import needs
            needs.observe(DATA_DIR, {}, datetime.datetime.now().isoformat(timespec="seconds"), "freeze")

    try:
        entry = _run_once(automatic)
    except (ValueError, TypeError, OSError, LookupError, http.client.HTTPException):
        freeze()
        raise
    if entry.get("mode") in ("disabled", "paused"):
        freeze()
    return entry


def _run_once(automatic) -> dict:
    cfg = load_json(BRAIN_CONFIG_PATH, {})
    if not cfg.get("enabled"):
        return {"result_ok": False, "mode": "disabled", "action": "skip", "inner_thought": ""}
    state = http_json("GET", BRIDGE_URL + "/state")
    if state.get("autonomy_paused"):
        return {"result_ok": False, "mode": "paused", "action": "skip", "inner_thought": ""}
    if cfg.get("provider") == "persona":
        with (DATA_DIR / ".life.lock").open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return {"result_ok": False, "mode": "busy", "action": "skip", "inner_thought": ""}
            entry = publish_life_plan(cfg, state, automatic)
            if entry["result_ok"]:
                append_journal(entry)
                today = datetime.date.today().isoformat()
                if not (DATA_DIR / "snapshots" / f"{today}.json").exists():
                    http_json("POST", BRIDGE_URL + "/save_snapshot", {})
            return entry
    recent_journal = read_recent_journal(6)

    decision = None
    mode = "llm"
    try:
        decision = decide_with_llm(cfg, state, recent_journal)
    except (ValueError, TypeError, OSError, LookupError, http.client.HTTPException) as e:
        print(
            f"[LifeEngine] LLM call failed, falling back to local heuristic: {e}", file=sys.stderr
        )

    if decision is None:
        decision = decide_heuristic_fallback(state)
        mode = "local_heuristic"

    exec_res = execute_decision(decision)

    now = datetime.datetime.now()
    journal_entry = {
        "timestamp": now.isoformat(timespec="seconds"),
        "mode": mode,
        "inner_thought": decision.get("inner_thought", ""),
        "action": decision.get("action", "do_nothing"),
        "params": decision.get("params", {}),
        "diary_note": decision.get("diary_note", ""),
        "result_ok": bool(exec_res.get("ok", False)),
    }
    append_journal(journal_entry)

    # Auto-save one daily snapshot if today's snapshot does not exist yet
    today_snap = DATA_DIR / "snapshots" / f"{now.strftime('%Y-%m-%d')}.json"
    if not today_snap.exists():
        try:
            http_json("POST", BRIDGE_URL + "/save_snapshot", {})
        except (OSError, ValueError, http.client.HTTPException) as exc:
            print(f"Snapshot skipped: {type(exc).__name__}", file=sys.stderr)

    return journal_entry


def main() -> None:
    parser = argparse.ArgumentParser(description="矿泉水的家 · 独立生命心跳引擎")
    parser.add_argument("--automatic", action="store_true")
    parser.add_argument("--once", action="store_true", help="立即执行一次自主思考与行动")
    parser.add_argument(
        "--interval",
        type=int,
        default=0,
        help="常驻心跳间隔（秒），默认读取 data/brain_config.json",
    )
    args = parser.parse_args()

    if args.once:
        entry = run_once(args.automatic)
        print(json.dumps(entry, ensure_ascii=False, indent=2))
        return

    cfg = load_json(BRAIN_CONFIG_PATH, {})
    interval = args.interval or int(cfg.get("heartbeat_interval_seconds", 300))
    print(f"[LifeEngine] Started autonomous heartbeat every {interval}s -> {BRIDGE_URL}")
    while True:
        try:
            entry = run_once(True)
            print(
                f"[{entry.get('timestamp', '-')}] ({entry['mode']}) {entry['action']} -> {entry['inner_thought']}"
            )
        except (ValueError, TypeError, OSError, LookupError, http.client.HTTPException) as e:
            print(f"[LifeEngine] Tick skipped (room not reachable?): {e}", file=sys.stderr)
        time.sleep(max(interval, 15))


if __name__ == "__main__":
    main()
