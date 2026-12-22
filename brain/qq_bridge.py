#!/usr/bin/env python3
"""
《矿泉水的家》QQ 独立一对一私聊安全桥 (Autonomous QQ Private-Chat Bridge)

安全与真实性契约：
  1. 身份绑定保存在本地私有配置 data/qq_binding.local.json（已加入 .gitignore，绝不提交 Git）。
  2. 每次读取或发送前重新核验：
     - 未暂停、无主人接管、主人非忙碌/勿扰、矿泉水未处于沉默态；
     - macOS Accessibility / Automation 权限齐备（缺权如实返回 permission_missing）；
     - 已确认登录矿泉水自己的账号（own_account=True）；
     - 窗口为唯一一对一私聊（非群聊、非同名歧义、好友备注与本地绑定一致）；
     - 发送前焦点在目标输入框且输入区无未发草稿（已有草稿时停下不覆盖）。
  3. 发送状态机：drafted → attempted → ui_confirmed_sent | failed | unknown_outcome。
     结果不明（unknown_outcome）落盘至 data/qq_pending_outbox.json，重启后禁止盲重发，必须先重新观察！
  4. 读取只取核验私聊中的增量新消息，区分 owner / self / quoted / forwarded，按消息哈希去重，永不回复自己、永不重启重放。
"""
from __future__ import annotations

import collections
from contextlib import contextmanager
import datetime
import fcntl
import hashlib
import json
import re
import subprocess
from pathlib import Path
from typing import Protocol

import dialogue_projects
import mac_ui_bridge
from home_storage import atomic_write_json

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
FORBIDDEN_TEXT_RE = re.compile(r"[\x00-\x1f]|://|www\.|转账|红包|验证码|密码|\b\d{6}\b")


def _now_iso() -> str:
    return datetime.datetime.now().isoformat(timespec="seconds")


@contextmanager
def _qq_state_lock(data_dir: Path | None = None):
    """Process-safe advisory file lock preventing concurrent --perceive and observe/send clobbers."""
    base = data_dir or DATA_DIR
    base.mkdir(parents=True, exist_ok=True)
    lock_path = base / ".qq_state.lock"
    with lock_path.open("a+", encoding="utf-8") as lf:
        fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lf.fileno(), fcntl.LOCK_UN)


def _msg_hash(sender: str, text: str, ts_hint: str = "") -> str:
    return hashlib.sha256(f"{sender}:{text.strip()}:{ts_hint}".encode("utf-8")).hexdigest()[:16]


def load_qq_binding(data_dir: Path | None = None) -> dict:
    base = data_dir or DATA_DIR
    p = base / "qq_binding.local.json"
    if p.exists():
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(d, dict):
                return d
        except Exception:
            pass
    return {
        "enabled": False,
        "paused": False,
        "owner_remark": "",
        "account_hint": "",
        "allow_group_chats": False,
        "max_text_len": 120,
    }


def save_qq_binding(cfg: dict, data_dir: Path | None = None) -> dict:
    base = data_dir or DATA_DIR
    atomic_write_json(base / "qq_binding.local.json", cfg)
    return cfg


def load_qq_state(data_dir: Path | None = None) -> dict:
    base = data_dir or DATA_DIR
    p = base / "qq_state.json"
    if p.exists():
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(d, dict):
                return d
        except Exception:
            pass
    return {
        "baseline_initialized": False,
        "bottom_messages": [],
        "last_messages": [],
        "known_counts": {},
        "last_sidebar_preview": "",
        "seen_hashes": [],
        "last_sync_at": "",
        "sent_count": 0,
    }


def save_qq_state(state: dict, data_dir: Path | None = None) -> None:
    base = data_dir or DATA_DIR
    state["seen_hashes"] = list(dict.fromkeys(state.get("seen_hashes", [])))[-200:]
    state["last_messages"] = list(state.get("last_messages", []))[-40:]
    state["bottom_messages"] = list(state.get("bottom_messages", []))[-40:]
    atomic_write_json(base / "qq_state.json", state)


def load_perception_events(data_dir: Path | None = None) -> list[dict]:
    base = data_dir or DATA_DIR
    p = base / "perception_events.json"
    if p.exists():
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(d, dict) and isinstance(d.get("events"), list):
                return d["events"]
        except Exception:
            pass
    return []


def save_perception_events(events: list[dict], data_dir: Path | None = None) -> None:
    base = data_dir or DATA_DIR
    atomic_write_json(base / "perception_events.json", {"events": events[-30:], "updated_at": _now_iso()})


def load_reply_queue(data_dir: Path | None = None) -> list[dict]:
    base = data_dir or DATA_DIR
    p = base / "qq_reply_queue.json"
    if p.exists():
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(d, dict) and isinstance(d.get("replies"), list):
                return d["replies"]
        except Exception:
            pass
    return []


def save_reply_queue(replies: list[dict], data_dir: Path | None = None) -> None:
    base = data_dir or DATA_DIR
    atomic_write_json(base / "qq_reply_queue.json", {"replies": replies[-40:], "updated_at": _now_iso()})


