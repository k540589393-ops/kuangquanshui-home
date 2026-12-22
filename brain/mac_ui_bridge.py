#!/usr/bin/env python3
"""
《矿泉水的家》通用 macOS 软件观察与操作桥 (Generic Mac UI Automation Bridge)

设计原则：
  - 优先核验真实 macOS TCC 权限（Accessibility / Automation / ScreenCapture），缺失时明确汇报缺项与系统设置路径，绝不挂起、绝不伪造成功、绝不擅自修改系统权限。
  - 严格限制在白名单应用（QQ、TextEdit）与矿泉水独立工作区（~/Documents/Kuangquanshui/workspace/）内，支持一键暂停与主人接管（data/mac_automation_control.json）。
  - 每次操作遵循「观察 → 校验前置条件 → 执行 → 重新观察回读」闭环，只记录脱敏的操作经验（data/mac_ui_skills.jsonl），绝不保存私聊原文、联系人或凭据。
"""
from __future__ import annotations

import ctypes
import datetime
import json
import subprocess
from pathlib import Path
from typing import Protocol

import mac_workspace
from home_storage import atomic_write_json

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
ALLOWED_APPS = frozenset({"QQ", "TextEdit"})


def _now_iso() -> str:
    return datetime.datetime.now().isoformat(timespec="seconds")


def get_automation_control(data_dir: Path | None = None) -> dict:
    base = data_dir or DATA_DIR
    p = base / "mac_automation_control.json"
    if p.exists():
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(d, dict):
                return d
        except Exception:
            pass
    return {"paused": False, "owner_takeover": False, "updated_at": ""}


def set_automation_control(
    paused: bool | None = None,
    owner_takeover: bool | None = None,
    data_dir: Path | None = None,
) -> dict:
    base = data_dir or DATA_DIR
    cur = get_automation_control(base)
    if paused is not None:
        cur["paused"] = bool(paused)
    if owner_takeover is not None:
        cur["owner_takeover"] = bool(owner_takeover)
    cur["updated_at"] = _now_iso()
    atomic_write_json(base / "mac_automation_control.json", cur)
    return {"ok": True, "control": cur}


def check_macos_permissions(timeout: float = 2.0) -> dict:
    """Non-blocking probe of real macOS TCC permissions required for UI automation."""
    ax_trusted = False
    screen_ok = False
    try:
        app_services = ctypes.cdll.LoadLibrary(
            "/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices"
        )
        app_services.AXIsProcessTrusted.restype = ctypes.c_bool
        ax_trusted = bool(app_services.AXIsProcessTrusted())
    except Exception:
        ax_trusted = False

    try:
        cg = ctypes.cdll.LoadLibrary(
            "/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics"
        )
        cg.CGPreflightScreenCaptureAccess.restype = ctypes.c_bool
        screen_ok = bool(cg.CGPreflightScreenCaptureAccess())
    except Exception:
        screen_ok = False

    automation_ok = False
    automation_detail = ""
    try:
        r = subprocess.run(
            ["osascript", "-e", 'tell application "System Events" to get name of first process whose frontmost is true'],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        automation_ok = r.returncode == 0
        automation_detail = (r.stdout.strip() if automation_ok else r.stderr.strip())[:160]
    except subprocess.TimeoutExpired:
        automation_ok = False
        automation_detail = "AppleEvent to System Events timed out (Automation permission not granted)"
    except Exception as exc:
        automation_ok = False
        automation_detail = f"{type(exc).__name__}: {exc}"

    missing = []
    if not ax_trusted:
        missing.append("macOS 辅助功能 (Accessibility)：系统设置 → 隐私与安全性 → 辅助功能，允许当前终端/Godot/Python 进程")
    if not automation_ok:
        missing.append("macOS 自动化 (Automation)：系统设置 → 隐私与安全性 → 自动化，允许控制 System Events 与目标应用")

    return {
        "ok": ax_trusted and automation_ok,
        "accessibility_trusted": ax_trusted,
        "automation_granted": automation_ok,
        "automation_detail": automation_detail,
        "screen_capture_granted": screen_ok,
        "missing_permissions": missing,
    }


def record_ui_skill(
    app: str,
    action: str,
    precondition: str,
    ok: bool,
    outcome_summary: str,
    failure_reason: str = "",
    data_dir: Path | None = None,
) -> dict:
    """Saves sanitized Mac app operation experience (zero chat text, zero contacts, zero secrets)."""
    base = data_dir or DATA_DIR
    path = base / "mac_ui_skills.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    entry = {
        "timestamp": _now_iso(),
        "app": str(app)[:32],
        "action": str(action)[:48],
        "precondition": str(precondition)[:120],
        "ok": bool(ok),
        "outcome": str(outcome_summary)[:160],
        "failure_reason": str(failure_reason)[:160],
    }
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry


class MacUIBackend(Protocol):
    def check_permissions(self) -> dict: ...
    def observe_app(self, app_name: str) -> dict: ...
    def textedit_write_and_reopen(self, file_path: Path, content: str) -> dict: ...


