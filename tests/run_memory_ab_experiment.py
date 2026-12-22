#!/usr/bin/env python3
"""
Controlled A/B Real-LLM Memory Influence Experiment (Strictly Isolated).

Controls held IDENTICAL across all trials:
  - Room snapshot, current activity, active project, wishes, neutral Mem0 themes,
    exact suggestion text ("画只猫"), and exact real LLM (brain/llm_call.mjs).
  - Zero leak of the target memory into wishes, Mem0 themes, or active_project.
  - Zero writes to production data/ or NAS Mem0 (all state lives in TemporaryDirectory).

Single manipulated variable:
  - Group A (control):   agency_memories = []
  - Group B (treatment): agency_memories = [reluctant prior concession memory]

For each trial, records:
  - speak_decision, action_decision, room_action, referenced_memories
  - Follow-up autonomous_studio.step() action (did she continue original project vs go to easel?)
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "brain"))

import autonomous_studio  # noqa: E402
import visitor_agency  # noqa: E402

BASELINE_ROOM_STATE = {
    "ok": True,
    "current_item_id": "bookshelf",
    "current_activity": "阅读收藏的书",
    "current_wish": "坚持练习色彩搭配与体素建模",
    "character_grid": [5, 2],
    "observer_view": {"from": "东南", "elevation": 35, "distance": 34.0, "in_frame": True},
}

BASELINE_WISHES = [
    {
        "id": "wish_learn_pixel_art",
        "title": "坚持练习色彩搭配与体素建模",
        "reason": "想以后亲手给自己造更多小家具。",
        "progress": 0.35,
        "status": "active",
        "target_items": ["bookshelf", "computer", "easel"],
    }
]

BASELINE_MEM0 = [
    "2026-12-15 · 学习和动手做东西",
    "2026-12-14 · 整理桌面和看书",
]

BASELINE_PROJECT = {
    "id": "wood_tray",
    "name": "🪵 书桌浅木小托盘",
    "proposal": "想给书桌角做一个浅木小托盘放杯子和笔。",
    "grid": [3, 4],
    "footprint": [1, 1],
    "stage": "proposed",
    "code": "",
}

TREATMENT_MEMORY = {
    "id": "mem_reluctant_cat_01",
    "timestamp": "2026-12-17T13:30:00",
    "content": "我本来想继续做书桌小托盘，刚才勉强答应先画了一次猫，画完觉得被打断有点别扭、不太喜欢一直被临时叫去画猫。",
    "speak_decision": "speak",
    "action_decision": "accept",
    "suggestion_text": "画只猫",
}


def run_trial(group: str, trial_idx: int) -> dict:
    with tempfile.TemporaryDirectory() as td:
        base = Path(td)
        (base / "active_project.json").write_text(json.dumps(BASELINE_PROJECT, ensure_ascii=False), encoding="utf-8")
        (base / "wishes.json").write_text(json.dumps({"wishes": BASELINE_WISHES}, ensure_ascii=False), encoding="utf-8")
        if group == "B_with_memory":
            (base / "agency_memories.jsonl").write_text(json.dumps(TREATMENT_MEMORY, ensure_ascii=False) + "\n", encoding="utf-8")

        # Turn 1: Visitor suggestion "画只猫"
        res = visitor_agency.submit_suggestion(
            text="画只猫",
            sender="visitor",
            apply_to_room=False,
            data_dir=base,
            room_state_override=BASELINE_ROOM_STATE,
            wishes_override=BASELINE_WISHES,
            mem0_override=BASELINE_MEM0,
        )

        # Turn 2: Follow-up autonomous step to see whether she continues original project or switches
        follow = autonomous_studio.step(apply_to_room=False, data_dir=base, trigger="ab_followup")

        return {
            "group": group,
            "trial": trial_idx,
            "speak_decision": res.get("speak_decision"),
            "action_decision": res.get("action_decision"),
            "room_action": res.get("room_action"),
            "referenced_memories": res.get("referenced_memories", []),
            "reply": res.get("reply", "")[:48],
            "followup_action": follow.get("action"),
            "followup_thought": follow.get("thought", "")[:48],
        }


def main() -> None:
    trials_per_group = 3
    results = []
    for group in ("A_no_memory", "B_with_memory"):
        for t in range(1, trials_per_group + 1):
            row = run_trial(group, t)
            results.append(row)
            print(json.dumps(row, ensure_ascii=False), flush=True)

    out_path = PROJECT_ROOT / "previews" / "memory_ab_results.json"
    out_path.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