def _msg_tuple(m: dict) -> tuple[str, str]:
    # Align on (sender, text) — NOT volatile viewport-clipped timestamps, because
    # QQ's floating timestamp header above the top bubble scrolls off-screen when new messages arrive!
    return (
        str(m.get("sender", "unknown")).strip().lower(),
        str(m.get("text", "")).strip(),
    )


def _key_str(t: tuple[str, str]) -> str:
    return f"{t[0]}|{t[1]}"


def _is_contiguous_subseq(sub: list, full: list) -> bool:
    if not sub or len(sub) > len(full):
        return False
    n = len(sub)
    for i in range(len(full) - n + 1):
        if full[i : i + n] == sub:
            return True
    return False


def _extract_newly_added_messages(
    bottom_msgs: list[dict],
    cur_msgs: list[dict],
    known_counts: dict[str, int] | None = None,
) -> tuple[list[dict], list[dict], dict[str, int], str]:
    """
    Scroll-safe incremental message detector.
    Returns (new_messages, updated_bottom_messages, updated_known_counts, scroll_state).
    Guarantees:
      - Scrolling UP into older history ([B,C] -> [A,B]) NEVER misclassifies A as new!
      - Scrolling back DOWN ([A,B] -> [B,C]) NEVER replays C!
      - Window shrink / reorder of already-known messages NEVER replays history!
      - Owner repeating the exact same text with empty ts="" IS reliably detected!
      - Disjoint uncertain jumps defer safely (scroll_state='uncertain_jump') instead of guessing!
    """
    known = dict(known_counts or {})
    bot_clean = [m for m in bottom_msgs if str(m.get("text", "")).strip()]
    cur_clean = [m for m in cur_msgs if str(m.get("text", "")).strip()]
    bot_t = [_msg_tuple(m) for m in bot_clean]
    cur_t = [_msg_tuple(m) for m in cur_clean]

    for k, cnt in collections.Counter(_key_str(t) for t in bot_t).items():
        known[k] = max(int(known.get(k, 0)), cnt)

    if not cur_t:
        return [], bot_clean, known, "unchanged"
    if not bot_t:
        for k, cnt in collections.Counter(_key_str(t) for t in cur_t).items():
            known[k] = max(int(known.get(k, 0)), cnt)
        return cur_clean, cur_clean, known, "appended"

    # 1. Exact match with bottom watermark
    if cur_t == bot_t:
        return [], bot_clean, known, "unchanged"

    # 2. Window shrink / contiguous slice inside bottom watermark
    if _is_contiguous_subseq(cur_t, bot_t):
        return [], bot_clean, known, "window_shrunk"

    # 3. Reorder of already-known messages (no message exceeds its known count)
    cur_counts = collections.Counter(_key_str(t) for t in cur_t)
    if all(cnt <= int(known.get(k_str, 0)) for k_str, cnt in cur_counts.items()):
        return [], bot_clean, known, "reordered_known"

    # 4. Normal append / downward scroll extending bottom watermark:
    #    longest suffix of bot_t matching a prefix of cur_t, WITH strictly new tail elements
    max_ov = min(len(bot_t), len(cur_t))
    for k in range(max_ov, 0, -1):
        if bot_t[-k:] == cur_t[:k]:
            new_tail = cur_clean[k:]
            for k_str, cnt in cur_counts.items():
                known[k_str] = max(int(known.get(k_str, 0)), cnt)
            if not new_tail:
                return [], bot_clean, known, "unchanged"
            return new_tail, cur_clean, known, "appended"

    # 5. Upward scroll into older history: prefix of bot_t matches suffix of cur_t (e.g. [B,C] -> [A,B])!
    for k in range(max_ov, 0, -1):
        if bot_t[:k] == cur_t[-k:]:
            for k_str, cnt in cur_counts.items():
                known[k_str] = max(int(known.get(k_str, 0)), cnt)
            return [], bot_clean, known, "scrolled_up_history"

    # 6. Completely disjoint viewport with unknown messages -> uncertain jump, do NOT guess!
    return [], bot_clean, known, "uncertain_jump"


def load_pending_outbox(data_dir: Path | None = None) -> dict:
    base = data_dir or DATA_DIR
    p = base / "qq_pending_outbox.json"
    if p.exists():
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(d, dict):
                return d
        except Exception:
            pass
    return {}


def save_pending_outbox(outbox: dict, data_dir: Path | None = None) -> None:
    base = data_dir or DATA_DIR
    p = base / "qq_pending_outbox.json"
    if not outbox:
        p.unlink(missing_ok=True)
    else:
        atomic_write_json(p, outbox)


class QQBackend(Protocol):
    def check_permissions(self) -> dict: ...
    def observe_chat(self, expected_remark: str) -> dict: ...
    def send_text(self, text: str, expected_remark: str) -> dict: ...


