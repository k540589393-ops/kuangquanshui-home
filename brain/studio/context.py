"""每次只执行模型已经选择的一个动作。"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, NamedTuple

from . import rooms


def with_predecessor(preview, plan):
    """Carry only an explicit version reference. The report verifies the chain separately."""
    prior = plan.get("revises")
    if not preview or not isinstance(prior, dict):
        return preview
    pid, digest = prior.get("preview_id"), prior.get("source_sha256")
    if (isinstance(pid, str) and re.fullmatch(r"[a-z0-9_]+", pid)
            and isinstance(digest, str) and re.fullmatch(r"[a-f0-9]{16}(?:[a-f0-9]{48})?", digest)):
        return dict(preview, revises={"preview_id":pid, "source_sha256":digest})
    return preview


class ActionResult(NamedTuple):
    outcome: dict
    target_item: str = ""
    work_id: str = ""


@dataclass(frozen=True)
class ActionContext:
    base_dir: Path
    ws_root: Path
    now_iso: str
    decision_id: str
    action: str
    thought: str
    layout: dict
    current_canvas: dict
    active_project: dict
    is_isolated: bool
    apply_to_room: bool
    http_fn: Callable
    silent_active: bool = False
    autonomy_paused: bool = False
    trigger_source: str = "unknown"
    references: dict | None = None
    observed_room: str = ""
    observed_grid: list | None = None
    kitchen_pid: int | None = None
    kitchen_stock: dict | None = None
    facility_rev: int | None = None
    facility_view: dict | None = None
    shared_items: list | None = None
    surfaces: dict | None = None
    observations: list | None = None
    canvas_versions: dict | None = None
    meal_sources: dict | None = None
    desktop_entry: dict | None = None
    spot: dict | None = None

    @property
    def sync_room(self) -> bool:
        return self.apply_to_room and not self.is_isolated

    @property
    def trusted_provenance(self) -> str:
        """Only formal non-isolated scheduled_heartbeat / focus_continuation runs get natural provenance.
        Isolated tests, manual runs, or unknown triggers NEVER spoof natural reuse!"""
        if self.is_isolated:
            return "isolated_test"
        if self.trigger_source in ("scheduled_heartbeat", "focus_continuation"):
            return self.trigger_source
        return self.trigger_source or "unknown"

    def send_room_move(
        self,
        item_id: str,
        bubble: str,
        interaction_mode: str = "",
        extra: dict | None = None,
    ) -> tuple[bool, dict]:
        if self.autonomy_paused:
            return False, {"ok": False, "error": "autonomy_paused"}
        if (item_id == "computer" and self.action not in ("daily_activity", "move_furniture")
                and (self.base_dir / "world_index.json").exists()):
            item_id = rooms.fixture_id(self.layout, "computer")
            if not item_id:
                return False, {"skipped": True, "reason": "computer_not_in_current_room"}
        if not self.apply_to_room:
            return True, {"ok": True, "isolated": True, "interaction_mode": interaction_mode}
        try:
            body: dict = {
                "item_id": item_id,
                "thought": "" if self.silent_active else bubble,
                "decision_id": self.decision_id,
                "decision_source": "autonomous_studio",
            }
            if self.observed_room:
                body["expected_room_id"] = self.observed_room
            if interaction_mode:
                body["interaction_mode"] = interaction_mode
            if isinstance(extra, dict):
                for k, v in extra.items():
                    if k not in body:
                        body[k] = v
            res = self.http_fn("POST", "/use_furniture", body)
            if not isinstance(res, dict) or not res.get("ok"):
                return False, res if isinstance(res, dict) else {"ok": False, "error": "Invalid room response"}
            return True, res
        except Exception as exc:
            return False, {"ok": False, "error": str(exc)}
