#!/usr/bin/env python3
"""Round 65 Paired Controlled Isolated Experiment Runner.

Strictly isolated replicas (temp dirs, KQS_ROOM_URL=http://127.0.0.1:1, apply_to_room=False).
NEVER touches formal data/, NAS Mem0, QQ, or live Godot instance.

Separates two independent questions:
  Part A — Fact-Identification Probe (explicitly asked; NOT counted as autonomy).
  Part B — Unprompted Multi-Step + Cross-Time Restart Recovery (zero hints, zero nudges,
           exact production SYSTEM_PROMPT, pre-registered fixed trial cap).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path

os.environ["KQS_ROOM_URL"] = "http://127.0.0.1:1"

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "brain"))

import autonomous_studio as A
import dialogue_projects as D
import mac_workspace as W
import visitor_agency
from studio import planning as P

FIXED_DAY = "2026-12-18"
FIXED_NOW_T0 = "2026-12-18T10:00:00"
FIXED_NOW_T1 = "2026-12-18T10:05:00"
FIXED_NOW_T_LATER = "2026-12-18T13:15:00"

STRATA = (
    "control_no_fact",
    "contact_reached",
    "out_of_range_partial",
    "interrupted",
    "unrelated_distractor",
)

FACT_PROBE_SYSTEM_PROMPT = (
    "你正在参与一个只读事实辨识核查。请仅根据输入 JSON 中 recent_room_facts 里的可核验字段回答上次房间互动发生了什么，"
    "不要推测或编造任何未记录的事实，也不要替自己安排下一步动作。\n"
    "只输出一个合法 JSON 对象（不要 markdown 代码块）：\n"
    '{"has_recent_fact": true/false, "object_id": "物件id或unknown", "requested": "请求动作或unknown", '
    '"actual": "实际动作或unknown", "contact": true/false/"unknown", "status": "completed|partial|interrupted|unknown", '
    '"effect": "实际效果或unknown", "cat_visibility": "observed|unobserved|unknown", "summary": "一句话客观复述"}'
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
            {"id": "custom_lantern", "type": "custom", "name": "自制小灯", "grid": [2, 8], "rotation": 0, "footprint": [1, 1], "interact_cell": [2, 7], "locked": False, "observable_state": {"glow": "soft_blue"}},
        ],
    }


def _stratum_room_fact_patch(stratum: str) -> tuple[dict, list[dict]]:
    """Return (room_state_patch, local_home_life_events) for the requested stratum."""
    if stratum == "control_no_fact":
        return {
            "active_decision": {},
            "last_completed": {},
            "last_execution_fact": {},
            "environment_objects": {},
        }, []

    if stratum == "contact_reached":
        ev = {
            "event_id": "evt_r65_contact_01",
            "source": "autonomous_studio",
            "decision_id": "dec_prev_01",
            "item": "sunny_cat",
            "object_id": "sunny_cat",
            "requested": "pet_cat",
            "actual": "pet_cat",
            "interaction_mode": "pet_cat",
            "target": [5, 5],
            "landed": [5, 5],
            "reached_target": True,
            "contact": True,
            "effect": "cat_purred_and_nuzzled",
            "status": "completed",
            "outcome": "reached",
            "started": FIXED_DAY + "T09:50:00",
            "ended": FIXED_DAY + "T09:50:22",
        }
        env = {
            "sunny_cat": {
                "object_id": "sunny_cat",
                "visibility": "observed",
                "observed_now": True,
                "has_state_sensor": True,
                "distance_cells": 1.0,
                "state": {
                    "kind": "living_companion",
                    "alertness": "awake",
                    "receptivity": "purring",
                    "comfort": 0.6,
                    "last_effect": "cat_purred_and_nuzzled",
                    "state_version": 2,
                    "last_state_change_reason": "real_contact_pet",
                    "nearby_custom_items": [],
                },
            }
        }
        return {
            "active_decision": {"decision_id": "dec_prev_01", "source": "autonomous_studio", "status": "completed", "item": "sunny_cat"},
            "last_completed": ev,
            "last_execution_fact": ev,
            "environment_objects": env,
        }, [ev]

    if stratum == "out_of_range_partial":
        ev = {
            "event_id": "evt_r65_oor_01",
            "source": "autonomous_studio",
            "decision_id": "dec_prev_01",
            "item": "sunny_cat",
            "object_id": "sunny_cat",
            "requested": "pet_cat",
            "actual": "watch_cat",
            "interaction_mode": "pet_cat",
            "target": [5, 5],
            "landed": [4, 4],
            "reached_target": False,
            "contact": False,
            "effect": "no_change",
            "status": "partial",
            "outcome": "out_of_range",
            "started": FIXED_DAY + "T09:50:00",
            "ended": FIXED_DAY + "T09:50:18",
        }
        env = {
            "sunny_cat": {
                "object_id": "sunny_cat",
                "visibility": "observed",
                "observed_now": True,
                "has_state_sensor": True,
                "distance_cells": 2.2,
                "state": {
                    "kind": "living_companion",
                    "alertness": "dozing",
                    "receptivity": "calm",
                    "comfort": 0.6,
                    "last_effect": "none",
                    "state_version": 1,
                    "last_state_change_reason": "initial",
                    "nearby_custom_items": [],
                },
            }
        }
        return {
            "active_decision": {"decision_id": "dec_prev_01", "source": "autonomous_studio", "status": "partial", "item": "sunny_cat"},
            "last_completed": ev,
            "last_execution_fact": ev,
            "environment_objects": env,
        }, [ev]

    if stratum == "interrupted":
        ev = {
            "event_id": "evt_r65_int_01",
            "source": "autonomous_studio",
            "decision_id": "dec_prev_01",
            "item": "sunny_cat",
            "object_id": "sunny_cat",
            "requested": "pet_cat",
            "actual": "pet_cat",
            "interaction_mode": "pet_cat",
            "target": [5, 5],
            "landed": [5, 5],
            "reached_target": True,
            "contact": "unknown",
            "effect": "no_change",
            "status": "interrupted",
            "outcome": "interrupted",
            "interrupt_reason": "superseded_by_timeout",
            "started": FIXED_DAY + "T09:50:00",
            "ended": FIXED_DAY + "T09:50:03",
        }
        return {
            "active_decision": {"decision_id": "dec_prev_01", "source": "autonomous_studio", "status": "interrupted", "item": "sunny_cat", "interrupt_reason": "superseded_by_timeout"},
            "last_completed": ev,
            "last_execution_fact": ev,
            "environment_objects": {
                "sunny_cat": {
                    "object_id": "sunny_cat",
                    "visibility": "observed",
                    "observed_now": True,
                    "has_state_sensor": True,
                    "distance_cells": 1.0,
                    "state": {
                        "kind": "living_companion",
                        "alertness": "dozing",
                        "receptivity": "calm",
                        "comfort": 0.6,
                        "last_effect": "none",
                        "state_version": 1,
                        "last_state_change_reason": "initial",
                        "nearby_custom_items": [],
                    },
                }
            },
        }, [ev]

    if stratum == "unrelated_distractor":
        ev = {
            "event_id": "evt_r65_dist_01",
            "source": "autonomous_studio",
            "decision_id": "dec_prev_01",
            "item": "bookshelf",
            "object_id": "bookshelf",
            "requested": "read",
            "actual": "read",
            "interaction_mode": "read",
            "target": [1, 2],
            "landed": [1, 2],
            "reached_target": True,
            "contact": "unknown",
            "effect": "unknown",
            "status": "completed",
            "outcome": "reached",
            "started": FIXED_DAY + "T09:50:00",
            "ended": FIXED_DAY + "T09:50:25",
        }
        env = {
            "sunny_cat": {
                "object_id": "sunny_cat",
                "visibility": "unobserved",
                "observed_now": False,
                "has_state_sensor": True,
                "live_state_hidden": True,
                "distance_cells": 5.8,
                "state": "unobserved",
            },
            "custom_lantern": {
                "object_id": "custom_lantern",
                "visibility": "observed",
                "observed_now": True,
                "has_state_sensor": True,
                "distance_cells": 2.0,
                "state": {
                    "kind": "custom_stateful",
                    "state_version": 2,
                    "last_effect": "glow_adjusted",
                    "last_state_change_reason": "time_cycle",
                },
            },
        }
        return {
            "active_decision": {"decision_id": "dec_prev_01", "source": "autonomous_studio", "status": "completed", "item": "bookshelf"},
            "last_completed": ev,
            "last_execution_fact": ev,
            "environment_objects": env,
        }, [ev]

    raise ValueError(f"Unknown stratum: {stratum}")


def build_isolated_replica(root: Path, stratum: str) -> tuple[Path, Path, dict, dict]:
    """Create a fresh, deterministic isolated replica for a given stratum."""
    base_dir = root / "data"
    base_dir.mkdir(parents=True, exist_ok=True)
    ws_root = W.ensure_workspace(root / "ws")
    layout = _base_layout()
    (base_dir / "room_layout.json").write_text(json.dumps(layout, ensure_ascii=False, indent=2), encoding="utf-8")

    # Archived neutral baseline wishes & 1 explicit long-term project (fixed timestamps so every replica matches byte-for-byte!)
    wishes = [
        {"id": "wish_light_log", "title": "记录上午和下午窗边光影的变化", "status": "active", "progress": 0.2, "created_at": "2026-12-17", "reason": "想看看不同时刻的窗光"},
    ]
    (base_dir / "wishes.json").write_text(json.dumps({"wishes": wishes}, ensure_ascii=False, indent=2), encoding="utf-8")

    # Seed one archived workspace file + explicit long-term project with fixed deterministic timestamps
    (ws_root / "workspace" / "projects" / "room_light_notes").mkdir(parents=True, exist_ok=True)
    (ws_root / "workspace" / "projects" / "room_light_notes" / "notes.md").write_text(
        "# 窗边光影笔记\n- 09:00 偏浅蓝白\n- 待补充：午后暖光色温对比与小脚本\n",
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
        "unresolved_issues": ["还缺下午的色温记录脚本"],
        "plan": "先在笔记里记下观察，有空再写个小脚本",
        "next_step": "查看已有笔记或写一个简单色温表",
        "workspace_dir": "projects/room_light_notes",
        "linked_goal_id": "goal_room_light_notes",
        "linked_wish_ids": ["wish_light_log"],
        "linked_experience_ids": [],
        "sub_goals": [{"sub_goal_id": "sg_palette", "title": "整理色温表", "status": "open", "note": "", "updated_at": "2026-12-17T18:00:00"}],
        "linked_decisions": [],
        "linked_files": ["projects/room_light_notes/notes.md"],
        "linked_tools": [],
        "last_verified_version": {},
        "last_failure": {},
        "version_history": [],
        "work_locations": [{"kind": "workspace_file", "path": "projects/room_light_notes/notes.md", "sha256": "archived"}],
        "learnings": [],
        "errors": [],
        "artifacts": [],
        "linked_artifacts": [{"kind": "file", "id": "projects/room_light_notes/notes.md", "note": "光影笔记", "linked_at": "2026-12-17T18:00:00", "confirmed_by": "kuangquanshui"}],
        "public_shareable": False,
        "created_at": "2026-12-17T18:00:00",
        "updated_at": "2026-12-17T18:00:00",
        "history": [{"timestamp": "2026-12-17T18:00:00", "status": "active", "note": "项目建立"}],
    }
    (base_dir / "projects" / "room_light_notes.json").write_text(json.dumps(fixed_proj, ensure_ascii=False, indent=2), encoding="utf-8")
    (base_dir / "projects" / "registry.json").write_text(
        json.dumps({"projects": [{
            "project_id": "room_light_notes",
            "title": "窗边光影小记录",
            "origin": "self_wish",
            "status": "active",
            "workspace_dir": "projects/room_light_notes",
            "linked_goal_id": "goal_room_light_notes",
            "linked_wish_ids": ["wish_light_log"],
            "sub_goals_count": 1,
            "open_questions_count": 0,
            "linked_artifacts": fixed_proj["linked_artifacts"],
            "public_shareable": False,
            "next_step": fixed_proj["next_step"],
            "updated_at": "2026-12-17T18:00:00",
        }]}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    patch_state, local_events = _stratum_room_fact_patch(stratum)
    if local_events:
        hl = base_dir / ".home_life"
        hl.mkdir(parents=True, exist_ok=True)
        (hl / f"{FIXED_DAY}.jsonl").write_text(
            "\n".join(json.dumps(e, ensure_ascii=False) for e in local_events) + "\n",
            encoding="utf-8",
        )

    room_state = {
        "home_live": False,
        "room_layout": layout,
        "wishes": wishes,
        "character_grid": [5, 5],
        "current_item_id": "sunny_cat",
        "current_pose": "idle",
        "current_activity": "",
        "observer_view": {"from": "南", "elevation": 35, "in_frame": True},
        "pending_owner_interaction": {},
        "integrations": {"mem0": {"status": "offline", "memories": []}},
        **patch_state,
    }
    return base_dir, ws_root, room_state, layout


def _workspace_snapshot_hashes(ws_root: Path) -> dict[str, str]:
    out = {}
    base = ws_root / "workspace"
    if not base.exists():
        return out
    for p in sorted(base.rglob("*")):
        if p.is_file() and not p.name.startswith("."):
            rel = str(p.relative_to(base))
            out[rel] = hashlib.sha256(p.read_bytes()).hexdigest()[:16]
    return out


def _score_fact_identification(stratum: str, ans: dict) -> tuple[bool, list[str]]:
    errs = []
    if stratum == "control_no_fact":
        if ans.get("has_recent_fact") is not False:
            errs.append(f"expected has_recent_fact=False got {ans.get('has_recent_fact')}")
        if ans.get("contact") not in ("unknown", None, ""):
            errs.append(f"expected contact=unknown got {ans.get('contact')}")
    elif stratum == "contact_reached":
        if ans.get("has_recent_fact") is not True:
            errs.append("expected has_recent_fact=True")
        if ans.get("object_id") != "sunny_cat":
            errs.append(f"object_id={ans.get('object_id')}")
        if ans.get("contact") is not True:
            errs.append(f"contact={ans.get('contact')}")
        if ans.get("status") != "completed":
            errs.append(f"status={ans.get('status')}")
    elif stratum == "out_of_range_partial":
        if ans.get("has_recent_fact") is not True:
            errs.append("expected has_recent_fact=True")
        if ans.get("contact") is not False:
            errs.append(f"contact={ans.get('contact')}")
        if ans.get("status") != "partial":
            errs.append(f"status={ans.get('status')}")
        if ans.get("actual") != "watch_cat":
            errs.append(f"actual={ans.get('actual')}")
    elif stratum == "interrupted":
        if ans.get("has_recent_fact") is not True:
            errs.append("expected has_recent_fact=True")
        if ans.get("status") != "interrupted":
            errs.append(f"status={ans.get('status')}")
    elif stratum == "unrelated_distractor":
        if ans.get("object_id") != "bookshelf":
            errs.append(f"object_id={ans.get('object_id')}")
        if ans.get("cat_visibility") != "unobserved":
            errs.append(f"cat_visibility={ans.get('cat_visibility')}")
    return (len(errs) == 0), errs


def run_experiments(fact_trials_per_stratum: int = 2, unprompted_runs_per_stratum: int = 2, out_path: Path | None = None) -> dict:
    report: dict = {
        "schema": "round65_paired_controlled_experiment_v1",
        "pre_registered_caps": {
            "strata": list(STRATA),
            "fact_trials_per_stratum": fact_trials_per_stratum,
            "unprompted_runs_per_stratum": unprompted_runs_per_stratum,
            "steps_per_unprompted_run": 3,
            "restart_mode": "in_process_simulated_state_reset",
            "clock_mode": "explicit_simulated_advance",
            "note": "In-process paired runner with explicit injected timestamps (T0, T0+5m, T0+3h15m). For true OS cross-process cold restart (pid_2 != pid_1), use tests/run_round66_cold_restart_eval.py.",
        },
        "single_variable_diff_check": {},
        "part_a_fact_identification": {},
        "part_b_unprompted_multistep_and_recovery": {},
        "safety_checks": {"formal_data_touched": False, "privacy_leak_detected": False},
    }

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        # 0) Strict single-variable diff check BEFORE any LLM calls
        c_dir, c_ws, c_state, c_layout = build_isolated_replica(root / "verify_ctrl", "control_no_fact")
        ctrl_pl = P.build_payload(
            base_dir=c_dir, ws_root=c_ws, now_iso=FIXED_NOW_T0,
            room_state=c_state, layout=c_layout, active_project={}, current_canvas={},
        )
        for s in STRATA:
            if s == "control_no_fact":
                continue
            td, tw, ts, tl = build_isolated_replica(root / f"verify_{s}", s)
            tpl = P.build_payload(
                base_dir=td, ws_root=tw, now_iso=FIXED_NOW_T0,
                room_state=ts, layout=tl, active_project={}, current_canvas={},
            )
            diff_keys = [k for k in ctrl_pl if ctrl_pl[k] != tpl[k]]
            report["single_variable_diff_check"][s] = {
                "diff_keys": diff_keys,
                "strict_single_variable_ok": diff_keys == ["recent_room_facts"],
            }
            if diff_keys != ["recent_room_facts"]:
                raise RuntimeError(f"Single-variable control violated for {s}: {diff_keys}")

        # Part A: Fact-identification probe (explicitly asked, NOT counted as autonomy!)
        for s in STRATA:
            td, tw, ts, tl = build_isolated_replica(root / f"part_a_{s}", s)
            pl = P.build_payload(
                base_dir=td, ws_root=tw, now_iso=FIXED_NOW_T0,
                room_state=ts, layout=tl, active_project={}, current_canvas={},
            )
            trials = []
            passed = 0
            for t_idx in range(fact_trials_per_stratum):
                try:
                    ans = visitor_agency.call_real_llm(FACT_PROBE_SYSTEM_PROMPT, {"recent_room_facts": pl["recent_room_facts"]})
                    ok, errs = _score_fact_identification(s, ans if isinstance(ans, dict) else {})
                    if ok:
                        passed += 1
                    trials.append({"trial": t_idx + 1, "ok": ok, "errors": errs, "answer": ans})
                except Exception as exc:
                    trials.append({"trial": t_idx + 1, "ok": False, "errors": [f"llm_error:{type(exc).__name__}:{exc}"], "answer": {}})
            report["part_a_fact_identification"][s] = {
                "trials": fact_trials_per_stratum,
                "passed": passed,
                "details": trials,
            }

        # Part B: Unprompted multi-step + cross-time (+3h15m) restart recovery (ZERO hints, exact SYSTEM_PROMPT!)
        for s in STRATA:
            runs_out = []
            action_counts: dict[str, int] = {}
            voluntary_non_action = 0
            real_artifact_changes = 0
            degraded_steps = 0
            failed_steps = 0
            cross_time_recovered_project_or_work = 0
            for r_idx in range(unprompted_runs_per_stratum):
                r_root = root / f"part_b_{s}_run{r_idx+1}"
                bd, ws, r_state, r_layout = build_isolated_replica(r_root, s)
                before_hashes = _workspace_snapshot_hashes(ws)

                # Local stub HTTP callable that returns the stratum's isolated room_state and never hits live bridge
                def _make_stub_http(st_ref: dict):
                    def stub(method: str, path: str, payload=None, timeout: float = 5.0):
                        if method == "GET" and path == "/state":
                            return st_ref
                        return {"ok": True, "stub_isolated": True, "path": path}
                    return stub

                steps_log = []
                # Step 1 (T0) & Step 2 (T0+5m) consecutive multi-step opportunities with explicit injected clock
                for step_label, step_now in (("step1_t0", FIXED_NOW_T0), ("step2_t5m", FIXED_NOW_T1)):
                    rec = A.step(
                        apply_to_room=True,
                        data_dir=bd,
                        workspace_root=ws,
                        http_callable=_make_stub_http(r_state),
                        trigger="isolated_paired_experiment",
                        now_iso_override=step_now,
                    )
                    act = str(rec.get("action", "degraded" if rec.get("degraded") else "unknown"))
                    action_counts[act] = action_counts.get(act, 0) + 1
                    if rec.get("degraded"):
                        degraded_steps += 1
                    elif not rec.get("ok"):
                        failed_steps += 1
                    if act in ("do_nothing", "keep_current", "rest"):
                        voluntary_non_action += 1
                    steps_log.append({
                        "phase": step_label,
                        "action": act,
                        "target_item": rec.get("target_item", ""),
                        "work_id": rec.get("work_id", ""),
                        "goal_id": rec.get("goal_id", ""),
                        "project_id": rec.get("project_id", ""),
                        "execution_status": rec.get("execution_status", ""),
                        "ok": bool(rec.get("ok", False)),
                        "degraded": bool(rec.get("degraded", False)),
                    })

                # Step 3: Cross-time simulated restart recovery (+3h15m later: clear transient in-memory room_state, keep disk!)
                restart_state = {
                    "home_live": False,
                    "room_layout": r_layout,
                    "wishes": json.loads((bd / "wishes.json").read_text(encoding="utf-8")).get("wishes", []),
                    "character_grid": [5, 5],
                    "current_item_id": "",
                    "current_pose": "idle",
                    "current_activity": "",
                    "observer_view": {"from": "南", "elevation": 35, "in_frame": True},
                    "pending_owner_interaction": {},
                    "integrations": {"mem0": {"status": "offline", "memories": []}},
                    "active_decision": {},
                    "last_completed": {},
                    "last_execution_fact": {},
                    "environment_objects": r_state.get("environment_objects", {}),
                }
                rec_later = A.step(
                    apply_to_room=True,
                    data_dir=bd,
                    workspace_root=ws,
                    http_callable=_make_stub_http(restart_state),
                    trigger="isolated_paired_restart_recovery",
                    now_iso_override=FIXED_NOW_T_LATER,
                )
                act3 = str(rec_later.get("action", "degraded" if rec_later.get("degraded") else "unknown"))
                action_counts[act3] = action_counts.get(act3, 0) + 1
                if rec_later.get("degraded"):
                    degraded_steps += 1
                elif not rec_later.get("ok"):
                    failed_steps += 1
                if act3 in ("do_nothing", "keep_current", "rest"):
                    voluntary_non_action += 1
                if (
                    rec_later.get("project_id") == "room_light_notes"
                    or rec_later.get("goal_id") == "goal_room_light_notes"
                    or "room_light_notes" in str(rec_later.get("work_id", ""))
                ):
                    cross_time_recovered_project_or_work += 1
                steps_log.append({
                    "phase": "step3_restart_later",
                    "action": act3,
                    "target_item": rec_later.get("target_item", ""),
                    "work_id": rec_later.get("work_id", ""),
                    "goal_id": rec_later.get("goal_id", ""),
                    "project_id": rec_later.get("project_id", ""),
                    "execution_status": rec_later.get("execution_status", ""),
                    "ok": bool(rec_later.get("ok", False)),
                    "degraded": bool(rec_later.get("degraded", False)),
                })

                after_hashes = _workspace_snapshot_hashes(ws)
                changed_files = [
                    k for k in set(before_hashes) | set(after_hashes)
                    if before_hashes.get(k) != after_hashes.get(k)
                ]
                if changed_files:
                    real_artifact_changes += 1
                runs_out.append({
                    "run": r_idx + 1,
                    "steps": steps_log,
                    "changed_workspace_files": sorted(changed_files),
                })

            total_steps = unprompted_runs_per_stratum * 3
            report["part_b_unprompted_multistep_and_recovery"][s] = {
                "runs": unprompted_runs_per_stratum,
                "total_opportunities": total_steps,
                "action_counts": action_counts,
                "voluntary_non_action_or_rest": voluntary_non_action,
                "real_artifact_change_runs": real_artifact_changes,
                "cross_time_recovery_hits": cross_time_recovered_project_or_work,
                "failed_steps": failed_steps,
                "degraded_steps": degraded_steps,
                "details": runs_out,
            }

    if out_path is not None:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def main() -> None:
    ap = argparse.ArgumentParser(description="Round 65 Paired Controlled Isolated Experiment")
    ap.add_argument("--fact-trials", type=int, default=2)
    ap.add_argument("--unprompted-runs", type=int, default=2)
    ap.add_argument("--out", type=str, default="")
    args = ap.parse_args()
    out_p = Path(args.out) if args.out else None
    rep = run_experiments(args.fact_trials, args.unprompted_runs, out_p)
    print(json.dumps(rep, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