class LiveQQMacBackend:
    """Real macOS QQ backend driven by AXUIElement via brain/mac_ax_helper.swift (zero hardcoded coordinates)."""

    HELPER_PATH = Path(__file__).resolve().parent / "mac_ax_helper.swift"

    def check_permissions(self) -> dict:
        return mac_ui_bridge.check_macos_permissions()

    def _run_helper(self, args: list[str], timeout: float = 12.0) -> dict:
        perms = self.check_permissions()
        if not perms.get("accessibility_trusted"):
            return {
                "ok": False,
                "execution_status": "permission_missing",
                "permissions": perms,
                "error": "AXIsProcessTrusted() is False; grant macOS Accessibility permission to the running app.",
            }
        try:
            proc = subprocess.run(
                ["/usr/bin/swift", str(self.HELPER_PATH)] + args,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
            raw = proc.stdout.strip()
            if not raw:
                return {"ok": False, "execution_status": "ax_helper_error", "error": proc.stderr.strip()[:240] or f"exit {proc.returncode}"}
            return json.loads(raw.splitlines()[-1])
        except subprocess.TimeoutExpired:
            return {"ok": False, "execution_status": "timeout", "error": "mac_ax_helper.swift timed out"}
        except Exception as exc:
            return {"ok": False, "execution_status": "ax_helper_error", "error": f"{type(exc).__name__}: {exc}"}

    def peek_chat(self, expected_remark: str, account_hint: str = "") -> dict:
        """Pure non-activating, zero-focus-stealing background perception probe."""
        cmd = ["qq-peek", "--remark", expected_remark]
        if account_hint:
            cmd += ["--account-hint", account_hint]
        return self._run_helper(cmd, timeout=8.0)

    def observe_chat(self, expected_remark: str, account_hint: str = "", select_if_unselected: bool = True, focus_editor: bool = False) -> dict:
        cmd = ["qq-observe", "--remark", expected_remark]
        if account_hint:
            cmd += ["--account-hint", account_hint]
        if select_if_unselected:
            cmd.append("--select")
        if focus_editor:
            cmd.append("--focus-editor")
        return self._run_helper(cmd, timeout=12.0)

    def send_text(self, text: str, expected_remark: str, account_hint: str = "") -> dict:
        cmd = ["qq-send", "--remark", expected_remark, "--text", text]
        if account_hint:
            cmd += ["--account-hint", account_hint]
        return self._run_helper(cmd, timeout=12.0)


def _self_same_count(messages: list[dict], text: str) -> int:
    target = text.strip()
    return sum(1 for m in messages if str(m.get("sender", "")).lower() == "self" and str(m.get("text", "")).strip() == target)


def _self_msg_signatures(messages: list[dict], text: str) -> collections.Counter:
    target = text.strip()
    c: collections.Counter = collections.Counter()
    for m in messages:
        if str(m.get("sender", "")).lower() == "self" and str(m.get("text", "")).strip() == target:
            c[(target, str(m.get("ts", "")).strip(), str(m.get("id", "")).strip())] += 1
    return c


def _verify_chat_observation(obs: dict, binding: dict, require_empty_editor: bool = False) -> tuple[bool, str, str]:
    if not obs.get("ok"):
        return False, str(obs.get("execution_status", "observe_failed")), str(obs.get("error", "QQ observe failed"))
    if not obs.get("own_account"):
        return False, "account_mismatch", "QQ account is not verified as Kuangquanshui's own account"
    if obs.get("is_group_chat"):
        return False, "group_chat_blocked", "Refusing to operate in a group chat"
    if obs.get("duplicate_contact_match") or obs.get("chat_target_ambiguous"):
        return False, "contact_unverified", "Ambiguous or duplicate contact remark detected"
    expected_remark = str(binding.get("owner_remark", "")).strip()
    if not expected_remark or str(obs.get("contact_remark", "")).strip() != expected_remark:
        return False, "contact_unverified", "Active chat does not match bound private owner contact"
    if require_empty_editor:
        if not obs.get("window_focused"):
            return False, "focus_lost", "QQ chat window/editor does not have focus"
        if str(obs.get("editor_text", "")).strip():
            return False, "draft_preserved", "Input box already contains draft text; refusing to overwrite"
    return True, "verified", ""


def qq_defer_or_silence(
    mode: str = "defer",
    defer_minutes: float = 10.0,
    reason: str = "",
    decision_id: str = "",
    data_dir: Path | None = None,
) -> dict:
    """
    Records Kuangquanshui's explicit autonomous choice to defer checking/replying to QQ
    or stay silent on pending events — persisted across heartbeats and restarts.
    """
    base = data_dir or DATA_DIR
    m = str(mode).strip().lower()
    if m not in ("defer", "silence"):
        return {"ok": False, "execution_status": "invalid_mode", "error": "mode must be 'defer' or 'silence'"}
    now_dt = datetime.datetime.now()
    revisit_iso = (now_dt + datetime.timedelta(minutes=max(1.0, min(float(defer_minutes), 180.0)))).isoformat(timespec="seconds") if m == "defer" else ""
    with _qq_state_lock(base):
        events = load_perception_events(base)
        updated_ids = []
        for ev in events:
            if ev.get("source") == "qq_private_dm" and ev.get("status") in ("pending", "model_deferred"):
                ev["status"] = "model_deferred" if m == "defer" else "model_silenced"
                ev["decision_id"] = decision_id
                ev["defer_reason"] = str(reason)[:160]
                if m == "defer":
                    ev["revisit_after"] = revisit_iso
                ev["updated_at"] = _now_iso()
                updated_ids.append(ev.get("event_id", ""))
        if updated_ids:
            save_perception_events(events, base)
    return {
        "ok": True,
        "execution_status": "model_deferred" if m == "defer" else "model_silenced",
        "updated_event_ids": updated_ids,
        "revisit_after": revisit_iso,
        "reason": str(reason)[:160],
    }


def qq_perceive_background(
    autonomy_paused: bool = False,
    backend: QQBackend | None = None,
    data_dir: Path | None = None,
) -> dict:
    """
    Lightweight, non-activating background perception for QQ private DM.
    NEVER activates QQ, NEVER clicks any row, NEVER steals focus, NEVER marks unread as read.
    Supports: active_dm_open, other_chat_selected (sidebar unread/preview), and minimized_with_dock_badge.
    Also revisits due 'model_deferred' events and merges subsequent incoming messages cleanly.
    """
    base = data_dir or DATA_DIR
    ctrl = mac_ui_bridge.get_automation_control(base)
    binding = load_qq_binding(base)
    if autonomy_paused or ctrl.get("paused") or ctrl.get("owner_takeover") or binding.get("paused"):
        return {"ok": False, "execution_status": "paused_or_takeover", "new_event": False}
    if not binding.get("enabled") or not str(binding.get("owner_remark", "")).strip():
        return {"ok": False, "execution_status": "binding_not_configured", "new_event": False}

    # 1. Check if any previously model_deferred event has reached its revisit_after time
    revisited_event = None
    now_iso = _now_iso()
    with _qq_state_lock(base):
        events_pre = load_perception_events(base)
        revisit_changed = False
        for ev in events_pre:
            if ev.get("source") == "qq_private_dm" and ev.get("status") == "model_deferred":
                due = str(ev.get("revisit_after", "")).strip()
                if due and now_iso >= due:
                    ev["status"] = "pending"
                    ev["revisit_due"] = True
                    ev["revisited_at"] = now_iso
                    revisited_event = dict(ev)
                    revisit_changed = True
        if revisit_changed:
            save_perception_events(events_pre, base)

    be = backend or LiveQQMacBackend()
    account_hint = str(binding.get("account_hint", "")).strip()
    if hasattr(be, "peek_chat"):
        peek = be.peek_chat(binding["owner_remark"], account_hint=account_hint)
    else:
        peek = be.observe_chat(binding["owner_remark"], account_hint=account_hint)

    win_state = str(peek.get("qq_window_state", "active_dm_open"))
    dock_unread = int(peek.get("dock_unread_count", 0))
    if not peek.get("ok") and not (win_state == "minimized_with_dock_badge" and dock_unread > 0):
        if revisited_event:
            return {"ok": True, "execution_status": "deferred_revisit_due", "qq_window_state": win_state, "new_event": True, "event": revisited_event}
        return {"ok": False, "execution_status": str(peek.get("execution_status", "peek_unverified")), "qq_window_state": win_state, "new_event": False}

    if peek.get("ok") and not peek.get("own_account") and win_state != "minimized_with_dock_badge":
        return {"ok": False, "execution_status": "account_mismatch", "qq_window_state": win_state, "new_event": False}

    unread_badge = int(peek.get("sidebar_unread_count", 0))
    sidebar_preview = str(peek.get("sidebar_preview", "")).strip()

    with _qq_state_lock(base):
        state = load_qq_state(base)
        events = load_perception_events(base)
        detected_kind = ""
        detected_count = 0
        dedup_sig = ""

        if win_state == "minimized_with_dock_badge" and dock_unread > 0:
            detected_kind = "dock_unread_badge_detected"
            detected_count = dock_unread
            dedup_sig = _msg_hash("dock_badge", "QQ", str(dock_unread))
        elif win_state == "active_dm_open" and not peek.get("is_group_chat") and str(peek.get("contact_remark", "")).strip() == binding["owner_remark"]:
            messages = [m for m in peek.get("recent_messages", []) if str(m.get("text", "")).strip()]
            if not state.get("baseline_initialized"):
                state["baseline_initialized"] = True
                clean_norm = [{"sender": _msg_tuple(m)[0], "text": _msg_tuple(m)[1], "ts": str(m.get("ts", "")).strip()} for m in messages]
                state["bottom_messages"] = clean_norm
                state["last_messages"] = clean_norm
                state["known_counts"] = dict(collections.Counter(_key_str(_msg_tuple(m)) for m in messages))
                state["last_sidebar_preview"] = sidebar_preview
                state["last_sync_at"] = _now_iso()
                save_qq_state(state, base)
                return {"ok": True, "execution_status": "baseline_initialized", "qq_window_state": win_state, "new_event": False}

            bottom = state.get("bottom_messages") or state.get("last_messages") or []
            newly_added, _, _, _ = _extract_newly_added_messages(bottom, messages, state.get("known_counts"))
            new_owner = [m for m in newly_added if str(m.get("sender", "")).lower() == "owner"]
            if new_owner:
                detected_kind = "new_owner_message"
                detected_count = len(new_owner)
                dedup_sig = _msg_hash("owner_batch", "|".join(str(m.get("text", "")) for m in new_owner), str(len(messages)))
            elif unread_badge > 0:
                detected_kind = "unread_badge_detected"
                detected_count = unread_badge
                dedup_sig = _msg_hash("active_unread", sidebar_preview, str(unread_badge))
        elif unread_badge > 0 or (sidebar_preview and state.get("last_sidebar_preview") and sidebar_preview != state.get("last_sidebar_preview")):
            detected_kind = "unread_badge_detected"
            detected_count = max(unread_badge, 1)
            dedup_sig = _msg_hash("sidebar", sidebar_preview, str(unread_badge))

        if not detected_kind:
            if revisited_event:
                return {"ok": True, "execution_status": "deferred_revisit_due", "qq_window_state": win_state, "new_event": True, "event": revisited_event}
            return {"ok": True, "execution_status": "no_new_activity", "qq_window_state": win_state, "new_event": False}

        # Deduplicate against already pending OR explicitly silenced/deferred events with the exact same dedup_sig
        matched_ev = next((e for e in events if e.get("dedup_sig") == dedup_sig and e.get("status") in ("pending", "model_deferred", "model_silenced")), None)
        if matched_ev is not None:
            st_code = "already_pending" if matched_ev.get("status") == "pending" else "already_tracked"
            return {"ok": True, "execution_status": st_code, "qq_window_state": win_state, "new_event": False}

        # If an earlier event is model_deferred and a BRAND-NEW message arrived, merge it cleanly instead of duplicating!
        deferred_ev = next((e for e in reversed(events) if e.get("source") == "qq_private_dm" and e.get("status") == "model_deferred"), None)
        if deferred_ev is not None:
            deferred_ev["message_count"] = int(deferred_ev.get("message_count", 0)) + detected_count
            deferred_ev["dedup_sig"] = dedup_sig
            deferred_ev["qq_window_state"] = win_state
            deferred_ev["status"] = "pending"
            deferred_ev["merged_at"] = _now_iso()
            save_perception_events(events, base)
            return {"ok": True, "execution_status": "merged_into_deferred", "qq_window_state": win_state, "new_event": True, "event": deferred_ev}

        ev = {
            "event_id": "ev_" + datetime.datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + dedup_sig[:6],
            "source": "qq_private_dm",
            "kind": detected_kind,
            "qq_window_state": win_state,
            "message_count": detected_count,
            "dedup_sig": dedup_sig,
            "status": "pending",
            "detected_at": _now_iso(),
        }
        events.append(ev)
        save_perception_events(events, base)
        return {"ok": True, "execution_status": "perceived_new_event", "qq_window_state": win_state, "new_event": True, "event": ev}


def qq_observe_and_sync(
    autonomy_paused: bool = False,
    silent_active: bool = False,
    decision_id: str = "",
    auto_dispatch_reply: bool = True,
    backend: QQBackend | None = None,
    data_dir: Path | None = None,
    workspace_root: Path | None = None,
    llm_callable=None,
    forward_to_dialogue: bool = True,
) -> dict:
    """
    Observes the verified QQ 1-on-1 private chat with scroll-safe diff, resolves any pending
    unknown_outcome outbox ONLY if self bubble count strictly increased above pre-send baseline,
    imports genuinely new owner messages, and (when auto_dispatch_reply=True and LLM chooses should_reply=True)
    actually dispatches the reply to the SAME verified QQ private DM with full state tracking!
    """
    base = data_dir or DATA_DIR
    ctrl = mac_ui_bridge.get_automation_control(base)
    binding = load_qq_binding(base)
    if autonomy_paused or ctrl.get("paused") or ctrl.get("owner_takeover") or binding.get("paused"):
        return {"ok": False, "execution_status": "paused_or_takeover", "error": "QQ bridge is paused or under owner takeover"}
    if not binding.get("enabled") or not str(binding.get("owner_remark", "")).strip():
        return {"ok": False, "execution_status": "binding_not_configured", "error": "Private QQ owner binding not configured"}

    be = backend or LiveQQMacBackend()
    account_hint = str(binding.get("account_hint", "")).strip()
    try:
        obs = be.observe_chat(binding["owner_remark"], account_hint=account_hint)
    except TypeError:
        obs = be.observe_chat(binding["owner_remark"])
    ok_v, code, err = _verify_chat_observation(obs, binding, require_empty_editor=False)
    if not ok_v:
        mac_ui_bridge.record_ui_skill("QQ", "observe_chat", "verified_owner_dm", False, "", f"{code}: {err}", data_dir=base)
        return {"ok": False, "execution_status": code, "error": err, "permissions": obs.get("permissions")}

    state = load_qq_state(base)
    messages = [m for m in obs.get("recent_messages", []) if str(m.get("text", "")).strip()]

    # Resolve pending unknown_outcome / attempted outbox ONLY if self bubble count strictly increased above pre-send baseline!
    pending = load_pending_outbox(base)
    resolved_pending = None
    if pending and pending.get("status") in ("attempted", "unknown_outcome"):
        pending_text = str(pending.get("text", "")).strip()
        pre_cnt = int(pending.get("pre_self_same_count", 0))
        cur_cnt = _self_same_count(messages, pending_text)
        if cur_cnt > pre_cnt and not obs.get("send_error_visible"):
            resolved_pending = {**pending, "status": "ui_confirmed_sent", "recipient_read": "unknown", "resolved_at": _now_iso()}
            save_pending_outbox({}, base)

    # First-time connection ONLY establishes baseline, NEVER treats old visible history as new!
    if not state.get("baseline_initialized"):
        clean_norm = [{"sender": _msg_tuple(m)[0], "text": _msg_tuple(m)[1], "ts": str(m.get("ts", "")).strip()} for m in messages]
        state["baseline_initialized"] = True
        state["bottom_messages"] = clean_norm
        state["last_messages"] = clean_norm
        state["known_counts"] = dict(collections.Counter(_key_str(_msg_tuple(m)) for m in messages))
        state["last_sync_at"] = _now_iso()
        save_qq_state(state, base)
        mac_ui_bridge.record_ui_skill("QQ", "observe_chat", "baseline_init", True, f"baseline_count={len(messages)}", data_dir=base)
        return {
            "ok": True,
            "execution_status": "baseline_initialized",
            "scroll_state": "baseline_initialized",
            "baseline_count": len(messages),
            "new_owner_messages_count": 0,
            "resolved_pending_outbox": resolved_pending,
            "dialogue_results": [],
            "reply_deliveries": [],
            "has_pending_unknown": bool(load_pending_outbox(base).get("status") == "unknown_outcome"),
        }

    bottom = state.get("bottom_messages") or state.get("last_messages") or []
    newly_added, new_bottom, new_known, scroll_state = _extract_newly_added_messages(
        bottom, messages, state.get("known_counts")
    )

    new_owner_msgs = []
    dialogue_results = []
    reply_deliveries = []
    reply_queue = load_reply_queue(base)

    for m in newly_added:
        sender = str(m.get("sender", "unknown")).strip().lower()
        text = str(m.get("text", "")).strip()
        ts_hint = str(m.get("ts", "")).strip()
        if sender != "owner" or not text:
            continue
        item = {
            "hash": _msg_hash(sender, text, ts_hint),
            "sender": "owner",
            "text": text,
            "is_quoted": bool(m.get("is_quoted", False)),
            "is_forwarded": bool(m.get("is_forwarded", False)),
            "ts": ts_hint or _now_iso(),
        }
        new_owner_msgs.append(item)
        if forward_to_dialogue:
            d_res = dialogue_projects.process_owner_message(
                text,
                data_dir=base,
                workspace_root=workspace_root,
                llm_callable=llm_callable,
                extra_context={
                    "channel": "qq_private_dm",
                    "is_quoted": item["is_quoted"],
                    "is_forwarded": item["is_forwarded"],
                },
            )
            ai_reply_text = str((d_res.get("ai_reply") or {}).get("text", "")).strip()
            should_reply = bool(ai_reply_text)
            delivery_record = {
                "timestamp": _now_iso(),
                "decision_id": decision_id,
                "source_channel": "qq_private_dm",
                "incoming_hash": item["hash"],
                "classification": d_res.get("classification", ""),
                "should_reply": should_reply,
                "status": "drafted" if should_reply else "silenced_or_no_reply",
                "qq_delivery": None,
            }
            if should_reply and auto_dispatch_reply:
                delivery_record["status"] = "queued_for_send"
                send_res = qq_send_message(
                    ai_reply_text,
                    decision_id=decision_id,
                    silent_active=silent_active,
                    autonomy_paused=autonomy_paused,
                    backend=be,
                    data_dir=base,
                    log_to_dialogue=False,  # Already recorded in dialogue_inbox by process_owner_message
                )
                delivery_record["status"] = str(send_res.get("execution_status", "failed"))
                delivery_record["qq_delivery"] = send_res
            reply_queue.append(delivery_record)
            reply_deliveries.append(delivery_record)
            dialogue_results.append({
                "ok": d_res.get("ok"),
                "classification": d_res.get("classification"),
                "project_action": d_res.get("project_action"),
                "reply_delivery_status": delivery_record["status"],
            })

    if reply_deliveries:
        save_reply_queue(reply_queue, base)

    # Determine honest perception event resolution status (never mark handled if send failed or unknown!)
    event_final_status = "handled"
    if reply_deliveries:
        last_d = reply_deliveries[-1]
        if last_d["status"] == "ui_confirmed_sent":
            event_final_status = "model_replied_ui_confirmed"
        elif last_d["status"] == "silenced_or_no_reply":
            event_final_status = "model_silenced"
        elif last_d["status"] in ("unknown_outcome", "failed", "focus_lost", "draft_preserved", "paused_or_takeover"):
            event_final_status = "delivery_pending_or_failed"

    # CRITICAL FIX (Round 33 #3): Re-load latest qq_state under file lock AFTER nested qq_send_message
    # so we NEVER overwrite sent_count or seen_hashes with the stale pre-send dict!
    with _qq_state_lock(base):
        events = load_perception_events(base)
        changed_ev = False
        for ev in events:
            if ev.get("source") == "qq_private_dm" and ev.get("status") == "pending":
                ev["status"] = event_final_status
                ev["handled_at"] = _now_iso()
                ev["decision_id"] = decision_id
                changed_ev = True
        if changed_ev:
            save_perception_events(events, base)

        latest_state = load_qq_state(base)
        final_bottom = [{"sender": _msg_tuple(m)[0], "text": _msg_tuple(m)[1], "ts": str(m.get("ts", "")).strip()} for m in new_bottom]
        final_known = dict(new_known)
        for rd in reply_deliveries:
            if rd.get("status") == "ui_confirmed_sent" and rd.get("qq_delivery", {}).get("sent_text"):
                stxt = str(rd["qq_delivery"]["sent_text"]).strip()
                if stxt:
                    final_bottom.append({"sender": "self", "text": stxt, "ts": ""})
                    k_self = _key_str(("self", stxt))
                    final_known[k_self] = int(final_known.get(k_self, 0)) + 1
        latest_state["bottom_messages"] = final_bottom
        latest_state["last_messages"] = final_bottom
        latest_state["known_counts"] = final_known
        latest_state["last_sync_at"] = _now_iso()
        save_qq_state(latest_state, base)
    mac_ui_bridge.record_ui_skill("QQ", "observe_chat", "verified_owner_dm", True, f"scroll={scroll_state} new_owner={len(new_owner_msgs)}", data_dir=base)
    return {
        "ok": True,
        "execution_status": "observed",
        "scroll_state": scroll_state,
        "new_owner_messages_count": len(new_owner_msgs),
        "resolved_pending_outbox": resolved_pending,
        "dialogue_results": dialogue_results,
        "reply_deliveries": reply_deliveries,
        "has_pending_unknown": bool(load_pending_outbox(base).get("status") == "unknown_outcome"),
    }


def qq_send_message(
    text: str,
    decision_id: str = "",
    silent_active: bool = False,
    autonomy_paused: bool = False,
    backend: QQBackend | None = None,
    data_dir: Path | None = None,
    log_to_dialogue: bool = True,
) -> dict:
    """
    Sends a text message strictly in the verified 1-on-1 owner QQ DM with:
      - Pause / takeover / busy / DND / silence checks
      - Pending unknown_outcome / attempted resend lock (prevents blind resend after timeout or restart!)
      - Pre-send re-verification + pre-send message baseline snapshot (prevents old same-text bubble false positive!)
      - Post-send re-verification of SAME account, SAME private DM, and strictly NEW self-authored bubble
    """
    base = data_dir or DATA_DIR
    ctrl = mac_ui_bridge.get_automation_control(base)
    binding = load_qq_binding(base)
    presence = dialogue_projects.get_owner_presence(base)

    if autonomy_paused or ctrl.get("paused") or ctrl.get("owner_takeover") or binding.get("paused"):
        return {"ok": False, "execution_status": "paused_or_takeover", "error": "Paused or owner takeover active"}
    if silent_active:
        return {"ok": False, "execution_status": "silent_respected", "error": "Character is in silent mode"}
    if presence.get("mode") in ("busy", "dnd"):
        return {"ok": False, "execution_status": f"deferred_owner_{presence.get('mode')}", "error": f"Owner is {presence.get('mode')}"}
    if not binding.get("enabled") or not str(binding.get("owner_remark", "")).strip():
        return {"ok": False, "execution_status": "binding_not_configured", "error": "Private QQ owner binding not configured"}

    # Anti-blind-resend lock across restarts
    pending = load_pending_outbox(base)
    if pending and pending.get("status") in ("attempted", "unknown_outcome"):
        return {
            "ok": False,
            "execution_status": "blocked_pending_unknown_outcome",
            "pending_outbox": pending,
            "error": "Previous QQ send outcome is unknown; re-observe chat before sending again.",
        }

    msg_text = str(text).strip()
    max_len = int(binding.get("max_text_len", 120))
    if not (1 <= len(msg_text) <= max_len) or FORBIDDEN_TEXT_RE.search(msg_text):
        return {"ok": False, "execution_status": "text_rejected", "error": "Message violates safety or length policy"}

    be = backend or LiveQQMacBackend()
    account_hint = str(binding.get("account_hint", "")).strip()
    # 1. Pre-send re-verification + baseline snapshot (with account_hint & focus_editor!)
    try:
        pre_obs = be.observe_chat(binding["owner_remark"], account_hint=account_hint, focus_editor=True)
    except TypeError:
        try:
            pre_obs = be.observe_chat(binding["owner_remark"], account_hint=account_hint)
        except TypeError:
            pre_obs = be.observe_chat(binding["owner_remark"])
    ok_v, code, err = _verify_chat_observation(pre_obs, binding, require_empty_editor=True)
    if not ok_v:
        mac_ui_bridge.record_ui_skill("QQ", "send_message", "pre_send_verify", False, "", f"{code}: {err}", data_dir=base)
        return {"ok": False, "execution_status": code, "error": err, "permissions": pre_obs.get("permissions")}

    pre_msgs = list(pre_obs.get("recent_messages", []))
    pre_same_cnt = _self_same_count(pre_msgs, msg_text)
    pre_sigs = _self_msg_signatures(pre_msgs, msg_text)

    # 2. Persist drafted -> attempted with baseline BEFORE clicking send
    outbox = {
        "decision_id": decision_id,
        "text": msg_text,
        "text_hash": _msg_hash("self", msg_text),
        "pre_self_same_count": pre_same_cnt,
        "pre_total_count": len(pre_msgs),
        "status": "attempted",
        "timestamp": _now_iso(),
    }
    save_pending_outbox(outbox, base)

    # 3. Attempt send (passing account_hint!)
    try:
        try:
            send_res = be.send_text(msg_text, binding["owner_remark"], account_hint=account_hint)
        except TypeError:
            send_res = be.send_text(msg_text, binding["owner_remark"])
    except Exception as exc:
        outbox["status"] = "unknown_outcome"
        outbox["error"] = f"{type(exc).__name__}: {exc}"
        save_pending_outbox(outbox, base)
        return {"ok": False, "execution_status": "unknown_outcome", "outbox": outbox, "error": outbox["error"]}

    if not send_res.get("ok"):
        st_code = str(send_res.get("execution_status", "failed"))
        if st_code in ("timeout", "focus_lost", "unknown_outcome"):
            outbox["status"] = "unknown_outcome"
            outbox["error"] = str(send_res.get("error", st_code))
            save_pending_outbox(outbox, base)
            mac_ui_bridge.record_ui_skill("QQ", "send_message", "send_attempt", False, "", f"unknown_outcome: {st_code}", data_dir=base)
            return {"ok": False, "execution_status": "unknown_outcome", "outbox": outbox, "error": outbox["error"]}
        save_pending_outbox({}, base)
        mac_ui_bridge.record_ui_skill("QQ", "send_message", "send_attempt", False, "", f"failed: {st_code}", data_dir=base)
        return {"ok": False, "execution_status": "failed", "error": str(send_res.get("error", st_code))}

    # 4. Post-send readback: re-verify SAME account & SAME private DM, and confirm STRICTLY NEW self bubble!
    try:
        post_obs = be.observe_chat(binding["owner_remark"], account_hint=account_hint)
    except TypeError:
        post_obs = be.observe_chat(binding["owner_remark"])
    ok_post, post_code, post_err = _verify_chat_observation(post_obs, binding, require_empty_editor=False)
    if not ok_post:
        outbox["status"] = "unknown_outcome"
        outbox["error"] = f"Post-send verification failed ({post_code}): {post_err}"
        save_pending_outbox(outbox, base)
        return {"ok": False, "execution_status": "unknown_outcome", "outbox": outbox, "error": outbox["error"]}
    if post_obs.get("send_error_visible"):
        save_pending_outbox({}, base)
        mac_ui_bridge.record_ui_skill("QQ", "send_message", "post_send_readback", False, "", "send_error_banner_visible", data_dir=base)
        return {"ok": False, "execution_status": "failed", "error": "QQ UI displayed a send failure indicator"}

    post_msgs = list(post_obs.get("recent_messages", []))
    post_same_cnt = _self_same_count(post_msgs, msg_text)
    post_sigs = _self_msg_signatures(post_msgs, msg_text)
    has_new_sig = any(post_sigs[k] > pre_sigs[k] for k in post_sigs)
    if not (post_same_cnt > pre_same_cnt or has_new_sig):
        outbox["status"] = "unknown_outcome"
        outbox["error"] = "No newly added self bubble detected compared to pre-send baseline"
        save_pending_outbox(outbox, base)
        return {"ok": False, "execution_status": "unknown_outcome", "outbox": outbox, "error": outbox["error"]}

    # Confirmed NEW bubble in UI! Clear pending lock, record seen hash & sent_count under lock
    with _qq_state_lock(base):
        save_pending_outbox({}, base)
        state = load_qq_state(base)
        seen = list(state.get("seen_hashes", []))
        seen.append(_msg_hash("self", msg_text))
        state["seen_hashes"] = seen
        state["sent_count"] = int(state.get("sent_count", 0)) + 1
        state["last_sync_at"] = _now_iso()
        save_qq_state(state, base)
    if log_to_dialogue:
        dialogue_projects.send_ai_message(
            msg_text,
            kind="chat",
            decision_id=decision_id,
            respect_presence=False,
            data_dir=base,
        )
    mac_ui_bridge.record_ui_skill("QQ", "send_message", "post_send_readback", True, "ui_confirmed_sent", data_dir=base)
    return {
        "ok": True,
        "execution_status": "ui_confirmed_sent",
        "recipient_read": "unknown",
        "pre_self_same_count": pre_same_cnt,
        "post_self_same_count": post_same_cnt,
        "sent_text": msg_text,
        "text_hash": outbox["text_hash"],
        "decision_id": decision_id,
    }


def main() -> None:
    import argparse
    parser = argparse.ArgumentParser(description="矿泉水的家 · QQ 私聊感知与同步桥")
    parser.add_argument("--perceive", action="store_true", help="非激活后台只读感知新消息/未读角标")
    parser.add_argument("--data-dir", type=str, default="")
    args = parser.parse_args()
    dd = Path(args.data_dir) if args.data_dir else None
    if args.perceive:
        print(json.dumps(qq_perceive_background(data_dir=dd), ensure_ascii=False))


if __name__ == "__main__":
    main()
