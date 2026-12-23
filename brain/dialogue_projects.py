#!/usr/bin/env python3
"""
《矿泉水的家》双向对话与长期项目编译器 (Dialogue & Long-Term Project Compiler)

职责：
  1. 维护主人与矿泉水的双向消息流（data/dialogue_inbox.jsonl）与主人状态（data/owner_presence.json）。
  2. 由真实模型结合上下文、既有记忆与现有项目理解闲聊、偏好、建议、明确委托与授权边界：
     - 闲聊不自动变成任务；
     - 明确委托或持续演化的想法可编译为持久化长期项目档案（data/projects/<id>.json + registry.json）
       并在 Mac 工作区创建独立项目目录（workspace/projects/<id>/）；
     - 多轮澄清只问真正影响方向的未知点，主人未回复时保留 open_questions，绝不把沉默当授权；
     - 支持主人改口、补充、授权自主设计、暂停、恢复或取消，全部追加到项目修订历史。
  3. 严禁关键词直映行为、固定台词或固定追问轮数；测试目录与正式存档严格隔离。
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import re
import time
import uuid
from pathlib import Path

import mac_workspace
from funnel_report import creation_facts, classify_provenance
import visitor_agency
from home_storage import atomic_write_json, recent_jsonl
from studio import primary

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"

VALID_ORIGINS = ("owner_commission", "shared_goal", "self_wish", "derived_project")
VALID_STATUSES = ("clarifying", "active", "paused", "completed", "cancelled")
VALID_PRESENCE = ("available", "busy", "dnd", "work", "study", "rest", "bedtime")


def _now_iso() -> str:
    return datetime.datetime.now().isoformat(timespec="seconds")


def _make_id(prefix: str, seed: str) -> str:
    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    h = hashlib.sha256(f"{ts}:{seed}".encode("utf-8")).hexdigest()[:6]
    return f"{prefix}_{ts}_{h}"


def _read_jsonl(path: Path, limit: int = 20) -> list[dict]:
    return recent_jsonl(path, limit, valid_only=True)


def _append_jsonl(path: Path, item: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(item, ensure_ascii=False) + "\n")


def get_owner_presence(data_dir: Path | None = None) -> dict:
    base = data_dir or DATA_DIR
    p = base / "owner_presence.json"
    if p.exists():
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(d, dict) and d.get("mode") in VALID_PRESENCE:
                return {"mode": d["mode"], "updated_at": str(d.get("updated_at", ""))[:19]}
        except (OSError, ValueError, RecursionError):
            pass
        return {"mode": "dnd", "updated_at": ""}
    return {"mode": "available", "updated_at": ""}


def set_owner_presence(mode: str, data_dir: Path | None = None) -> dict:
    m = str(mode).strip().lower()
    if m not in VALID_PRESENCE:
        return {"ok": False, "error": f"mode must be one of {VALID_PRESENCE}"}
    base = data_dir or DATA_DIR
    payload = {"mode": m, "updated_at": _now_iso()}
    atomic_write_json(base / "owner_presence.json", payload)
    return {"ok": True, "owner_presence": payload}


def list_dialogue(limit: int = 12, data_dir: Path | None = None) -> list[dict]:
    base = data_dir or DATA_DIR
    messages = _read_jsonl(base / "dialogue_inbox.jsonl", limit=limit)
    for msg in messages:
        mid = msg.get("message_id", "")
        if msg.get("chat_delivery") != "processing" or not re.fullmatch(r"owner_[a-z0-9_]+", mid):
            continue
        receipt = base / ".dialogue" / (mid + ".json")
        try:
            if receipt.is_symlink() or receipt.parent.is_symlink():
                continue
            status = json.loads(receipt.read_text())["status"]
        except (OSError, ValueError, TypeError, KeyError):
            if time.time() - msg.get("submitted_unix", 0) > 120:
                msg["chat_delivery"] = "unconfirmed"
            continue
        msg["chat_delivery"] = status
        msg["read_by_ai"] = status in ("replied", "silent", "project_failed", "reply_failed")
    return messages


def _summary(detail: dict) -> dict:
    summary = {k: detail.get(k, "") for k in ("project_id", "title", "origin", "status",
               "workspace_dir", "linked_goal_id", "next_step", "updated_at")}
    summary.update(linked_wish_ids=(detail.get("linked_wish_ids") or [])[:8],
                   sub_goals_count=len(detail.get("sub_goals") or []),
                   open_questions_count=len(detail.get("open_questions") or []),
                   linked_artifacts=(detail.get("linked_artifacts") or [])[-10:],
                   public_shareable=detail.get("public_shareable") is True)
    return summary


def list_projects(data_dir: Path | None = None, include_closed: bool = False) -> list[dict]:
    base = data_dir or DATA_DIR
    reg_path = base / "projects" / "registry.json"
    try:
        index = json.loads(reg_path.read_text(encoding="utf-8")).get("projects") or []
    except (OSError, ValueError, AttributeError):
        index = []
    # Details are committed before the index. Recover entries interrupted between
    # the two writes without changing files during planning or reviving stale IDs.
    registered = {r["project_id"]: r for r in index if isinstance(r, dict)
                  and isinstance(r.get("project_id"), str)}
    items = []
    for path in sorted(reg_path.parent.glob("*.json")):
        if path == reg_path or path.is_symlink():
            continue
        detail = load_project(path.stem, base)
        if not isinstance(detail, dict) or detail.get("project_id") != path.stem:
            continue
        summary = _summary(detail)
        old = registered.get(path.stem)
        summary["index_state"] = ("missing" if old is None else
                                   "stale" if any(old.get(k) != v for k, v in summary.items()) else "current")
        items.append(summary)
    # Keep unresolved index entries visible for repair, never resume them automatically.
    loaded = {row["project_id"] for row in items}
    if include_closed:
        items.extend(dict(row, index_state="missing_detail") for key, row in registered.items()
                     if key not in loaded)
    items.sort(key=lambda row: str(row.get("updated_at") or ""), reverse=True)
    if include_closed:
        return items
    return [p for p in items if p.get("status") not in ("completed", "cancelled")]


def _current_locations(project, base):
    import world_graph
    locations = list(project.get("work_locations") or [])
    history = list(project.get("room_location_history") or [])
    other = [v for v in locations if v.get("kind") not in ("room", "room_item")]
    for loc in locations:
        if loc.get("kind") in ("room", "room_item") and loc not in history:
            history.append(loc)
    if not history:
        return
    project["room_location_history"] = history[-48:]
    project["work_locations"] = other
    try:
        inventory = world_graph.room_inventory(base)
    except (OSError, KeyError, ValueError, TypeError, AttributeError):
        project["room_locations_state"] = "unavailable"
        return
    present = {}
    project.pop("room_locations_state", None)
    for loc in project["room_location_history"]:
        rid = loc.get("room_id")
        if rid not in inventory:
            continue
        if loc.get("kind") == "room_item" and (not loc.get("sha256")
                or inventory[rid].get(loc.get("id")) != loc["sha256"]):
            continue
        present[loc.get("kind"), rid, loc.get("id")] = loc
    project["work_locations"] = (other + list(present.values()))[-12:]


def load_project(project_id: str, data_dir: Path | None = None) -> dict:
    base = data_dir or DATA_DIR
    safe_id = re.sub(r"[^a-zA-Z0-9_-]", "_", project_id).strip("_")
    if not safe_id:
        return {}
    p = base / "projects" / f"{safe_id}.json"
    if not p.exists():
        return {}
    try:
        project = json.loads(p.read_text(encoding="utf-8"))
        _current_locations(project, base)
        return project
    except (OSError, ValueError, TypeError, AttributeError, KeyError):
        return {}


def _normalize_sub_goals(existing: list, dossier: dict, now: str) -> list[dict]:
    by_id: dict[str, dict] = {}
    for sg in existing or []:
        if isinstance(sg, dict) and sg.get("sub_goal_id"):
            by_id[str(sg["sub_goal_id"])] = dict(sg)
    if isinstance(dossier.get("sub_goals"), list):
        by_id = {}
        for idx, sg in enumerate(dossier["sub_goals"]):
            if not isinstance(sg, dict):
                continue
            sgid = re.sub(r"[^a-z0-9_]", "_", str(sg.get("sub_goal_id") or f"sg_{idx+1}").lower()).strip("_") or f"sg_{idx+1}"
            st = str(sg.get("status", "open")).strip()
            if st not in ("open", "in_progress", "done", "dropped"):
                st = "open"
            by_id[sgid] = {
                "sub_goal_id": sgid,
                "title": str(sg.get("title", sgid)).strip()[:120],
                "status": st,
                "note": str(sg.get("note", "")).strip()[:160],
                "updated_at": str(sg.get("updated_at") or now),
            }
    for sg in (dossier.get("add_sub_goals") or []) + (dossier.get("update_sub_goals") or []):
        if not isinstance(sg, dict):
            continue
        raw_sgid = str(sg.get("sub_goal_id") or "").strip()
        sgid = re.sub(r"[^a-z0-9_]", "_", raw_sgid.lower()).strip("_") or f"sg_{len(by_id)+1}"
        prev = by_id.get(sgid, {})
        st = str(sg.get("status") or prev.get("status") or "open").strip()
        if st not in ("open", "in_progress", "done", "dropped"):
            st = "open"
        by_id[sgid] = {
            "sub_goal_id": sgid,
            "title": str(sg.get("title") or prev.get("title") or sgid).strip()[:120],
            "status": st,
            "note": str(sg.get("note") if "note" in sg else prev.get("note", "")).strip()[:160],
            "updated_at": now,
        }
    for rm in (dossier.get("remove_sub_goal_ids") or []):
        by_id.pop(str(rm).strip(), None)
    return list(by_id.values())[-12:]


def save_project(
    dossier: dict,
    data_dir: Path | None = None,
    workspace_root: Path | None = None,
    *,
    _execution: bool = False,
    _reference_receipt: dict | None = None,
) -> dict:
    # A plan may describe hoped-for results. Only a tool receipt sets these fields.
    if not _execution:
        dossier = {k: v for k, v in dossier.items() if k not in
                   ("last_verified_version", "last_failure", "add_versions", "work_locations", "release_history", "continuity")}
    base = data_dir or DATA_DIR
    is_isolated = data_dir is not None and data_dir.resolve() != DATA_DIR.resolve()
    ws_root = workspace_root or ((base / "mac_ws") if is_isolated else mac_workspace.DEFAULT_WORKSPACE_ROOT)
    mac_workspace.ensure_workspace(ws_root)

    raw_id = str(dossier.get("project_id", "")).strip()
    pid = re.sub(r"[^a-z0-9_]", "_", raw_id.lower()).strip("_") or _make_id("proj", str(dossier.get("title", "item")))
    now = _now_iso()
    existing = load_project(pid, base)
    if pid == "registry" or ((base / "projects" / f"{pid}.json").exists()
                             and (not isinstance(existing, dict) or existing.get("project_id") != pid)):
        raise ValueError("project_detail_missing_or_invalid")

    origin = str(dossier.get("origin") or existing.get("origin") or "self_wish").strip()
    if origin not in VALID_ORIGINS:
        origin = "self_wish"
    status = str(dossier.get("status") or existing.get("status") or "active").strip()
    if status not in VALID_STATUSES:
        status = "active"

    rel_ws_dir = f"projects/{pid}"
    (ws_root / "workspace" / rel_ws_dir).mkdir(parents=True, exist_ok=True)

    merged = {
        "project_id": pid,
        "title": str(dossier.get("title") or existing.get("title") or pid).strip(),
        "origin": origin,
        "suggestion_source": str(dossier.get("suggestion_source") or existing.get("suggestion_source") or ("owner_suggestion" if origin == "owner_commission" else "self_spontaneous")).strip(),
        "status": status,
        "owner_intent": str(dossier.get("owner_intent") if "owner_intent" in dossier else existing.get("owner_intent", "")).strip(),
        "ai_understanding": str(dossier.get("ai_understanding") if "ai_understanding" in dossier else existing.get("ai_understanding", "")).strip(),
        "constraints": list(dossier["constraints"]) if "constraints" in dossier else list(existing.get("constraints", [])),
        "authorization_boundary": str(
            dossier.get("authorization_boundary")
            if "authorization_boundary" in dossier
            else existing.get("authorization_boundary", "仅限本机工作区与小屋内可撤销改造；对外发布、消费、扩权需主人明确授权；未回复不视为授权")
        ).strip(),
        "acceptance_criteria": list(dossier["acceptance_criteria"]) if "acceptance_criteria" in dossier else list(existing.get("acceptance_criteria", [])),
        "open_questions": list(dossier["open_questions"]) if "open_questions" in dossier else list(existing.get("open_questions", [])),
        "unresolved_issues": list(dossier["unresolved_issues"]) if "unresolved_issues" in dossier else list(existing.get("unresolved_issues", [])),
        "plan": str(dossier.get("plan") if "plan" in dossier else existing.get("plan", "")).strip(),
        "next_step": str(dossier.get("next_step") if "next_step" in dossier else existing.get("next_step", "")).strip(),
        "workspace_dir": rel_ws_dir,
        "linked_goal_id": str(dossier.get("linked_goal_id") or existing.get("linked_goal_id") or f"goal_{pid}"),
        "linked_wish_ids": list(dict.fromkeys(list(existing.get("linked_wish_ids", [])) + list(dossier.get("link_wish_ids", [])) + list(dossier.get("linked_wish_ids", [])))),
        "linked_experience_ids": list(dict.fromkeys(list(existing.get("linked_experience_ids", [])) + list(dossier.get("link_experience_ids", [])) + list(dossier.get("linked_experience_ids", []))))[-20:],
        "sub_goals": _normalize_sub_goals(existing.get("sub_goals", []), dossier, now),
        "linked_decisions": list(dict.fromkeys(list(existing.get("linked_decisions", [])) + list(dossier.get("linked_decisions", [])))),
        "linked_files": list(dict.fromkeys(list(existing.get("linked_files", [])) + list(dossier.get("linked_files", [])))),
        "linked_tools": list(dict.fromkeys(list(existing.get("linked_tools", [])) + list(dossier.get("linked_tools", [])))),
        "last_verified_version": dict(dossier["last_verified_version"]) if isinstance(dossier.get("last_verified_version"), dict) else dict(existing.get("last_verified_version") or {}),
        "last_failure": dict(dossier["last_failure"]) if isinstance(dossier.get("last_failure"), dict) else dict(existing.get("last_failure") or {}),
        "version_history": (list(existing.get("version_history", [])) + list(dossier.get("add_versions", [])))[-12:],
        "room_location_history": list(existing.get("room_location_history") or []),
        "work_locations": list(dossier.get("work_locations", existing.get("work_locations", []))),
        "reference_history": (list(existing.get("reference_history") or []) +
                              ([_reference_receipt] if _reference_receipt and any(
                                  _reference_receipt.get(k) for k in ("event_ids", "suggestion_id", "reference_ids"))
                               else []))[-12:],
        "continuity": list(dossier.get("continuity", existing.get("continuity", [])))[-24:],
        "release_history": list(dossier.get("release_history", existing.get("release_history", [])))[-10:],
        "learnings": list(existing.get("learnings", [])) + list(dossier.get("add_learnings", [])),
        "errors": list(existing.get("errors", [])) + list(dossier.get("add_errors", [])),
        "artifacts": list(dict.fromkeys(list(existing.get("artifacts", [])) + list(dossier.get("artifacts", [])))),
        "linked_artifacts": list(existing.get("linked_artifacts", [])),
        "public_shareable": (dossier["public_shareable"] is True) if "public_shareable" in dossier else (existing.get("public_shareable") is True),
        "created_at": existing.get("created_at", now),
        "updated_at": now,
        "history": list(existing.get("history", [])),
    }
    if dossier.get("unlink_wish_ids"):
        rm_w = {str(x) for x in dossier["unlink_wish_ids"]}
        merged["linked_wish_ids"] = [w for w in merged["linked_wish_ids"] if w not in rm_w]
    if dossier.get("add_issues"):
        for iss in dossier["add_issues"]:
            s = str(iss).strip()
            if s and s not in merged["unresolved_issues"]:
                merged["unresolved_issues"].append(s)
    if dossier.get("resolve_issues"):
        res_set = {str(x).strip() for x in dossier["resolve_issues"]}
        merged["unresolved_issues"] = [i for i in merged["unresolved_issues"] if i not in res_set]
    # Explicit model-confirmed artifact linking / unlinking (never auto-guessed by topic similarity!)
    linked_map = {
        (str(a.get("kind", "")), str(a.get("id", ""))): dict(a)
        for a in merged["linked_artifacts"]
        if isinstance(a, dict) and a.get("kind") and a.get("id")
    }
    for item in (dossier.get("link_artifacts") or []):
        if isinstance(item, dict) and item.get("kind") and item.get("id"):
            key = (str(item["kind"]).strip(), str(item["id"]).strip())
            linked_map[key] = {
                "kind": key[0],
                "id": key[1],
                "note": str(item.get("note", "")).strip(),
                "linked_at": now,
                "confirmed_by": "kuangquanshui",
            }
    for item in (dossier.get("unlink_artifacts") or []):
        if isinstance(item, dict) and item.get("kind") and item.get("id"):
            linked_map.pop((str(item["kind"]).strip(), str(item["id"]).strip()), None)
    merged["linked_artifacts"] = list(linked_map.values())

    change_note = str(dossier.get("change_note", "")).strip()
    if change_note or not existing:
        merged["history"].append({
            "timestamp": now,
            "status": status,
            "note": change_note or f"项目建立（origin={origin}）",
        })
        merged["history"] = merged["history"][-25:]

    proj_dir = base / "projects"
    proj_dir.mkdir(parents=True, exist_ok=True)
    atomic_write_json(proj_dir / f"{pid}.json", merged)

    # Update registry index
    reg_path = proj_dir / "registry.json"
    entries = list_projects(base, include_closed=True)
    for entry in entries:
        entry.pop("index_state", None)
    atomic_write_json(reg_path, {"projects": entries})
    return merged


def record_project_execution_receipt(
    *,
    explicit_project_id: str = "",
    goal_id: str = "",
    record: dict,
    data_dir: Path | None = None,
    workspace_root: Path | None = None,
) -> dict:
    """Updates an existing project's execution continuity ONLY when `explicit_project_id`
    or `goal_id == project.linked_goal_id` matches an existing registered project.
    NEVER auto-assigns by filename/topic, and NEVER fabricates completion or changes status!"""
    base = data_dir or DATA_DIR
    target_pid = ""
    if explicit_project_id:
        if load_project(explicit_project_id, base):
            target_pid = explicit_project_id
    elif goal_id:
        matches = [p for p in list_projects(base, include_closed=False)
                   if str(p.get("linked_goal_id", "")) == str(goal_id)]
        if len(matches) > 1:
            return {"updated": False, "reason": "ambiguous_goal"}
        if matches:
            target_pid = str(matches[0].get("project_id", ""))
    if not target_pid:
        return {"updated": False, "reason": "no_explicit_project_match"}

    proj = load_project(target_pid, base)
    if not proj:
        return {"updated": False, "reason": "project_not_found"}

    action = str(record.get("action", ""))
    if action in ("read_workspace", "do_nothing", "keep_current", "rest", "daily_activity",
                  "respond_owner", "chat_owner", "qq_check_messages", "qq_send_owner"):
        return {"updated": False, "reason": "no_project_change"}
    exec_st = str(record.get("execution_status", ""))
    ok = bool(record.get("ok", False))
    dec_id = str(record.get("decision_id", ""))
    sha = str(record.get("source_sha256", ""))
    work_id = str(record.get("work_id", ""))
    outcome = record.get("outcome") if isinstance(record.get("outcome"), dict) else {}
    now = _now_iso()

    if not dec_id or dec_id in proj.get("linked_decisions", []):
        return {"updated": False, "reason": "missing_or_duplicate_decision"}
    facts = creation_facts(record)
    source = "isolated" if record.get("isolated") else classify_provenance(record.get("trigger_source"))
    writer = ""
    # Resolve a run-only receipt from this project's recorded writes. Keep raw history intact.
    if (action == "code_workspace" and (outcome.get("write") or {}).get("skipped")
            and outcome.get("run_script_rel_path") and source != "unknown"):
        path = outcome["run_script_rel_path"]
        prior = next((v for v in reversed(proj.get("version_history") or [])
                      if v.get("written") and v.get("path") == path), {})
        if (prior.get("decision_id") and prior.get("source") == source and prior.get("goal_id", "") == goal_id
                and prior.get("sha256") == outcome.get("run_script_sha256") == sha and sha):
            combined = dict(outcome, written_rel_path=path, written_sha256=sha,
                            write=dict(ok=True, source_sha256=sha, path=path))
            joined = creation_facts(dict(record, outcome=combined))
            if joined["executed"]:
                writer = prior["decision_id"]
                facts.update(executed=True, passed=joined["passed"], verified=joined["verified"])
    installed = facts["install"]
    preview = facts["preview"]
    if installed:
        sha = installed[2]
    elif facts["previewed"]:
        sha = preview["source_sha256"]
    elif facts["passed"]:
        sha = outcome.get("written_sha256") or outcome["run_script_sha256"]

    patch: dict = {
        "project_id": target_pid,
        "linked_decisions": [dec_id] if dec_id else [],
    }

    # No text from chats or the web, no inferred motivation. Keep a bounded index of actual references.
    refs = record.get("references") or {}
    run = outcome.get("run") or {}
    entry = {
        "decision_id": dec_id, "at": now, "action": action, "status": exec_st,
        "operation_id": outcome.get("operation_id"), "version": sha,
        "event_ids": [f["event_id"] for f in refs.get("cited_facts", []) if f.get("event_id")][:8],
        "reference_ids": [f["decision_id"] for f in refs.get("web_reads", []) if f.get("decision_id")][:4],
        "suggestion_id": refs.get("suggestion_id"), "test_digest": outcome.get("test_digest"),
        "script": run.get("script_rel_path"), "command": run.get("run_argv"),
        "goal_id": goal_id, "check_passed": facts["passed"], "write_decision_id": writer,
    }
    if outcome.get("tool_card"):
        entry.pop("script")
        entry.pop("command")
        entry["tool_id"] = work_id
        entry["result_checked"] = bool(ok and outcome.get("checked"))
    elif action == "code_workspace" and entry["script"] and entry["command"]:
        import hashlib
        entry["command"] = hashlib.sha256(json.dumps(
            [entry["command"], (outcome.get("test_run") or {}).get("run_argv")]).encode()).hexdigest()
    else:
        entry.pop("command")
    history = list(proj.get("continuity") or [])
    if entry["check_passed"] and entry["test_digest"]:
        for old in reversed(history):
            if (old.get("status") == "executed_failed" and old.get("version")
                    and old["version"] != sha and all(entry.get(k) and entry[k] == old.get(k)
                    for k in ("script", "command", "test_digest")) and old.get("goal_id") == goal_id):
                entry["rechecked_decision"] = old["decision_id"]
                break
    patch["continuity"] = history + [{k: v for k, v in entry.items() if v}]

    # Retain receipt identifiers even when a later tool call pushes them out of short-term context.
    pending_sync = (action == "world_expand" and outcome.get("op") == "deploy_expansion"
                    and outcome.get("disk_state") == "written" and outcome.get("sync_state") == "pending_sync")
    if (ok or pending_sync) and (outcome.get("expansion_sha256") or outcome.get("undo_id")
               or outcome.get("rollback_snapshot_id") or facts["previewed"]
               or exec_st == "world_rolled_back"):
        event = {"decision_id": dec_id, "status": exec_st, "id": work_id}
        for key in ("expansion_sha256", "undo_id", "rollback_snapshot_id", "world_version"):
            if outcome.get(key):
                event[key] = outcome[key]
        if facts["previewed"]:
            event.update(preview_id=preview["preview_id"], source_sha256=sha)
        patch["release_history"] = list(proj.get("release_history") or []) + [event]

    # Record reused or newly saved tools
    tools: list[str] = []
    for rt in ((outcome.get("reused_tools") or []) if ok and not outcome.get("run_target_mismatch") else []):
        if isinstance(rt, dict) and rt.get("id"):
            tools.append(str(rt["id"]))
    if facts["saved_sha"]:
        tools.append(work_id)
    if tools:
        patch["linked_tools"] = tools

    # Record verified version ONLY on verified receipts, and always track bounded version_history for explicit steps
    ver_entry = {
        "confirmed_run": bool(facts["passed"]),
        "written": bool(facts["written"] and outcome.get("written_sha256")),
        "source": source, "goal_id": goal_id, "write_decision_id": writer,
        "timestamp": now,
        "decision_id": dec_id,
        "action": action,
        "execution_status": exec_st,
        "ok": ok,
        "work_id": work_id,
        "sha256": sha,
        "path": str(outcome.get("written_rel_path") or outcome.get("run_script_rel_path") or outcome.get("draft_path") or ""),
    }
    if facts["verified"] or facts["written"] or (action == "write_scene_code" and sha):
        patch["add_versions"] = [{k: v for k, v in ver_entry.items() if v not in ("", None)}]

    if facts["verified"]:
        ver_info = {
            "action": action,
            "execution_status": exec_st,
            "decision_id": dec_id,
            "verified_at": now,
            "work_id": work_id,
            "sha256": sha,
            "path": str(outcome.get("written_rel_path") or outcome.get("run_script_rel_path") or ""),
            "room_id": installed[0] if installed else str(outcome.get("room_id") or ""),
            "world_version": outcome.get("world_version") if facts["expanded"] else None,
        }
        patch["last_verified_version"] = {k: v for k, v in ver_info.items() if v}
    elif not ok and exec_st and exec_st not in ("no_op_respected", "kept_current", "skipped"):
        raw_err = str(outcome.get("error") or (outcome.get("run") or {}).get("stderr") or exec_st).strip()
        err_msg = raw_err[-220:] if len(raw_err) > 220 else raw_err
        patch["last_failure"] = {
            "action": action,
            "execution_status": exec_st,
            "error": err_msg,
            "decision_id": dec_id,
            "timestamp": now,
            "work_id": work_id,
            "sha256": sha,
        }
        patch["add_errors"] = [f"[{now}] {action} ({exec_st}): {err_msg}"]

    # Track explicit work locations (workspace file, scene draft, preview, room item, expanded room) without auto-guessing!
    locs = list(proj.get("work_locations", []))
    new_loc = None
    write = outcome.get("write") or {}
    if action == "code_workspace" and outcome.get("written_rel_path") and write.get("ok") and sha == write.get("source_sha256") and sha:
        new_loc = {"kind": "workspace_file", "path": str(outcome["written_rel_path"]), "sha256": sha}
    elif action == "write_scene_code" and outcome.get("draft_id"):
        new_loc = {"kind": "scene_draft", "id": str(outcome["draft_id"]), "sha256": sha}
    elif facts["previewed"]:
        new_loc = {"kind": "preview", "id": preview["preview_id"], "sha256": sha}
    elif installed:
        new_loc = {"kind": "room_item", "id": installed[1], "room_id": installed[0],
                   "sha256": sha, "live_verified": True}
    elif action in ("install_project", "workspace_to_room", "deploy_preview") and ok and work_id:
        inst = outcome.get("install") or (outcome.get("deploy") or {}).get("install") or {}
        if (inst.get("live_readback") or {}).get("disk_verified") and inst.get("source_sha256"):
            new_loc = {"kind": "room_item", "id": work_id, "room_id": inst.get("room_id"),
                       "sha256": inst["source_sha256"], "live_verified": False}
    elif facts["expanded"]:
        new_loc = {"kind": "room", "room_id": str(outcome["room_id"])}
    if new_loc:
        key_fn = lambda x: (x.get("kind"), x.get("path", ""), x.get("id", ""), x.get("room_id", ""))
        locs = [x for x in locs if key_fn(x) != key_fn(new_loc)]
        locs.append(new_loc)
        patch["work_locations"] = locs[-12:]

    saved = save_project(patch, data_dir=base, workspace_root=workspace_root, _execution=True)
    return {"updated": True, "project_id": target_pid, "updated_at": saved.get("updated_at", "")}


def send_ai_message(
    text: str,
    kind: str = "chat",
    project_id: str = "",
    decision_id: str = "",
    respect_presence: bool = True,
    data_dir: Path | None = None,
    *,
    reply_to_message_id: str = "",
) -> dict:
    """Allows Kuangquanshui to proactively message the owner while strictly respecting busy/dnd."""
    base = data_dir or DATA_DIR
    msg_text = str(text).strip()
    if not msg_text:
        return {"ok": False, "execution_status": "empty_message", "error": "Message text cannot be empty"}
    presence = get_owner_presence(base)
    if respect_presence and presence.get("mode") != "available":
        return {
            "ok": False,
            "deferred": True,
            "execution_status": f"deferred_owner_{presence.get('mode')}",
            "owner_presence": presence,
            "error": f"Owner is currently {presence.get('mode')}; message deferred.",
        }
    entry = {
        "message_id": _make_id("msg", msg_text),
        "timestamp": _now_iso(),
        "sender": "kuangquanshui",
        "kind": kind if kind in ("chat", "question", "progress_share", "reply") else "chat",
        "text": msg_text[:600],
        "project_id": project_id,
        "decision_id": decision_id,
        "read_by_ai": True,
        "read_by_owner": False,
    }
    if reply_to_message_id:
        entry["reply_to_message_id"] = reply_to_message_id
        entry["isolated"] = base.resolve() != DATA_DIR.resolve()
    _append_jsonl(base / "dialogue_inbox.jsonl", entry)
    return {"ok": True, "execution_status": "sent", "message": entry}


COMPILER_SYSTEM_PROMPT = (
    "你是住在 Mac 桌面 3D 体素小屋里的矿泉水。主人刚刚给你发了一条消息。\n"
    "请结合对话历史、已有长期项目档案、当前房间状态和记忆，自主理解这条消息属于：\n"
    "- casual_chat（纯闲聊/打招呼/吐槽，不应自动立项）\n"
    "- preference（主人的偏好/口味，可记在心里但不必强行立项）\n"
    "- suggestion（建议，你可以接受、暂缓、拒绝或沉默）\n"
    "- owner_commission（主人明确委托或经过多轮对话发展成熟的长期项目）\n"
    "- clarification_reply（回复你之前的澄清问题，补充细节或授权你自行设计）\n"
    "- project_update（主人改口、纠正方向、增加约束或调整目标）\n"
    "- pause_or_cancel（主人要求暂停、恢复或取消某个项目）\n\n"
    "核心原则：\n"
    "1. 闲聊绝不自动变成任务（project_action 必须为 none）。\n"
    "2. 若需要澄清，只问 1-2 个真正影响方向的关键未知点，不问记忆里已知的事，不固定追问轮数。\n"
    "3. 主人未回复或含糊时绝不把沉默当授权，把不确定的边界放进 open_questions。\n"
    "4. 你也可以选择沉默（should_reply=false）或简短自然回复。\n"
    "只输出一个合法 JSON 对象（无 markdown 代码块）：\n"
    "{\n"
    '  "classification": "casual_chat|preference|suggestion|owner_commission|clarification_reply|project_update|pause_or_cancel",\n'
    '  "should_reply": true,\n'
    '  "reply_text": "简短自然的中文回复（should_reply=false时留空）",\n'
    '  "project_action": "none|create_project|update_project|pause_project|resume_project|cancel_project",\n'
    '  "project_patch": {\n'
    '    "project_id": "英文小写下划线（新建或已有id）",\n'
    '    "title": "项目名称",\n'
    '    "origin": "owner_commission|shared_goal|self_wish|derived_project",\n'
    '    "status": "clarifying|active|paused|completed|cancelled",\n'
    '    "ai_understanding": "你对主人原意与目标的理解",\n'
    '    "constraints": ["约束1"],\n'
    '    "authorization_boundary": "明确已授权与未授权边界",\n'
    '    "acceptance_criteria": ["完成标准1"],\n'
    '    "open_questions": ["真正影响方向的待确认问题"],\n'
    '    "plan": "初步方案",\n'
    '    "next_step": "接下来可独立推进的一步",\n'
    '    "change_note": "本轮对话带来的变化摘要"\n'
    "  }\n"
    "}"
)


def process_owner_message(
    text: str,
    data_dir: Path | None = None,
    workspace_root: Path | None = None,
    llm_callable=None,
    extra_context: dict | None = None,
) -> dict:
    """Ingests an owner message, compiles dialogue + project updates via real LLM, and persists."""
    base = data_dir or DATA_DIR
    msg_text = str(text).strip()
    if not msg_text:
        return {"ok": False, "error": "Empty owner message"}

    local = not extra_context
    owner_msg = {
        "message_id": _make_id("owner", msg_text) + "_" + uuid.uuid4().hex[:12],
        "timestamp": _now_iso(),
        "sender": "owner",
        "kind": "chat",
        "text": msg_text[:1000],
        "project_id": "",
        "read_by_ai": not local,
        "read_by_owner": True,
        **({"chat_delivery": "processing", "submitted_unix": int(time.time())} if local else {}),
    }
    _append_jsonl(base / "dialogue_inbox.jsonl", owner_msg)

    route = "injected" if llm_callable else "default"

    def finish(status):
        if not local:
            return
        owner_msg["chat_delivery"] = status
        owner_msg["read_by_ai"] = status in ("replied", "silent", "project_failed", "reply_failed")
        folder = base / ".dialogue"
        if folder.is_symlink():
            raise ValueError("invalid_dialogue_directory")
        folder.mkdir(mode=0o700, exist_ok=True)
        atomic_write_json(folder / (owner_msg["message_id"] + ".json"),
                          {"status": status, "route": route, "timestamp": _now_iso()})

    try:
        recent_msgs = list_dialogue(limit=12, data_dir=base)
        active_projects = [load_project(p["project_id"], base) for p in list_projects(base, include_closed=True)[:6]]
        payload = {
            "now": _now_iso(),
            "latest_owner_message": dict(owner_msg),
            "recent_dialogue": recent_msgs,
            "existing_projects": [p for p in active_projects if p],
            "owner_presence": get_owner_presence(base),
            **(extra_context or {}),
        }
        if llm_callable is not None:
            decision = llm_callable(COMPILER_SYSTEM_PROMPT, payload)
        elif local and base.resolve() == DATA_DIR.resolve() and (source := primary.selected(base)):
            route = source["inference_provider"]
            prompt = COMPILER_SYSTEM_PROMPT + (
                "\n日常生活中可自行去工具台编程制作家具、试摆和布置房间。"
                "此处只处理对话与项目，不能替代实际制作，是否回应、接受或行动由你决定。"
            )
            if primary.wait_for_studio(base):
                finish("cooling")
                return {"ok": False, "degraded": True, "owner_message": owner_msg, "error": "cooling"}
            try:
                decision = visitor_agency.call_real_llm(prompt, payload, studio_global=True,
                                                         studio_model=source["inference_model"])
            except visitor_agency.LLMCallError as exc:
                if exc.error_category == "rate_limited" and exc.http_status == 429:
                    until = time.time() + max(360, exc.retry_after_seconds or 0)
                    atomic_write_json(base / ".primary_wait.json", {"until":max(until, primary.chat_deadline(base))})
                raise
            if primary.selected(base) != source:
                raise visitor_agency.LLMCallError("Primary changed", error_category="primary_stale")
        else:
            decision = visitor_agency.call_real_llm(COMPILER_SYSTEM_PROMPT, payload)
        if not isinstance(decision, dict) or not isinstance(decision.get("should_reply"), bool):
            raise ValueError("Invalid reply decision")
        if decision["should_reply"] and (not isinstance(decision.get("reply_text"), str)
                                         or not decision["reply_text"].strip()):
            raise ValueError("Missing reply text")
    except Exception as exc:
        kind = getattr(exc, "error_category", "")
        status = {"timeout": "timeout", "auth_error": "unavailable", "rate_limited": "cooling",
                  "format_error": "invalid", "primary_stale": "unavailable"}.get(kind, "failed")
        if isinstance(exc, ValueError):
            status = "invalid"
        finish(status)
        return {"ok": False, "degraded": True, "owner_message": owner_msg, "error": status}

    classification = str(decision.get("classification", "casual_chat")).strip()
    should_reply = bool(decision.get("should_reply", False))
    reply_text = str(decision.get("reply_text", "")).strip()
    proj_action = str(decision.get("project_action", "none")).strip()
    patch = decision.get("project_patch") if isinstance(decision.get("project_patch"), dict) else {}

    project_result = None
    linked_pid = ""
    # Guardrail: pure casual_chat never creates a project
    if classification == "casual_chat" and proj_action == "create_project":
        proj_action = "none"

    if proj_action in ("create_project", "update_project", "pause_project", "resume_project", "cancel_project"):
        patch_copy = dict(patch)
        if proj_action == "create_project" and not patch_copy.get("owner_intent"):
            patch_copy["owner_intent"] = msg_text
        if proj_action == "pause_project":
            patch_copy["status"] = "paused"
            patch_copy.setdefault("change_note", f"主人暂停：{msg_text[:80]}")
        elif proj_action == "cancel_project":
            patch_copy["status"] = "cancelled"
            patch_copy.setdefault("change_note", f"主人取消：{msg_text[:80]}")
        elif proj_action == "resume_project":
            patch_copy["status"] = "active"
            patch_copy.setdefault("change_note", f"主人恢复：{msg_text[:80]}")
        else:
            patch_copy.setdefault("change_note", f"对话更新：{msg_text[:80]}")
        try:
            project_result = save_project(patch_copy, data_dir=base, workspace_root=workspace_root)
            linked_pid = project_result["project_id"]
        except (ValueError, OSError, KeyError, TypeError, AttributeError):
            finish("project_failed")
            return {"ok": False, "owner_message": owner_msg, "error": "project_failed"}

    ai_msg = None
    if should_reply and reply_text:
        kind = "question" if (project_result and project_result.get("open_questions")) else "reply"
        # A QQ response here is only a draft. Link direct, in-home replies only.
        local_reply = (not extra_context and decision.get("should_reply") is True
                       and isinstance(decision.get("reply_text"), str)
                       and (llm_callable is None or base.resolve() != DATA_DIR.resolve()))
        try:
            ai_res = send_ai_message(
                reply_text,
                kind=kind,
                project_id=linked_pid,
                respect_presence=False,  # Direct reply to an active owner message
                data_dir=base,
                reply_to_message_id=owner_msg["message_id"] if local_reply else "",
            )
            ai_msg = ai_res.get("message")
            if not ai_msg:
                raise ValueError("No reply saved")
        except (OSError, ValueError):
            finish("reply_failed")
            return {"ok": False, "owner_message": owner_msg, "error": "reply_failed"}
    finish("replied" if ai_msg else "silent")

    return {
        "ok": True,
        "degraded": False,
        "classification": classification,
        "project_action": proj_action,
        "owner_message": owner_msg,
        "ai_reply": ai_msg,
        "project": project_result,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="矿泉水的家 · 双向对话与长期项目编译器")
    parser.add_argument("--owner-message", type=str, default="")
    parser.add_argument("--set-presence", type=str, default="")
    parser.add_argument("--data-dir", type=str, default="")
    args = parser.parse_args()
    dd = Path(args.data_dir) if args.data_dir else None
    if args.set_presence:
        print(json.dumps(set_owner_presence(args.set_presence, data_dir=dd), ensure_ascii=False, indent=2))
    elif args.owner_message:
        print(json.dumps(process_owner_message(args.owner_message, data_dir=dd), ensure_ascii=False, indent=2))
    else:
        print(json.dumps({
            "owner_presence": get_owner_presence(dd),
            "messages": list_dialogue(10, dd),
            "projects": list_projects(dd, include_closed=True),
        }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
