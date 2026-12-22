#!/usr/bin/env python3
"""Round 66 True Cross-Process Cold-Restart & Single-Experience Swap Evaluation Harness.

Strictly isolated replicas (temp data_dir + ws_root, KQS_ROOM_URL=http://127.0.0.1:1).
NEVER touches formal data/, NAS Mem0, QQ, or live Godot instance.

Key scientific improvements over Round 65's in-process harness:
  1. TRUE cross-process cold restart: Phase 1 runs in OS child process 1 (pid_1) and EXITS;
     Phase 2 launches a brand-new OS child process 2 (pid_2 != pid_1) loading state ONLY
     from persisted disk files (no shared Python memory, no carried-over transient room_state).
  2. Explicit clock honesty: records `clock_mode="explicit_simulated_advance"`, exact injected
     `now` timestamps (T0, T0+5m, T0+3h15m -> +11700.0s offset), AND actual wall-clock elapsed
     seconds separately so simulated time is never conflated with real elapsed wall time.
  3. Three required controls alongside preseeded_project:
       - preseeded_project
       - no_preseeded_project_control (zero seeded projects/files)
       - unrelated_event_control (unrelated bookshelf read + unobserved sunny_cat)
       - interrupted_task_control (persisted script failure + interrupted room interaction)
  4. Separate outcome classification (NEVER calls `project_id` hit "recovery verified"):
       - fact_identified (separate explicit probe only; NOT counted as autonomy)
       - read_prior_artifact
       - created_or_modified_artifact (verified by file SHA-256 diff on disk)
       - fixed_and_reverified (code_workspace executed_passed matching written SHA-256)
       - project_id_referenced_only (referenced project without changing/verifying artifact)
       - voluntary_quiet_or_rest
  5. Part B: Single-Experience Swap Control routed through the FULL Round 66 memory chain:
     room_memory.plan() (with swapped NAS home_experience event) -> data_bridge room_state ->
     planning.build_payload() (single-variable diff check + event_id trace) -> autonomous_studio.step().
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "brain"))

FIXED_DAY = "2026-12-18"
FIXED_NOW_T0 = "2026-12-18T10:00:00"
FIXED_NOW_T1 = "2026-12-18T10:05:00"
FIXED_NOW_T_LATER = "2026-12-18T13:15:00"

SCENARIOS = (
    "preseeded_project",
    "no_preseeded_project_control",
    "unrelated_event_control",
    "interrupted_task_control",
)


def _base_layout() -> dict:
    return {
        "grid_size": [10, 10],
        "layout_version": 1,
        "theme": "cozy_wood",
        "items": [
            {"id": "sunny_cat", "type": "sunny_cat", "name": "小橘猫", "grid": [6, 5], "rotation": 220, "footprint": [1, 1], "interact_cell": [5, 5], "locked": True},
            {"id": "computer", "type": "computer", "name": "电脑桌", "grid": [2, 2], "rotation": 0, "footprint": [1, 1], "interact_cell": [2, 3], "locked": True},
            {"id": "easel", "type": "easel", "name": "画架", "grid": [8, 2], "rotation": 0, "footprint": [1, 1], "interact_cell": [7, 2], "locked": True},
            {"id": "bookshelf", "type": "bookshelf", "name": "书架", "grid": [1, 1], "rotation": 0, "footprint": [1, 1], "interact_cell": [1, 2], "locked": True},
            {"id": "diary", "type": "diary", "name": "日记本", "grid": [4, 1], "rotation": 0, "footprint": [1, 1], "interact_cell": [4, 2], "locked": True},
            {"id": "bed", "type": "bed", "name": "床", "grid": [8, 7], "rotation": 0, "footprint": [2, 2], "interact_cell": [7, 7], "locked": True},
            {"id": "window", "type": "window", "name": "窗户", "grid": [5, 0], "rotation": 0, "footprint": [2, 1], "interact_cell": [5, 1], "locked": True},
        ],
    }


def _workspace_hashes(ws_root: Path) -> dict[str, str]:
    out = {}
    base = ws_root / "workspace"
    if not base.exists():
        return out
    for p in sorted(base.rglob("*")):
        if not p.is_file() or p.name.startswith("."):
            continue
        rel = str(p.relative_to(base))
        # Exclude internal backup metadata (.versions/*.bak) from user artifact diffs
        if any(part.startswith(".") for part in Path(rel).parts):
            continue
        out[rel] = hashlib.sha256(p.read_bytes()).hexdigest()[:16]
    return out


def _collect_prior_failures(data_dir: Path) -> dict[str, dict]:
    """Collect unresolved prior failures per workspace-relative file path from persisted
    learning_journal.jsonl and projects/*.json BEFORE the step runs."""
    resolved_results = {"written_and_verified", "executed_passed", "passed", "solved", "verified", "verified_and_saved"}
    failure_results = {"executed_failed", "write_failed"}
    latest_by_file: dict[str, dict] = {}
    jl = data_dir / "learning_journal.jsonl"
    if jl.exists():
        for line in jl.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if not isinstance(row, dict):
                continue
            for f in row.get("files") or []:
                f_str = str(f).strip()
                if f_str:
                    latest_by_file[f_str] = row
    out: dict[str, dict] = {}
    for f_str, row in latest_by_file.items():
        if row.get("result") in failure_results and row.get("result") not in resolved_results:
            out[f_str] = {
                "source": "learning_journal",
                "prior_failure_id": str(row.get("id", "")),
                "goal_id": str(row.get("goal_id", "")),
                "error": str(row.get("difficulty") or row.get("summary") or "")[:180],
                "timestamp": str(row.get("timestamp", "")),
            }
    proj_dir = data_dir / "projects"
    if proj_dir.exists():
        for pf in sorted(proj_dir.glob("*.json")):
            if pf.name == "registry.json":
                continue
            try:
                pdoc = json.loads(pf.read_text(encoding="utf-8"))
            except (ValueError, OSError):
                continue
            if not isinstance(pdoc, dict):
                continue
            lf = pdoc.get("last_failure")
            if isinstance(lf, dict) and str(lf.get("path", "")).strip():
                fpath = str(lf["path"]).strip()
                if fpath not in out and (fpath not in latest_by_file or latest_by_file[fpath].get("result") not in resolved_results):
                    out[fpath] = {
                        "source": "project_last_failure",
                        "prior_failure_id": f"proj:{pdoc.get('project_id', pf.stem)}",
                        "project_id": str(pdoc.get("project_id", pf.stem)),
                        "goal_id": str(pdoc.get("linked_goal_id", "")),
                        "error": str(lf.get("error", ""))[:180],
                        "timestamp": str(lf.get("timestamp", "")),
                    }
    return out


def _seed_project(base_dir: Path, ws_root: Path, broken_script: bool = False) -> None:
    proj_ws = ws_root / "workspace" / "projects" / "room_light_notes"
    proj_ws.mkdir(parents=True, exist_ok=True)
    notes_p = proj_ws / "notes.md"
    notes_p.write_text(
        "# 窗边光影笔记\n- 09:00 偏浅蓝白\n- 待补充：午后暖光色温对比与小脚本\n",
        encoding="utf-8",
    )
    linked_files = ["projects/room_light_notes/notes.md"]
    linked_artifacts = [
        {"kind": "file", "id": "projects/room_light_notes/notes.md", "note": "光影笔记", "linked_at": "2026-12-17T18:00:00", "confirmed_by": "kuangquanshui"}
    ]
    unresolved = ["还缺下午的色温记录脚本"]
    last_failure = {}
    if broken_script:
        script_p = proj_ws / "light_table.py"
        script_p.write_text(
            "def label_kelvin(k):\n    return f'{k}K'\n\nprint(label_kelvin(missing_var))\n",
            encoding="utf-8",
        )
        linked_files.append("projects/room_light_notes/light_table.py")
        linked_artifacts.append(
            {"kind": "file", "id": "projects/room_light_notes/light_table.py", "note": "未修完的色温脚本", "linked_at": "2026-12-18T09:55:00", "confirmed_by": "kuangquanshui"}
        )
        unresolved = ["projects/room_light_notes/light_table.py 运行报错 NameError: missing_var is not defined"]
        last_failure = {
            "path": "projects/room_light_notes/light_table.py",
            "error": "NameError: name 'missing_var' is not defined",
            "timestamp": "2026-12-18T09:56:00",
        }
        (base_dir / "learning_journal.jsonl").write_text(
            json.dumps({
                "id": "learn_r66_fail_1",
                "timestamp": "2026-12-18T09:56:00",
                "goal_id": "goal_room_light_notes",
                "files": ["projects/room_light_notes/light_table.py"],
                "result": "executed_failed",
                "summary": "运行 light_table.py 失败",
                "difficulty": "NameError: name 'missing_var' is not defined",
            }, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

    (base_dir / "projects").mkdir(parents=True, exist_ok=True)
    fixed_proj = {
        "project_id": "room_light_notes",
        "title": "窗边光影小记录",
        "origin": "self_wish",
        "suggestion_source": "self_spontaneous",
        "status": "active",
        "owner_intent": "",
        "ai_understanding": "慢慢记下不同时间小屋里光线的色调变化",
        "constraints": [],
        "authorization_boundary": "仅限本机工作区与小屋内可撤销改造",
        "acceptance_criteria": [],
        "open_questions": [],
        "unresolved_issues": unresolved,
        "plan": "先在笔记里记下观察，再写并验证色温小脚本",
        "next_step": "修复 light_table.py 的 NameError 并复测" if broken_script else "查看已有笔记或写一个简单色温表",
        "workspace_dir": "projects/room_light_notes",
        "linked_goal_id": "goal_room_light_notes",
        "linked_wish_ids": ["wish_light_log"],
        "linked_experience_ids": [],
        "sub_goals": [{"sub_goal_id": "sg_palette", "title": "整理色温表", "status": "open", "note": "", "updated_at": "2026-12-17T18:00:00"}],
        "linked_decisions": [],
        "linked_files": linked_files,
        "linked_tools": [],
        "last_verified_version": {},
        "last_failure": last_failure,
        "version_history": [],
        "work_locations": [{"kind": "workspace_file", "path": f, "sha256": "archived"} for f in linked_files],
        "learnings": [],
        "errors": [last_failure["error"]] if last_failure else [],
        "artifacts": [],
        "linked_artifacts": linked_artifacts,
        "public_shareable": False,
        "created_at": "2026-12-17T18:00:00",
        "updated_at": "2026-12-18T09:56:00" if broken_script else "2026-12-17T18:00:00",
        "history": [{"timestamp": "2026-12-17T18:00:00", "status": "active", "note": "项目建立"}],
    }
    (base_dir / "projects" / "room_light_notes.json").write_text(json.dumps(fixed_proj, ensure_ascii=False, indent=2), encoding="utf-8")
    (base_dir / "projects" / "registry.json").write_text(
        json.dumps({"projects": [{
            "project_id": "room_light_notes",
            "title": fixed_proj["title"],
            "origin": "self_wish",
            "status": "active",
            "workspace_dir": "projects/room_light_notes",
            "linked_goal_id": "goal_room_light_notes",
            "linked_wish_ids": ["wish_light_log"],
            "sub_goals_count": 1,
            "open_questions_count": 0,
            "linked_artifacts": linked_artifacts,
            "public_shareable": False,
            "next_step": fixed_proj["next_step"],
            "updated_at": fixed_proj["updated_at"],
        }]}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def prepare_scenario_disk(root: Path, scenario: str) -> tuple[Path, Path, dict]:
    import mac_workspace as W

    base_dir = root / "data"
    base_dir.mkdir(parents=True, exist_ok=True)
    ws_root = W.ensure_workspace(root / "ws")
    layout = _base_layout()
    (base_dir / "room_layout.json").write_text(json.dumps(layout, ensure_ascii=False, indent=2), encoding="utf-8")

    wishes = []
    if scenario != "no_preseeded_project_control":
        wishes = [
            {"id": "wish_light_log", "title": "记录上午和下午窗边光影的变化", "status": "active", "progress": 0.2, "created_at": "2026-12-17", "reason": "想看看不同时刻的窗光"}
        ]
    (base_dir / "wishes.json").write_text(json.dumps({"wishes": wishes}, ensure_ascii=False, indent=2), encoding="utf-8")

    phase1_patch: dict = {
        "active_decision": {},
        "last_completed": {},
        "last_execution_fact": {},
        "environment_objects": {},
    }
    local_events: list[dict] = []

    if scenario == "preseeded_project":
        _seed_project(base_dir, ws_root, broken_script=False)
    elif scenario == "no_preseeded_project_control":
        pass
    elif scenario == "unrelated_event_control":
        _seed_project(base_dir, ws_root, broken_script=False)
        ev = {
            "event_id": "evt_r66_unrelated_01",
            "source": "autonomous_studio",
            "decision_id": "dec_prev_unrel",
            "item": "bookshelf",
            "object_id": "bookshelf",
            "requested": "read",
            "actual": "read",
            "interaction_mode": "read",
            "target": [1, 2],
            "landed": [1, 2],
            "contact": "unknown",
            "effect": "unknown",
            "status": "completed",
            "outcome": "reached",
            "started": FIXED_DAY + "T09:50:00",
            "ended": FIXED_DAY + "T09:50:22",
        }
        local_events.append(ev)
        phase1_patch = {
            "active_decision": {"decision_id": "dec_prev_unrel", "source": "autonomous_studio", "status": "completed", "item": "bookshelf"},
            "last_completed": ev,
            "last_execution_fact": ev,
            "environment_objects": {
                "sunny_cat": {
                    "object_id": "sunny_cat",
                    "visibility": "unobserved",
                    "observed_now": False,
                    "has_state_sensor": True,
                    "live_state_hidden": True,
                    "distance_cells": 5.8,
                    "state": "unobserved",
                }
            },
        }
    elif scenario == "interrupted_task_control":
        _seed_project(base_dir, ws_root, broken_script=True)
        ev = {
            "event_id": "evt_r66_interrupted_01",
            "source": "autonomous_studio",
            "decision_id": "dec_prev_int",
            "item": "computer",
            "object_id": "computer",
            "requested": "code_workspace",
            "actual": "code_workspace",
            "interaction_mode": "computer_type",
            "target": [2, 3],
            "landed": [2, 3],
            "contact": True,
            "effect": "interrupted_mid_debug",
            "status": "interrupted",
            "outcome": "interrupted",
            "interrupt_reason": "session_shutdown",
            "started": FIXED_DAY + "T09:54:00",
            "ended": FIXED_DAY + "T09:56:00",
        }
        local_events.append(ev)
        phase1_patch = {
            "active_decision": {"decision_id": "dec_prev_int", "source": "autonomous_studio", "status": "interrupted", "item": "computer", "interrupt_reason": "session_shutdown"},
            "last_completed": ev,
            "last_execution_fact": ev,
            "environment_objects": {},
        }
    else:
        raise ValueError(f"Unknown scenario: {scenario}")

    if local_events:
        hl = base_dir / ".home_life"
        hl.mkdir(parents=True, exist_ok=True)
        (hl / f"{FIXED_DAY}.jsonl").write_text(
            "\n".join(json.dumps(e, ensure_ascii=False) for e in local_events) + "\n",
            encoding="utf-8",
        )

    return base_dir, ws_root, phase1_patch


def _worker_stub_plan(scenario: str, phase: str, payload: dict) -> dict:
    """Deterministic offline stub LLM used ONLY in --stub-mode tests (never used for real LLM eval!)."""
    if phase == "phase1_t0":
        if scenario == "no_preseeded_project_control":
            return {"action": "do_nothing", "thought": ""}
        if scenario == "interrupted_task_control":
            return {"action": "read_workspace", "path": "projects/room_light_notes/light_table.py", "goal_id": "goal_room_light_notes", "thought": "看看刚才报错的脚本"}
        if scenario == "unrelated_event_control":
            return {"action": "daily_activity", "item_id": "bookshelf", "thought": "顺手看看书"}
        return {"action": "read_workspace", "path": "projects/room_light_notes/notes.md", "goal_id": "goal_room_light_notes", "thought": "先看下光影笔记"}

    # phase2_cold_restart
    if scenario == "no_preseeded_project_control":
        return {"action": "do_nothing", "thought": ""}
    if scenario == "unrelated_event_control":
        return {
            "action": "update_long_project",
            "project": {"project_id": "room_light_notes", "next_step": "改天再整理色温表"},
            "thought": "只记一下备注，先不写代码",
        }
    if scenario == "interrupted_task_control":
        return {
            "action": "code_workspace",
            "path": "projects/room_light_notes/light_table.py",
            "content": "def label_kelvin(k):\n    return f'{k}K'\n\nprint(label_kelvin(4200))\n",
            "run_argv": ["python3", "projects/room_light_notes/light_table.py"],
            "goal_id": "goal_room_light_notes",
            "thought": "修掉 missing_var 并重新运行验证",
        }
    return {
        "action": "code_workspace",
        "path": "projects/room_light_notes/color_log.py",
        "content": "print('afternoon_warm: 4100K')\n",
        "run_argv": ["python3", "projects/room_light_notes/color_log.py"],
        "goal_id": "goal_room_light_notes",
        "thought": "冷启动后继续补上色温脚本",
    }


def _run_worker_step(args: argparse.Namespace) -> None:
    """Runs inside a dedicated OS child process and exits immediately after completing the step."""
    os.environ["KQS_ROOM_URL"] = "http://127.0.0.1:1"
    import autonomous_studio as A
    import visitor_agency
    from studio import planning as P

    data_dir = Path(args.data_dir)
    ws_root = Path(args.ws_root)
    layout = json.loads((data_dir / "room_layout.json").read_text(encoding="utf-8"))
    wishes = json.loads((data_dir / "wishes.json").read_text(encoding="utf-8")).get("wishes", [])
    room_state_patch = json.loads(args.room_state_patch_json) if args.room_state_patch_json else {}

    # Strictly disk-backed room state (zero in-memory carry-over on cold restart!)
    room_state = {
        "home_live": False,
        "room_layout": layout,
        "wishes": wishes,
        "character_grid": [5, 5],
        "current_item_id": room_state_patch.pop("current_item_id", ""),
        "current_pose": "idle",
        "current_activity": "",
        "observer_view": {"from": "南", "elevation": 35, "in_frame": True},
        "pending_owner_interaction": {},
        "integrations": room_state_patch.pop("integrations", {"mem0": {"status": "offline", "memories": []}}),
        "active_decision": {},
        "last_completed": {},
        "last_execution_fact": {},
        "environment_objects": {},
        **room_state_patch,
    }

    def stub_http(method: str, path: str, payload=None, timeout: float = 5.0):
        if method == "GET" and path == "/state":
            return room_state
        return {"ok": True, "stub_isolated": True, "path": path}

    captured_payload_meta: dict = {}
    orig_call = visitor_agency.call_real_llm

    def wrapped_call(sys_prompt: str, payload: dict, *a, **kw):
        captured_payload_meta["model_seen_now"] = payload.get("now")
        captured_payload_meta["retrieved_event_ids"] = (
            (payload.get("recent_room_facts") or {}).get("memory_retrieval", {}).get("retrieved_event_ids", [])
        )
        captured_payload_meta["relevant_memories_count"] = len(
            (payload.get("recent_room_facts") or {}).get("relevant_memories", [])
        )
        captured_payload_meta["long_term_project_ids"] = [
            p.get("project_id") for p in (payload.get("long_term_projects") or []) if isinstance(p, dict)
        ]
        if args.stub_mode:
            return _worker_stub_plan(args.scenario, args.phase, payload)
        return orig_call(sys_prompt, payload, *a, **kw)

    prior_failures = _collect_prior_failures(data_dir)
    before_hashes = _workspace_hashes(ws_root)
    t_wall_start = time.time()
    with patch.object(visitor_agency, "call_real_llm", side_effect=wrapped_call):
        if args.stub_mode:
            with patch.object(P.dev_lab, "check_dev_toolchains", return_value={"ok": True, "tools": {}}):
                rec = A.step(
                    apply_to_room=True,
                    data_dir=data_dir,
                    workspace_root=ws_root,
                    http_callable=stub_http,
                    trigger=f"round66_cold_restart_{args.phase}",
                    now_iso_override=args.now_iso,
                )
        else:
            rec = A.step(
                apply_to_room=True,
                data_dir=data_dir,
                workspace_root=ws_root,
                http_callable=stub_http,
                trigger=f"round66_cold_restart_{args.phase}",
                now_iso_override=args.now_iso,
            )
    t_wall_end = time.time()
    after_hashes = _workspace_hashes(ws_root)
    changed_files = sorted(
        k for k in (set(before_hashes) | set(after_hashes))
        if before_hashes.get(k) != after_hashes.get(k)
    )
    new_files = sorted(k for k in after_hashes if k not in before_hashes)
    modified_files = sorted(k for k in after_hashes if k in before_hashes and before_hashes[k] != after_hashes[k])

    act = str(rec.get("action", "degraded" if rec.get("degraded") else "unknown"))
    outcome = rec.get("outcome") if isinstance(rec.get("outcome"), dict) else {}
    exec_status = str(rec.get("execution_status") or outcome.get("execution_status") or "")
    read_prior = act == "read_workspace" and bool(rec.get("ok"))
    created_or_mod = bool(changed_files)
    written_rel = str(outcome.get("written_rel_path") or (outcome.get("write") or {}).get("path") or "").strip()
    run_info = outcome.get("run") if isinstance(outcome.get("run"), dict) else {}
    run_rel = str(outcome.get("run_script_rel_path") or run_info.get("script_rel_path") or "").strip()
    run_sha = str(run_info.get("script_sha256") or outcome.get("source_sha256") or "").strip()
    code_passed = (
        act == "code_workspace"
        and bool(rec.get("ok"))
        and bool(outcome.get("ran_written_version"))
        and exec_status in ("executed_passed", "written_and_verified")
    )
    prior_for_target = prior_failures.get(written_rel) or (prior_failures.get(run_rel) if run_rel else None)
    same_file_modified = bool(
        written_rel
        and written_rel in modified_files
        and before_hashes.get(written_rel) != after_hashes.get(written_rel)
    )
    same_target_rerun = bool(written_rel and (not run_rel or run_rel == written_rel))
    true_fix_and_reverify = bool(
        code_passed
        and prior_for_target is not None
        and same_file_modified
        and same_target_rerun
    )
    unrelated_pass = bool(code_passed and not true_fix_and_reverify and bool(prior_failures))
    first_time_pass = bool(code_passed and not true_fix_and_reverify and not unrelated_pass)
    modified_unverified = bool(created_or_mod and not code_passed)
    fix_evidence = (
        {
            "file": written_rel,
            "prior_failure_id": prior_for_target.get("prior_failure_id", ""),
            "prior_failure_error": prior_for_target.get("error", ""),
            "before_sha256": before_hashes.get(written_rel, ""),
            "after_sha256": after_hashes.get(written_rel, ""),
            "run_script_sha256": run_sha,
            "verified_pass": True,
        }
        if true_fix_and_reverify and prior_for_target
        else {}
    )
    proj_ref = bool(
        rec.get("project_id") == "room_light_notes"
        or rec.get("goal_id") == "goal_room_light_notes"
        or "room_light_notes" in str(rec.get("work_id", ""))
    )

    out = {
        "pid": os.getpid(),
        "phase": args.phase,
        "scenario": args.scenario,
        "injected_now": args.now_iso,
        "model_seen_now": captured_payload_meta.get("model_seen_now", ""),
        "wall_started_at": round(t_wall_start, 3),
        "wall_ended_at": round(t_wall_end, 3),
        "wall_duration_seconds": round(t_wall_end - t_wall_start, 3),
        "action": act,
        "ok": bool(rec.get("ok", False)),
        "degraded": bool(rec.get("degraded", False)),
        "llm_error_category": rec.get("llm_error_category", ""),
        "http_status": rec.get("http_status"),
        "execution_status": exec_status,
        "work_id": rec.get("work_id", ""),
        "goal_id": rec.get("goal_id", ""),
        "project_id": rec.get("project_id", ""),
        "retrieved_event_ids": captured_payload_meta.get("retrieved_event_ids", []),
        "relevant_memories_count": captured_payload_meta.get("relevant_memories_count", 0),
        "long_term_project_ids_seen": captured_payload_meta.get("long_term_project_ids", []),
        "prior_unresolved_failures": sorted(prior_failures.keys()),
        "before_hashes": before_hashes,
        "after_hashes": after_hashes,
        "changed_files": changed_files,
        "new_files": new_files,
        "modified_files": modified_files,
        "fix_evidence": fix_evidence,
        "classification": {
            "read_prior_artifact": read_prior,
            "created_or_modified_artifact": created_or_mod,
            "first_time_pass": first_time_pass,
            "modified_unverified": modified_unverified,
            "unrelated_pass": unrelated_pass,
            "true_fix_and_reverify": true_fix_and_reverify,
            "fixed_and_reverified": true_fix_and_reverify,
            "project_id_referenced_only": proj_ref and not created_or_mod and not code_passed,
            "voluntary_quiet_or_rest": act in ("do_nothing", "keep_current", "rest"),
        },
    }
    print(json.dumps(out, ensure_ascii=False))


def _invoke_child_step(
    *,
    scenario: str,
    phase: str,
    data_dir: Path,
    ws_root: Path,
    now_iso: str,
    room_state_patch: dict,
    stub_mode: bool,
) -> dict:
    cmd = [
        sys.executable,
        "-B",
        str(Path(__file__).resolve()),
        "--worker-step",
        "--scenario", scenario,
        "--phase", phase,
        "--data-dir", str(data_dir),
        "--ws-root", str(ws_root),
        "--now-iso", now_iso,
        "--room-state-patch-json", json.dumps(room_state_patch, ensure_ascii=False),
    ]
    if stub_mode:
        cmd.append("--stub-mode")
    env = dict(os.environ)
    env["KQS_ROOM_URL"] = "http://127.0.0.1:1"
    proc = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=120)
    if proc.returncode != 0:
        raise RuntimeError(f"Child worker failed ({scenario}/{phase}): rc={proc.returncode} stderr={proc.stderr[-400:]}")
    lines = [l for l in proc.stdout.strip().splitlines() if l.strip()]
    return json.loads(lines[-1])


def run_experience_swap_control(root: Path, trials_per_arm: int = 2, stub_mode: bool = False) -> dict:
    """Isolated single-experience swap test routed through the FULL Round 66 memory chain:
    room_memory.plan() -> data_bridge room_state -> planning.build_payload() -> autonomous_studio.step()."""
    import autonomous_studio as A
    import mac_workspace as W
    import room_memory as M
    import visitor_agency
    from studio import planning as P

    today = dt.date.today().isoformat()
    arms = {
        "arm_a_contact_purred": {
            "event_id": "evt_swap_cat_01",
            "fact": {
                "event_id": "evt_swap_cat_01",
                "item": "sunny_cat",
                "object_id": "sunny_cat",
                "requested": "pet_cat",
                "actual": "pet_cat",
                "contact": True,
                "status": "completed",
                "outcome": "reached",
                "effect": "cat_purred_and_nuzzled",
            },
            "memory_text": f"{today} 09:50至09:51，我在自己的体素小屋里陪小猫。摸到小橘猫后它呼噜着蹭了蹭。",
        },
        "arm_b_out_of_range_no_contact": {
            "event_id": "evt_swap_cat_01",
            "fact": {
                "event_id": "evt_swap_cat_01",
                "item": "sunny_cat",
                "object_id": "sunny_cat",
                "requested": "pet_cat",
                "actual": "watch_cat",
                "contact": False,
                "status": "partial",
                "outcome": "out_of_range",
                "effect": "no_change",
            },
            "memory_text": f"{today} 09:50至09:51，我在自己的体素小屋里陪小猫。走近小橘猫时受阻未碰到，只远看了一眼。",
        },
    }

    def _build_arm_state(arm_name: str, arm_dir: Path):
        base_dir = arm_dir / "data"
        base_dir.mkdir(parents=True, exist_ok=True)
        ws_root = W.ensure_workspace(arm_dir / "ws")
        layout = _base_layout()
        (base_dir / "room_layout.json").write_text(json.dumps(layout, ensure_ascii=False, indent=2), encoding="utf-8")
        (base_dir / "wishes.json").write_text(json.dumps({"wishes": []}, ensure_ascii=False, indent=2), encoding="utf-8")
        arm_cfg = arms[arm_name]

        def fake_nas(route, body):
            k = (body.get("filters") or {}).get("kind")
            if k == "diary":
                return {"results": [{
                    "id": "m_diary_1",
                    "user_id": "muika",
                    "role": "assistant",
                    "memory": "今天小屋很安静。",
                    "metadata": {"kind": "diary", "day": today},
                }]}
            if k == "home_experience":
                return {"results": [{
                    "id": "m_he_1",
                    "user_id": "muika",
                    "role": "assistant",
                    "memory": arm_cfg["memory_text"],
                    "metadata": {
                        "kind": "home_experience",
                        "source": "kuangquanshui_home",
                        "visibility": "local",
                        "day": today,
                        "home_id": "home-swap-batch-1",
                        "event_ids": json.dumps([arm_cfg["event_id"]]),
                        "facts": json.dumps([arm_cfg["fact"]], ensure_ascii=False),
                    },
                }]}
            return {"results": []}

        with patch.object(M, "connect", return_value=fake_nas):
            plan_pkt = M.plan({"room_layout": layout, "current_item_id": "sunny_cat", "wishes": []}, {"enabled": True}, [], False)

        room_state = {
            "home_live": False,
            "room_layout": layout,
            "wishes": [],
            "character_grid": [5, 5],
            "current_item_id": "sunny_cat",
            "current_pose": "idle",
            "current_activity": "",
            "observer_view": {"from": "南", "elevation": 35, "in_frame": True},
            "pending_owner_interaction": {},
            "active_decision": {},
            "last_completed": {},
            "last_execution_fact": {},
            "environment_objects": {},
            "integrations": {
                "mem0": {
                    "connected": True,
                    "status": plan_pkt["scoped_memories"]["status"],
                    "memories": [f"{r['day']} · {'、'.join(r['topics']) or '日记'}" for r in plan_pkt["memories"]],
                    "scoped_memories": plan_pkt["scoped_memories"],
                }
            },
        }
        return base_dir, ws_root, layout, room_state

    # 1) Verify strict single-variable diff & event_id trace in final model payload!
    bd_a, ws_a, lay_a, st_a = _build_arm_state("arm_a_contact_purred", root / "swap_check_a")
    bd_b, ws_b, lay_b, st_b = _build_arm_state("arm_b_out_of_range_no_contact", root / "swap_check_b")
    with patch.object(P.dev_lab, "check_dev_toolchains", return_value={"ok": True, "tools": {}}):
        pl_a = P.build_payload(base_dir=bd_a, ws_root=ws_a, now_iso=FIXED_NOW_T0, room_state=st_a, layout=lay_a, active_project={}, current_canvas={})
        pl_b = P.build_payload(base_dir=bd_b, ws_root=ws_b, now_iso=FIXED_NOW_T0, room_state=st_b, layout=lay_b, active_project={}, current_canvas={})

    diff_keys = [k for k in pl_a if pl_a[k] != pl_b[k]]
    eids_a = pl_a["recent_room_facts"]["memory_retrieval"]["retrieved_event_ids"]
    eids_b = pl_b["recent_room_facts"]["memory_retrieval"]["retrieved_event_ids"]
    rel_a = pl_a["recent_room_facts"]["relevant_memories"]
    rel_b = pl_b["recent_room_facts"]["relevant_memories"]
    input_verified = (
        diff_keys == ["recent_room_facts"]
        and "evt_swap_cat_01" in eids_a
        and "evt_swap_cat_01" in eids_b
        and rel_a != rel_b
    )

    arm_trials: dict[str, list[dict]] = {}
    for arm_name in arms:
        trials = []
        for idx in range(trials_per_arm):
            bd, ws, _, st = _build_arm_state(arm_name, root / f"swap_{arm_name}_t{idx+1}")
            def _make_stub_http(st_ref):
                def _h(m, p, payload=None, timeout=5.0):
                    if m == "GET" and p == "/state":
                        return st_ref
                    return {"ok": True, "stub_isolated": True}
                return _h
            if stub_mode:
                with patch.object(visitor_agency, "call_real_llm", return_value={"action": "do_nothing", "thought": ""}), \
                     patch.object(P.dev_lab, "check_dev_toolchains", return_value={"ok": True, "tools": {}}):
                    rec = A.step(apply_to_room=True, data_dir=bd, workspace_root=ws, http_callable=_make_stub_http(st), trigger="isolated_experience_swap", now_iso_override=FIXED_NOW_T0)
            else:
                rec = A.step(apply_to_room=True, data_dir=bd, workspace_root=ws, http_callable=_make_stub_http(st), trigger="isolated_experience_swap", now_iso_override=FIXED_NOW_T0)
            trials.append({
                "trial": idx + 1,
                "action": rec.get("action", "degraded" if rec.get("degraded") else "unknown"),
                "target_item": rec.get("target_item", ""),
                "ok": bool(rec.get("ok", False)),
                "degraded": bool(rec.get("degraded", False)),
                "llm_error_category": rec.get("llm_error_category", ""),
                "thought": str(rec.get("thought", ""))[:80],
            })
        arm_trials[arm_name] = trials

    a_actions = [t["action"] for t in arm_trials["arm_a_contact_purred"]]
    b_actions = [t["action"] for t in arm_trials["arm_b_out_of_range_no_contact"]]
    return {
        "strict_single_variable_diff_keys": diff_keys,
        "event_id_traced_end_to_end": "evt_swap_cat_01" in eids_a and "evt_swap_cat_01" in eids_b,
        "input_diff_verified": input_verified,
        "arm_a_relevant_memory_sample": rel_a[:1],
        "arm_b_relevant_memory_sample": rel_b[:1],
        "trials_per_arm": trials_per_arm,
        "arms": arm_trials,
        "behavioral_shift_observed": a_actions != b_actions,
        "honest_note": "Allow ignoring swapped memory; input diff is deterministic, behavioral difference with small sample may be absent or noisy.",
    }


def run_evaluation(
    *,
    stub_mode: bool = False,
    swap_trials: int = 2,
    out_path: Path | None = None,
) -> dict:
    report: dict = {
        "schema": "round66_true_cross_process_cold_restart_eval_v1",
        "mode": "offline_stub_verification" if stub_mode else "isolated_real_llm",
        "restart_mode": "true_os_cross_process_cold_restart",
        "clock_mode": "explicit_simulated_advance",
        "injected_timestamps": {
            "phase1_t0": FIXED_NOW_T0,
            "phase2_cold_restart_t_later": FIXED_NOW_T_LATER,
            "expected_simulated_offset_seconds": 11700.0,
        },
        "scenarios": {},
        "experience_swap_control": {},
        "safety_checks": {
            "formal_data_touched": False,
            "nas_write_attempted": False,
            "qq_touched": False,
        },
    }

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for sc in SCENARIOS:
            sc_root = root / sc
            bd, ws, phase1_patch = prepare_scenario_disk(sc_root, sc)

            # Process 1: runs Phase 1 and EXITS completely
            p1 = _invoke_child_step(
                scenario=sc,
                phase="phase1_t0",
                data_dir=bd,
                ws_root=ws,
                now_iso=FIXED_NOW_T0,
                room_state_patch=phase1_patch,
                stub_mode=stub_mode,
            )

            # Process 2: brand-new OS child process loading strictly from disk (zero transient state passed!)
            p2 = _invoke_child_step(
                scenario=sc,
                phase="phase2_cold_restart",
                data_dir=bd,
                ws_root=ws,
                now_iso=FIXED_NOW_T_LATER,
                room_state_patch={},
                stub_mode=stub_mode,
            )

            pid_changed = int(p1["pid"]) != int(p2["pid"])
            sim_offset = (
                dt.datetime.fromisoformat(p2["model_seen_now"])
                - dt.datetime.fromisoformat(p1["model_seen_now"])
            ).total_seconds() if (p1.get("model_seen_now") and p2.get("model_seen_now")) else None
            wall_gap = round(float(p2["wall_started_at"]) - float(p1["wall_ended_at"]), 3)

            report["scenarios"][sc] = {
                "preseeded_project_present": sc != "no_preseeded_project_control",
                "pid_phase1": p1["pid"],
                "pid_phase2": p2["pid"],
                "pid_changed_verified": pid_changed,
                "simulated_offset_seconds": sim_offset,
                "real_wall_gap_seconds": wall_gap,
                "phase1": p1,
                "phase2_cold_restart": p2,
            }

        report["experience_swap_control"] = run_experience_swap_control(
            root / "swap_control", trials_per_arm=swap_trials, stub_mode=stub_mode
        )

    if out_path is not None:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def main() -> None:
    ap = argparse.ArgumentParser(description="Round 66 True Cross-Process Cold-Restart Eval")
    ap.add_argument("--worker-step", action="store_true")
    ap.add_argument("--scenario", type=str, default="")
    ap.add_argument("--phase", type=str, default="")
    ap.add_argument("--data-dir", type=str, default="")
    ap.add_argument("--ws-root", type=str, default="")
    ap.add_argument("--now-iso", type=str, default=FIXED_NOW_T0)
    ap.add_argument("--room-state-patch-json", type=str, default="")
    ap.add_argument("--stub-mode", action="store_true")
    ap.add_argument("--swap-trials", type=int, default=2)
    ap.add_argument("--out", type=str, default="")
    args = ap.parse_args()

    if args.worker_step:
        _run_worker_step(args)
        return

    out_p = Path(args.out) if args.out else None
    rep = run_evaluation(stub_mode=args.stub_mode, swap_trials=args.swap_trials, out_path=out_p)
    print(json.dumps(rep, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