class LiveMacOSBackend:
    """Real macOS backend using TCC checks + osascript / AXUIElement."""

    def check_permissions(self) -> dict:
        return check_macos_permissions()

    def observe_app(self, app_name: str) -> dict:
        if app_name not in ALLOWED_APPS:
            return {"ok": False, "error": f"App not allowlisted: {app_name}"}
        perms = self.check_permissions()
        if not perms["ok"]:
            return {
                "ok": False,
                "execution_status": "permission_missing",
                "permissions": perms,
                "error": "Missing required macOS Accessibility/Automation permissions",
            }
        script = (
            f'tell application "System Events"\n'
            f'  if not (exists process "{app_name}") then return "NOT_RUNNING"\n'
            f'  tell process "{app_name}"\n'
            f'    set winNames to name of every window\n'
            f'    set isFront to frontmost\n'
            f'    return (isFront as text) & "||" & (winNames as text)\n'
            f'  end tell\n'
            f'end tell'
        )
        try:
            r = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=4.0)
            if r.returncode != 0:
                return {"ok": False, "execution_status": "osascript_error", "error": r.stderr.strip()[:200]}
            out = r.stdout.strip()
            if out == "NOT_RUNNING":
                return {"ok": True, "app": app_name, "running": False, "frontmost": False, "windows": []}
            parts = out.split("||", 1)
            front = parts[0].strip().lower() == "true"
            wins = [w.strip() for w in (parts[1] if len(parts) > 1 else "").split(",") if w.strip()]
            return {"ok": True, "app": app_name, "running": True, "frontmost": front, "windows": wins}
        except subprocess.TimeoutExpired:
            return {"ok": False, "execution_status": "timeout", "error": "osascript observe timed out"}

    def textedit_write_and_reopen(self, file_path: Path, content: str) -> dict:
        # TextEdit document creation/save/close/reopen uses AppleEvents (Automation), not AXUIElement.
        perms = self.check_permissions()
        if not perms.get("automation_granted"):
            return {
                "ok": False,
                "execution_status": "permission_missing",
                "permissions": perms,
                "error": "Missing required macOS Automation permission for TextEdit",
            }
        esc_path = str(file_path.resolve()).replace('"', '\\"')
        esc_text = content.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
        script = (
            'tell application "TextEdit"\n'
            '  set doc to make new document\n'
            f'  set text of doc to "{esc_text}"\n'
            f'  save doc in POSIX file "{esc_path}"\n'
            '  close doc saving no\n'
            f'  set doc2 to open POSIX file "{esc_path}"\n'
            '  set readBack to text of doc2\n'
            '  close doc2 saving no\n'
            '  return readBack\n'
            'end tell'
        )
        try:
            r = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=10.0)
            if r.returncode != 0:
                return {"ok": False, "execution_status": "osascript_error", "error": r.stderr.strip()[:200]}
            readback = r.stdout.strip()
            return {
                "ok": readback == content.strip(),
                "execution_status": "verified_reopened" if readback == content.strip() else "readback_mismatch",
                "readback_len": len(readback),
                "real_app": "TextEdit",
            }
        except subprocess.TimeoutExpired:
            return {"ok": False, "execution_status": "timeout", "error": "TextEdit automation timed out"}


def observe_mac_app(
    app_name: str,
    backend: MacUIBackend | None = None,
    data_dir: Path | None = None,
) -> dict:
    base = data_dir or DATA_DIR
    ctrl = get_automation_control(base)
    if ctrl.get("paused") or ctrl.get("owner_takeover"):
        return {
            "ok": False,
            "execution_status": "paused_or_takeover",
            "control": ctrl,
            "error": "Mac UI automation is paused or under owner takeover.",
        }
    if app_name not in ALLOWED_APPS:
        return {"ok": False, "execution_status": "app_not_allowed", "error": f"App not in allowlist: {app_name}"}
    be = backend or LiveMacOSBackend()
    res = be.observe_app(app_name)
    record_ui_skill(
        app=app_name,
        action="observe_app",
        precondition="allowlisted_app_and_not_paused",
        ok=bool(res.get("ok")),
        outcome_summary=f"running={res.get('running')} frontmost={res.get('frontmost')}" if res.get("ok") else "",
        failure_reason=str(res.get("error", "")) if not res.get("ok") else "",
        data_dir=base,
    )
    return res


def textedit_workspace_transfer(
    rel_filename: str,
    content: str,
    workspace_root: Path | None = None,
    backend: MacUIBackend | None = None,
    data_dir: Path | None = None,
) -> dict:
    """
    Second low-risk Mac app transfer check: creates, saves, closes, and re-opens
    a text document strictly inside Kuangquanshui's independent workspace via TextEdit.
    """
    base = data_dir or DATA_DIR
    ctrl = get_automation_control(base)
    if ctrl.get("paused") or ctrl.get("owner_takeover"):
        return {"ok": False, "execution_status": "paused_or_takeover", "error": "Paused or owner takeover active"}
    ws_root = mac_workspace.ensure_workspace(workspace_root)
    target = mac_workspace._safe_resolve(ws_root, rel_filename, allow_tools=False)
    target.parent.mkdir(parents=True, exist_ok=True)
    be = backend or LiveMacOSBackend()
    res = be.textedit_write_and_reopen(target, content)
    record_ui_skill(
        app="TextEdit",
        action="create_save_reopen_doc",
        precondition="path_inside_independent_workspace",
        ok=bool(res.get("ok")),
        outcome_summary=str(res.get("execution_status", "")),
        failure_reason=str(res.get("error", "")) if not res.get("ok") else "",
        data_dir=base,
    )
    return {**res, "path": rel_filename}
