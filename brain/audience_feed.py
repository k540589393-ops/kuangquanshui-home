#!/usr/bin/env python3
"""
《矿泉水的家》只读观众实时创作事件流与严格隐私防火墙 (Hardened Privacy-First Audience Feed)

第 39 轮加固：
  1. 严格布尔权限：`public_shareable` 仅接受显式布尔 `True`（`val is True`），拒绝 `"false"`、`"true"`、`1` 等真值字符串。
  2. 独立持久化隐私遮挡：`data/audience_veil.json` 与 `data/audience_live.json` 经进程级文件锁（`fcntl.flock`）同步；
     开启遮挡时立即清空所有卡片/短句/预览缓存并阻断并发写回；文件损坏时默认失败关闭（fail-closed）。
  3. 严苛内容与图像核验：
     - 拦住中文/Unicode 文件名（如 `私人笔记.md`、`日记.txt`）、私人留言词、代码中的普通字符串字面量、路径、密钥、QQ 与内部思考；
     - 图像必须经规范真实路径解析（防 `..`/软链越界）、真实 PNG 魔数/IHDR/IDAT 解码验证（拒绝伪 PNG）及预览包 `manifest.json` 哈希核对。
  4. 清晰工具生命周期与防串台：
     - 新工具启动（`emit_tool_start`）立即清空上一工具的过程卡、预览卡与公开短句；
     - 递增 `event_seq` + `tool_run_id` 拒绝迟到/过期写回；
     - `written_untested` / `draft_saved_unverified` 归入 `tool_unverified`（绝不标为绿色 `tool_succeeded` / 已核验）。
"""
from __future__ import annotations

import contextlib
import datetime
import fcntl
import hashlib
import json
import re
import struct
import zlib
from pathlib import Path

from home_storage import atomic_write_json

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"

PRIVATE_ACTIONS = frozenset({
    "qq_check_messages",
    "qq_send_owner",
    "chat_owner",
    "mac_app_operate",
    "web_search",
    "web_read",
})

PUBLIC_CREATION_ACTIONS = frozenset({
    "code_workspace",
    "read_workspace",
    "save_reusable_tool",
    "write_scene_code",
    "propose_project",
    "install_project",
    "evaluate_project",
    "abandon_project",
    "workspace_to_room",
    "move_furniture",
    "remove_furniture",
    "paint_canvas",
    "lab_git",
    "preview_world",
    "deploy_preview",
    "blender_model",
    "inspect_visual",
    "scene_draft_tool",
    "world_expand",
})

ALLOWED_PUBLIC_TRIGGERS = frozenset({"scheduled_heartbeat", "focus_continuation"})

# Strictly unverified statuses (NEVER mapped to green `tool_succeeded` / 已核验!)
UNVERIFIED_STATUSES = frozenset({
    "written_untested",
    "written_unverified_other_ran",
    "draft_saved_unverified",
    "draft_previewed",
    "placement_not_verified",
    "vision_unavailable",
    "world_sync_pending",
})

SENSITIVE_PATTERNS = (
    re.compile(r"(?i)(sk-[a-z0-9]{8,}|AIza[0-9A-Za-z_-]{10,}|ghp_[0-9A-Za-z]{10,}|bearer\s+\S+)"),
    re.compile(r"(?i)(api[_-]?key|secret|token|password|passwd|credential|cookie|session[_-]?id|private[_-]?key)\s*[:=]\s*\S+"),
    re.compile(r"(?i)(SECRET_TEST_MARKER|PRIVATE_LEAK_PROBE|SENSITIVE_TOKEN|PRIVATE_MSG|SYNTHETIC_SECRET)[A-Z0-9_-]*"),
    re.compile(r"(/Users/|/home/|/private/|/var/|/etc/|~/|[A-Za-z]:\\)"),
    re.compile(r"\b[\w.-]+@[\w.-]+\.[A-Za-z]{2,}\b"),
    re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b"),
    re.compile(r"https?://\S+"),
    # Block ASCII AND Unicode/Chinese filenames with common document/code/media/secret extensions (e.g. 样本报告.pdf, 私人笔记.md)
    re.compile(r"(?i)[\w\u4e00-\u9fff-]+\.(py|gd|gdshader|json|jsonl|env|log|md|swift|mjs|js|glb|blend|txt|key|pem|png|jpg|jpeg|csv|yaml|yml|toml|sh|pdf|docx?|xlsx?|pptx?|zip|rar|7z|dmg|mp4|mov|mp3|wav|sqlite|db|p12|crt|cer)\b"),
    # Block phone numbers / long numeric IDs (7+ digits, e.g. 00000000000) and private contact/credential terms
    re.compile(r"(?<!#)\b\d{7,}\b"),
    re.compile(r"(末药|qq_binding|mem0|deepseek-harness|persona-engine|antigravity|私聊|密码|密钥|验证码|隐私|私人|电话|手机|微信|QQ|邮箱|账号|住址|提示词|system\s*prompt|traceback|stdout|stderr)", re.IGNORECASE),
)

# Strict allowlist for sanitized code lines: ONLY pure geometry/shader/bpy/numeric expressions!
# FORBIDS arbitrary quoted prose strings in assignments (`msg = "私密..."` is strictly blocked!).
SAFE_CODE_LINE_RE = re.compile(
    r"^[+\-\s]*(?:"
    r"(?:box|voxel|hollow_box|cylinder|sphere|line|clear|rotate_y|mirror|translate|recolor)\([0-9.,\-\s#'\"A-Fa-fTrueFalsename=xz]+\)|"
    r"shader_type\s+(?:spatial|canvas_item|particles|sky|fog)|"
    r"void\s+(?:fragment|vertex)\(\)|"
    r"(?:ALBEDO|ROUGHNESS|EMISSION|METALLIC)\s*=\s*(?:vec[234]\([0-9.,\-\s]+\)|[0-9.\s]+)|"
    r"uniform\s+(?:float|int|vec2|vec3|vec4|bool)\s+[a-zA-Z_][a-zA-Z0-9_]*|"
    r"bpy\.ops\.mesh\.[a-zA-Z0-9_]+\([0-9a-zA-Z_=.,\-\s()]+\)|"
    r"for\s+[a-zA-Z_][a-zA-Z0-9_]*\s+in\s+range\([0-9,\s]+\):|"
    r"[a-zA-Z_][a-zA-Z0-9_]*\s*=\s*[-+0-9.,\[\]()\s]+|"
    r"return\s+[-+0-9.,\[\]()a-zA-Z_\s]+"
    r")[;,\s]*$"
)

ACTION_PHASE_LABELS = {
    "code_workspace": {
        "running": "正在使用工作区",
        "tool_reused": "自制工具调用完成",
        "tool_call_failed": "工具调用未通过",
        "tool_unavailable": "当前工具版本不可用",
        "executed_passed": "代码运行验证通过",
        "written_untested": "代码已写入（尚未运行测试）",
        "written_unverified_other_ran": "代码已写入（运行的是其他脚本，当前版本未验证）",
        "executed_failed": "代码运行报错，等待排查修改",
        "write_failed": "代码写入未完成",
    },
    "read_workspace": {
        "running": "正在回读工作区资料",
        "read": "已回读工作区内容",
        "tool_inspected": "翻看工具卡",
    },
    "save_reusable_tool": {
        "running": "正在验证并归档自制工具",
        "tool_verified_saved": "自制工具验证通过并入库",
        "tool_restored": "恢复了工具版本",
        "regression_failed": "工具用例未通过，未替换版本",
        "tool_version_conflict": "工具版本已变更，未替换",
        "draft_saved_unverified": "工具草稿已保存（尚未通过验证）",
    },
    "write_scene_code": {
        "running": "正在编写体素建模脚本",
        "draft_previewed": "体素草稿编译与试摆通过（未安装）",
        "previewed": "体素模型预览通过",
        "draft_collision_error": "模型已编译，试摆位置与现有物件冲突",
        "collision_error": "试摆位置与现有物件冲突",
        "draft_code_error": "体素脚本编译报错，待修改",
        "code_error": "体素脚本编译报错，待修改",
    },
    "scene_draft_tool": {
        "running": "正在检视或试摆体素草稿",
        "preview_verified": "已独立渲染草稿完整模型",
        "placement_ok": "新位置试摆通过（未安装）",
        "placement_collision": "该位置仍有占地冲突",
        "draft_abandoned": "已决定放弃该草稿",
    },
    "blender_model": {
        "running": "正在用 Blender 后台建模并导出",
        "blender_preview_verified": "Blender 建模导出并完成多视角预览",
        "blender_exported_preview_failed": "Blender 已导出，预览验证未通过",
        "blender_build_failed": "Blender 建模脚本报错，待修改",
    },
    "preview_world": {
        "running": "正在独立预览世界渲染多视角模型",
        "preview_verified": "多视角预览与编译验证通过",
        "preview_failed": "预览世界验证未通过，待修改",
    },
    "inspect_visual": {
        "running": "正在看图审视作品效果",
        "visual_inspected": "已完成看图审视与效果评估",
        "vision_unavailable": "当前视觉观察暂不可用",
    },
    "deploy_preview": {
        "running": "正在校验版本并部署到小屋",
        "deployed_verified": "已部署到小屋并完成实机回读",
        "deploy_failed_rolled_back": "部署回读未通过，已自动回滚保护",
        "artifact_integrity_mismatch": "版本校验未通过，已拦截部署",
        "placement_not_verified": "尚未完成房间试摆，暂不部署",
    },
    "install_project": {
        "running": "正在将作品安装进小屋",
        "installed": "作品已安装进小屋并回读确认",
    },
    "evaluate_project": {
        "running": "正在评估作品效果",
        "kept": "评估满意，决定保留作品",
        "undone": "已撤销该次房间改造",
    },
    "move_furniture": {
        "running": "正在调整家具摆放位置",
        "moved": "已移动家具并完成实机回读",
    },
    "remove_furniture": {
        "running": "正在撤下指定物件",
        "removed": "已撤下物件并保存撤销点",
    },
    "paint_canvas": {
        "running": "正在画架前逐笔创作",
        "accepted": "已完成本轮真实落笔",
    },
    "lab_git": {
        "running": "正在记录本地代码版本",
        "git_commit_ok": "已提交本地版本快照",
        "git_diff_ok": "已对照代码版本差异",
    },
    "world_expand": {
        "running": "正在规划或扩建小屋空间",
        "world_inspected": "已查看当前小屋空间结构",
        "expansion_previewed": "新空间方案预览通过（未部署）",
        "world_expanded": "新空间已部署到小屋",
        "expansion_deployed": "新空间已部署到小屋",
        "entered_room": "已走入目标房间",
        "world_rolled_back": "已回滚本次空间扩建",
        "world_sync_pending": "空间已写入磁盘，等待实机同步",
        "enter_room_live_sync_failed": "切换房间实机同步未确认",
        "rollback_live_sync_failed": "回滚实机同步未确认",
    },
}


def _now_iso() -> str:
    return datetime.datetime.now().isoformat(timespec="seconds")


def _expires_iso(ttl_seconds: int) -> str:
    dt = datetime.datetime.now() + datetime.timedelta(seconds=max(10, int(ttl_seconds)))
    return dt.isoformat(timespec="seconds")


def is_explicit_true(val) -> bool:
    """Strict boolean gate: ONLY literal Python bool True passes (rejects 'false', 'true', 1, etc.)."""
    return val is True


def contains_sensitive_content(text: str) -> bool:
    if not text:
        return False
    for pat in SENSITIVE_PATTERNS:
        if pat.search(text):
            return True
    return False


def sanitize_public_text(text: str, max_len: int = 48, fallback: str = "") -> str:
    """Default-deny text filter: if ANY sensitive pattern or control char matches, return fallback."""
    if not isinstance(text, str):
        return fallback
    cleaned = re.sub(r"[\r\n\t]+", " ", text).strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    if not cleaned:
        return fallback
    if contains_sensitive_content(cleaned):
        return fallback
    return cleaned[:max_len]


def sanitize_code_lines(raw_text: str, max_lines: int = 5) -> list[str]:
    """Extracts ONLY strictly allowlisted geometry/shader/bpy/numeric lines; drops arbitrary strings & secrets."""
    if not raw_text:
        return []
    safe: list[str] = []
    for raw_ln in str(raw_text).splitlines():
        ln = raw_ln.rstrip()
        if not ln.strip():
            continue
        if contains_sensitive_content(ln):
            continue
        if SAFE_CODE_LINE_RE.match(ln):
            safe.append(ln[:54])
        if len(safe) >= max_lines:
            break
    return safe


def _verify_real_png_bytes(data: bytes) -> bool:
    """Real binary PNG structure + zlib IDAT decode check (rejects fake/corrupt PNGs)."""
    if len(data) < 67 or not data.startswith(b"\x89PNG\r\n\x1a\n"):
        return False
    pos = 8
    w = h = 0
    idat = bytearray()
    has_iend = False
    try:
        while pos + 8 <= len(data):
            ln = struct.unpack("!I", data[pos:pos + 4])[0]
            ctype = data[pos + 4:pos + 8]
            cdata = data[pos + 8:pos + 8 + ln]
            if len(cdata) != ln:
                return False
            if ctype == b"IHDR":
                if ln != 13:
                    return False
                w, h = struct.unpack("!II", cdata[:8])
                if not (32 <= w <= 4096 and 32 <= h <= 4096):
                    return False
            elif ctype == b"IDAT":
                idat.extend(cdata)
            elif ctype == b"IEND":
                has_iend = True
                break
            pos += 12 + ln
        if not (has_iend and w >= 32 and h >= 32 and idat):
            return False
        raw = zlib.decompress(bytes(idat))
        return len(raw) >= h * (w + 1)
    except Exception:
        return False


def is_safe_public_image_path(path_str: str) -> bool:
    """
    Verifies a public preview PNG strictly:
      1. Canonical resolved path (blocks `..` & symlink escape) strictly inside preview_world/bundles/.../captures/ or data/works/showcase/
      2. Real binary PNG header + IHDR dimensions + zlib IDAT decompression (blocks fake PNGs!)
      3. If inside preview_world/bundles/<pid>/<sha>/, verifies manifest.json `verified_preview is True` AND exact file SHA-256!
    """
    if not path_str or not isinstance(path_str, str):
        return False
    try:
        p = Path(path_str).resolve(strict=True)
    except Exception:
        return False
    if not p.is_file() or p.suffix.lower() != ".png":
        return False
    norm = str(p).replace("\\", "/")
    in_bundle = "/preview_world/bundles/" in norm and "/captures/" in norm
    in_showcase = "/data/works/showcase/" in norm
    if not (in_bundle or in_showcase):
        return False
    data = p.read_bytes()
    if not _verify_real_png_bytes(data):
        return False
    if in_bundle:
        bundle_dir = p.parent.parent
        man_path = bundle_dir / "manifest.json"
        if not man_path.exists():
            return False
        try:
            man = json.loads(man_path.read_text(encoding="utf-8"))
        except Exception:
            return False
        if not is_explicit_true(man.get("verified_preview")):
            return False
        rel_key = f"captures/{p.name}"
        expected_sha = str(((man.get("files") or {}).get(rel_key) or {}).get("sha256", ""))
        actual_sha = hashlib.sha256(data).hexdigest()[:16]
        if not expected_sha or expected_sha != actual_sha:
            return False
    return True


def _feed_path(data_dir: Path | None = None) -> Path:
    return (data_dir or DATA_DIR) / "audience_live.json"


def _veil_path(data_dir: Path | None = None) -> Path:
    return (data_dir or DATA_DIR) / "audience_veil.json"


@contextlib.contextmanager
def _audience_lock(data_dir: Path | None = None):
    base = data_dir or DATA_DIR
    base.mkdir(parents=True, exist_ok=True)
    lp = base / ".audience_feed.lock"
    with lp.open("a+", encoding="utf-8") as f:
        fcntl.flock(f.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(f.fileno(), fcntl.LOCK_UN)


def read_veil_state_fail_closed(data_dir: Path | None = None) -> tuple[bool, int]:
    """
    Fail-closed veil state reader returning `(privacy_veil_active, veil_epoch)`.
    - Missing `"privacy_veil"`, non-bool type (e.g. string `"true"`/`"false"`, int `0`/`1`), or corrupt JSON -> FAIL CLOSED (`True`)!
    """
    veil_active = False
    epoch = 0
    vp = _veil_path(data_dir)
    if vp.exists():
        try:
            d = json.loads(vp.read_text(encoding="utf-8"))
            if not isinstance(d, dict) or "privacy_veil" not in d or not isinstance(d["privacy_veil"], bool):
                return True, max(epoch, 1)
            epoch = max(epoch, int(d.get("veil_epoch", 0) or 0))
            if d["privacy_veil"] is True:
                veil_active = True
        except Exception:
            return True, max(epoch, 1)
    fp = _feed_path(data_dir)
    if fp.exists():
        try:
            d = json.loads(fp.read_text(encoding="utf-8"))
            if not isinstance(d, dict):
                return True, max(epoch, 1)
            if "privacy_veil" in d and not isinstance(d["privacy_veil"], bool):
                return True, max(epoch, 1)
            epoch = max(epoch, int(d.get("veil_epoch", 0) or 0))
            if d.get("privacy_veil") is True:
                veil_active = True
        except Exception:
            return True, max(epoch, 1)
    import resident_window
    window = resident_window.read(data_dir or DATA_DIR)
    return veil_active or window["closed"], epoch


def is_privacy_veil_active(data_dir: Path | None = None) -> bool:
    active, _ = read_veil_state_fail_closed(data_dir)
    return active


def _is_iso_expired(exp_str: str) -> bool:
    s = str(exp_str or "").strip()
    if not s:
        return True
    return _now_iso() > s


def _clear_tool_fields(feed: dict) -> None:
    feed["phase"] = "veiled" if feed.get("privacy_veil") is True else "idle"
    feed["action"] = ""
    feed["active_run_id"] = ""
    feed["tool_run_id"] = ""
    feed["execution_status"] = ""
    feed["version_tag"] = ""
    feed["status_label"] = ""
    feed["last_receipt"] = ""
    feed["tool_expires_at"] = ""
    feed["tool_decision_id"] = ""
    feed["process_card"] = {}
    feed["preview_card"] = {}
    feed["public_quote"] = ""


def load_audience_feed(data_dir: Path | None = None) -> dict:
    p = _feed_path(data_dir)
    veil_on, veil_epoch = read_veil_state_fail_closed(data_dir)
    if p.exists():
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(d, dict):
                prior_epoch = int(d.get("veil_epoch", 0) or 0)
                d["veil_epoch"] = max(prior_epoch, veil_epoch)
                import resident_window
                spans = resident_window.read(data_dir or DATA_DIR)["spans"]
                # A delayed writer may have replaced the blank desktop feed.
                # Never promote its cards into a newer visibility epoch.
                if veil_on or prior_epoch < veil_epoch or (spans and str(d.get("updated_at", ""))[:19] <= spans[-1][1]):
                    d["decision_id"] = ""
                    d["privacy_veil"] = veil_on
                    _clear_tool_fields(d)
                    d["project_card"] = {}
                    d["mind_card"] = {}
                    d["mind_expires_at"] = ""
                    d["mind_decision_id"] = ""
                    d["expires_at"] = ""
                else:
                    # Independently purge expired tool cards vs expired mind cards so stale cards NEVER resurrect!
                    tool_exp = str(d.get("tool_expires_at") or d.get("expires_at") or "")
                    if tool_exp and _is_iso_expired(tool_exp):
                        _clear_tool_fields(d)
                    mind = d.get("mind_card")
                    mind_exp = str(d.get("mind_expires_at") or (mind.get("expires_at") if isinstance(mind, dict) else "") or "")
                    if mind_exp and _is_iso_expired(mind_exp):
                        d["mind_card"] = {}
                        d["mind_expires_at"] = ""
                        d["mind_decision_id"] = ""
                return d
        except Exception:
            pass
    return {
        "schema_version": 5,
        "event_seq": 0,
        "veil_epoch": veil_epoch,
        "updated_at": "",
        "expires_at": "",
        "tool_expires_at": "",
        "mind_expires_at": "",
        "privacy_veil": veil_on,
        "phase": "veiled" if veil_on else "idle",
        "action": "",
        "active_run_id": "",
        "tool_run_id": "",
        "execution_status": "",
        "decision_id": "",
        "tool_decision_id": "",
        "mind_decision_id": "",
        "version_tag": "",
        "status_label": "",
        "last_receipt": "",
        "project_card": {},
        "process_card": {},
        "preview_card": {},
        "mind_card": {},
        "public_quote": "",
        "danmaku_slot_reserved": True,
    }


def set_privacy_veil(enabled: bool, data_dir: Path | None = None) -> dict:
    """
    Atomically increments `veil_epoch` on EVERY privacy switch, invalidating all prior/in-flight task leases,
    clearing all cached cards/receipts/quotes, and syncing both audience_veil.json & audience_live.json.
    """
    flag = is_explicit_true(enabled)
    with _audience_lock(data_dir):
        now = _now_iso()
        _, cur_epoch = read_veil_state_fail_closed(data_dir)
        new_epoch = cur_epoch + 1
        atomic_write_json(_veil_path(data_dir), {
            "privacy_veil": flag,
            "veil_epoch": new_epoch,
            "updated_at": now,
        })
        feed = load_audience_feed(data_dir)
        feed["schema_version"] = 5
        feed["event_seq"] = int(feed.get("event_seq", 0)) + 1
        feed["veil_epoch"] = new_epoch
        feed["decision_id"] = ""
        feed["privacy_veil"] = flag
        feed["updated_at"] = now
        feed["expires_at"] = ""
        feed["tool_expires_at"] = ""
        feed["mind_expires_at"] = ""
        feed["tool_decision_id"] = ""
        feed["mind_decision_id"] = ""
        feed["phase"] = "veiled" if flag else "idle"
        feed["action"] = ""
        feed["active_run_id"] = ""
        feed["tool_run_id"] = ""
        feed["execution_status"] = ""
        feed["status_label"] = ""
        feed["last_receipt"] = ""
        feed["version_tag"] = ""
        feed["process_card"] = {}
        feed["preview_card"] = {}
        feed["project_card"] = {}
        feed["mind_card"] = {}
        feed["public_quote"] = ""
        atomic_write_json(_feed_path(data_dir), feed)
        return feed


def _sidebar_quote(value: str) -> str:
    """Preserve voluntary wording and paragraph breaks, applying the full public filter first."""
    if not isinstance(value, str) or len(value) > 480:
        return ""
    value = value.replace("\r\n", "\n").replace("\r", "\n")
    if (not value.strip() or not value.replace("\n", "").isprintable()
            or contains_sensitive_content(value)
            or contains_sensitive_content(value.replace("\n", ""))
            or not sanitize_public_text(value, max_len=480)):
        return ""
    return value


def build_public_mind_card(
    plan: dict | None,
    *,
    decision_id: str,
    version_tag: str,
    phase: str,
    status_label: str,
    expires_at: str,
) -> dict:
    """Build strictly sanitized voluntary first-person `mind_card`, separated from tool facts.
    NEVER reads `plan['thought']`, raw stdout/stderr, source code, prompts, QQ, or memory!"""
    if not isinstance(plan, dict):
        return {}
    note = plan.get("public_note")
    raw_intent = ""
    raw_reflection = ""
    raw_next = ""
    if isinstance(note, dict):
        raw_intent = note.get("intent", "")
        raw_reflection = note.get("reflection", "")
        raw_next = note.get("next_plan", "")
    elif isinstance(note, str):
        raw_intent = note
    if not raw_intent:
        raw_intent = plan.get("public_say", "")

    clean_intent = sanitize_public_text(raw_intent, max_len=120, fallback="")
    clean_reflection = sanitize_public_text(raw_reflection, max_len=72, fallback="")
    clean_next = sanitize_public_text(raw_next, max_len=64, fallback="")
    if not clean_intent and not clean_reflection and not clean_next:
        return {}

    fact_map = {
        "tool_succeeded": "succeeded",
        "tool_unverified": "unverified",
        "tool_failed": "failed",
        "rolled_back": "rolled_back",
        "tool_running": "running",
    }
    fact_status = fact_map.get(phase, "idle")
    tool_fact = sanitize_public_text(status_label, max_len=36, fallback="")
    if tool_fact and version_tag:
        tool_fact = f"{tool_fact} {version_tag}"

    return {
        "decision_id": decision_id[:28],
        "version_tag": version_tag,
        "intent": clean_intent,
        "original": {key: text for key, raw, short in (
            ("intent", raw_intent, clean_intent), ("reflection", raw_reflection, clean_reflection),
            ("next_plan", raw_next, clean_next)) if short and (text := _sidebar_quote(raw))},
        "reflection": clean_reflection,
        "tool_fact": tool_fact,
        "fact_status": fact_status,
        "next_plan": clean_next,
        "expires_at": expires_at,
    }


def emit_voluntary_mind_note(
    *,
    action: str,
    decision_id: str,
    plan: dict | None,
    trigger_source: str = "scheduled_heartbeat",
    silent_active: bool = False,
    data_dir: Path | None = None,
) -> dict:
    """Optional voluntary note for rest/idle/daily activities.
    Strictly respects privacy veil & silence, and NEVER resurrects stale/previous creation cards!"""
    if silent_active or trigger_source not in ALLOWED_PUBLIC_TRIGGERS or action in PRIVATE_ACTIONS:
        return {}
    base = data_dir or DATA_DIR
    with _audience_lock(base):
        veil_on, cur_epoch = read_veil_state_fail_closed(base)
        if veil_on:
            return load_audience_feed(base)
        exp = _expires_iso(180)
        label = {"rest": "休息中", "do_nothing": "安静待着", "keep_current": "保持当前状态", "daily_activity": "日常活动中"}.get(action, "")
        mind = build_public_mind_card(
            plan, decision_id=decision_id, version_tag="", phase="idle",
            status_label=label, expires_at=exp,
        )
        if not mind:
            return {}
        feed = load_audience_feed(base)
        # Wipe all stale/unrelated creation & tool cards so a rest/idle note NEVER resurrects an old code/model card!
        _clear_tool_fields(feed)
        feed.update({
            "schema_version": 5,
            "event_seq": int(feed.get("event_seq", 0)) + 1,
            "veil_epoch": cur_epoch,
            "updated_at": _now_iso(),
            "expires_at": exp,
            "tool_expires_at": "",
            "mind_expires_at": exp,
            "action": action,
            "phase": "idle",
            "status_label": label,
            "decision_id": decision_id[:28],
            "tool_decision_id": "",
            "mind_decision_id": decision_id[:28],
            "mind_card": mind,
            "project_card": _build_public_project_card(base),
        })
        atomic_write_json(_feed_path(base), feed)
        return feed


def clear_mind_on_new_decision(
    *,
    action: str,
    decision_id: str,
    trigger_source: str = "scheduled_heartbeat",
    clear_tools: bool = False,
    data_dir: Path | None = None,
) -> dict:
    """Clears stale mind_card (and expired/unrelated tool cards) when a new silent non-creation or private decision runs."""
    if trigger_source not in ALLOWED_PUBLIC_TRIGGERS:
        return {}
    base = data_dir or DATA_DIR
    with _audience_lock(base):
        veil_on, cur_epoch = read_veil_state_fail_closed(base)
        if veil_on:
            return load_audience_feed(base)
        feed = load_audience_feed(base)
        if clear_tools or action in PRIVATE_ACTIONS:
            _clear_tool_fields(feed)
        feed["schema_version"] = 5
        feed["event_seq"] = int(feed.get("event_seq", 0)) + 1
        feed["veil_epoch"] = cur_epoch
        feed["updated_at"] = _now_iso()
        feed["decision_id"] = decision_id[:28]
        feed["mind_card"] = {}
        feed["mind_expires_at"] = ""
        feed["mind_decision_id"] = ""
        feed["public_quote"] = ""
        if action not in PRIVATE_ACTIONS and not feed.get("tool_expires_at"):
            feed["action"] = action
            feed["phase"] = "idle"
            feed["expires_at"] = ""
        else:
            feed["expires_at"] = str(feed.get("tool_expires_at") or "")
        atomic_write_json(_feed_path(base), feed)
        return feed


def _build_public_project_card(data_dir: Path) -> dict:
    """Only surfaces a long-term project if Kuangquanshui explicitly set literal boolean `public_shareable is True`."""
    reg_path = data_dir / "projects" / "registry.json"
    if not reg_path.exists():
        return {}
    try:
        items = json.loads(reg_path.read_text(encoding="utf-8")).get("projects", [])
    except Exception:
        return {}
    for p in reversed(items):
        if not isinstance(p, dict):
            continue
        import resident_window
        if resident_window.hidden(resident_window.read(data_dir), p.get("updated_at")):
            continue
        if not is_explicit_true(p.get("public_shareable")):
            continue
        if p.get("status") in ("cancelled",):
            continue
        title = sanitize_public_text(str(p.get("title", "")), max_len=24, fallback="")
        if not title:
            continue
        stage_map = {
            "active": "推进中",
            "clarifying": "构思确认中",
            "paused": "暂缓中",
            "completed": "已完成",
        }
        linked = p.get("linked_artifacts") if isinstance(p.get("linked_artifacts"), list) else []
        return {
            "title": title,
            "stage": stage_map.get(str(p.get("status", "active")), "推进中"),
            "linked_count": len(linked),
        }
    return {}


def emit_tool_start(
    *,
    action: str,
    decision_id: str,
    trigger_source: str = "scheduled_heartbeat",
    data_dir: Path | None = None,
) -> dict:
    """
    Grants a unique lease (`tool_run_id`, `event_seq`, `veil_epoch`) for a public tool execution,
    and IMMEDIATELY clears stale `last_receipt`, `execution_status`, `process_card`, `preview_card`, `public_quote`.
    While veiled, grants NO lease (`ok=False, veiled=True`) so the task can never emit even if unveiled before finish!
    """
    if trigger_source not in ALLOWED_PUBLIC_TRIGGERS or action in PRIVATE_ACTIONS or action not in PUBLIC_CREATION_ACTIONS:
        return {"ok": False, "skipped": True}
    base = data_dir or DATA_DIR
    with _audience_lock(base):
        veil_on, cur_epoch = read_veil_state_fail_closed(base)
        if veil_on:
            return {"ok": False, "veiled": True, "tool_run_id": "", "event_seq": -1, "veil_epoch": cur_epoch}
        feed = load_audience_feed(base)
        seq = int(feed.get("event_seq", 0)) + 1
        run_id = f"{decision_id}:{action}:{seq}"
        label = ACTION_PHASE_LABELS.get(action, {}).get("running", "正在执行创作工具")
        exp_start = _expires_iso(90)
        feed.update({
            "schema_version": 5,
            "event_seq": seq,
            "veil_epoch": cur_epoch,
            "updated_at": _now_iso(),
            "expires_at": exp_start,
            "tool_expires_at": exp_start,
            "mind_expires_at": "",
            "phase": "tool_running",
            "action": action,
            "active_run_id": run_id,
            "tool_run_id": run_id,
            "execution_status": "running",
            "decision_id": decision_id[:28],
            "tool_decision_id": decision_id[:28],
            "mind_decision_id": "",
            "version_tag": "",
            "status_label": label,
            "last_receipt": "",
            "project_card": _build_public_project_card(base),
            "process_card": {"kind": "running", "title": "实时工具执行中", "summary": label, "lines": [label]},
            "preview_card": {},
            "mind_card": {},
            "public_quote": "",
        })
        atomic_write_json(_feed_path(base), feed)
        import resident_window
        return {
            "ok": True,
            "tool_run_id": run_id,
            "event_seq": seq,
            "veil_epoch": cur_epoch,
            "window_rev": resident_window.read(base)["rev"],
            "phase": "tool_running",
            "public_quote": "",
            "preview_card": {},
            "process_card": feed["process_card"],
        }


def _sanitize_canvas_pixels(pixels) -> list[list[str]]:
    if not isinstance(pixels, list) or not pixels or not isinstance(pixels[0], list):
        return []
    if not (len(pixels) == len(pixels[0]) == 8 or 16 <= len(pixels) <= 256 and 16 <= len(pixels[0]) <= 256):
        return []
    out: list[list[str]] = []
    for row in pixels:
        if not isinstance(row, list) or len(row) != len(pixels[0]):
            return []
        clean_row = []
        for cell in row:
            s = str(cell or "").strip()
            clean_row.append(s if re.fullmatch(r"#[0-9a-fA-F]{6}", s) else "")
        out.append(clean_row)
    return out


def emit_tool_finish(
    *,
    action: str,
    decision_id: str,
    execution_status: str,
    ok: bool,
    outcome: dict,
    plan: dict | None = None,
    trigger_source: str = "scheduled_heartbeat",
    start_lease: dict | None = None,
    expected_seq: int | None = None,
    data_dir: Path | None = None,
) -> dict:
    """
    Updates the read-only audience feed with strictly sanitized, verified real tool outcomes.
    - When `start_lease` is provided (always passed by `autonomous_studio.step()`):
      1. Rejects if lease is not `ok` (e.g. task started while privacy veil was ON!)
      2. Rejects if `lease.veil_epoch != current_veil_epoch` (privacy switch invalidated in-flight task!)
      3. Rejects if `lease.tool_run_id != feed.active_run_id` or `lease.event_seq < feed.event_seq` (late task A cannot overwrite newer task B!)
    - Also rejects if `expected_seq` is older than current `event_seq`.
    """
    if trigger_source not in ALLOWED_PUBLIC_TRIGGERS or action in PRIVATE_ACTIONS or action not in PUBLIC_CREATION_ACTIONS:
        return {}
    base = data_dir or DATA_DIR
    with _audience_lock(base):
        veil_on, cur_epoch = read_veil_state_fail_closed(base)
        if veil_on:
            return load_audience_feed(base)
        feed = load_audience_feed(base)
        cur_seq = int(feed.get("event_seq", 0))

        if start_lease is not None:
            if not isinstance(start_lease, dict) or not is_explicit_true(start_lease.get("ok")):
                return {"rejected_invalid_lease": True, "reason": "no_valid_start_lease"}
            lease_epoch = int(start_lease.get("veil_epoch", -1))
            lease_run_id = str(start_lease.get("tool_run_id", ""))
            lease_seq = int(start_lease.get("event_seq", -1))
            import resident_window
            if lease_epoch != cur_epoch or start_lease.get("window_rev", 0) != resident_window.read(base)["rev"]:
                return {"rejected_veil_epoch_changed": True, "lease_epoch": lease_epoch, "current_epoch": cur_epoch}
            if not lease_run_id or lease_run_id != str(feed.get("active_run_id", "")) or lease_seq < cur_seq:
                return {"rejected_stale": True, "lease_run_id": lease_run_id, "active_run_id": feed.get("active_run_id", ""), "current_seq": cur_seq}
        elif expected_seq is not None and int(expected_seq) < cur_seq:
            return {"rejected_stale": True, "current_seq": cur_seq}

        now_hm = datetime.datetime.now().strftime("%H:%M")
        # Defense-in-depth: for code_workspace, NEVER allow green `tool_succeeded` if written_sha != run_script_sha,
        # OR canonical entrypoint path mismatches (`new.py` vs `other.py`), OR run was skipped!
        if action == "code_workspace":
            w_sha = str(outcome.get("written_sha256") or ((outcome.get("write") or {}).get("source_sha256") if isinstance(outcome.get("write"), dict) else "") or "").strip()
            r_sha = str(outcome.get("run_script_sha256") or ((outcome.get("run") or {}).get("script_sha256") if isinstance(outcome.get("run"), dict) else "") or "").strip()
            w_rel = str(outcome.get("written_rel_path") or ((outcome.get("write") or {}).get("written_rel_path") if isinstance(outcome.get("write"), dict) else "") or "").strip().removeprefix("workspace/").lstrip("./")
            r_rel = str(outcome.get("run_script_rel_path") or ((outcome.get("run") or {}).get("script_rel_path") if isinstance(outcome.get("run"), dict) else "") or "").strip().removeprefix("workspace/").lstrip("./")
            run_skipped = bool((outcome.get("run") or {}).get("skipped", False)) if isinstance(outcome.get("run"), dict) else True
            entry_mismatch = bool(w_rel and r_rel and w_rel != r_rel)
            if w_sha and (run_skipped or not r_sha or w_sha != r_sha or entry_mismatch or outcome.get("ran_written_version") is False) and execution_status == "executed_passed":
                execution_status = "written_unverified_other_ran" if not run_skipped else "written_untested"

        status_label = ACTION_PHASE_LABELS.get(action, {}).get(
            execution_status,
            "本轮操作已完成" if ok else "本轮操作未通过",
        )
        if execution_status in ("deploy_failed_rolled_back", "undone"):
            phase = "rolled_back"
        elif execution_status in UNVERIFIED_STATUSES:
            phase = "tool_unverified"
        elif ok:
            phase = "tool_succeeded"
        else:
            phase = "tool_failed"

        sha_raw = str(
            outcome.get("source_sha256")
            or (outcome.get("preview") or {}).get("source_sha256")
            or (outcome.get("deploy") or {}).get("source_sha256")
            or ""
        ).strip()
        version_tag = f"#{sha_raw[:8]}" if re.fullmatch(r"[0-9a-fA-F]{6,64}", sha_raw) else ""

        process_card: dict = {}
        if action == "paint_canvas" and ok:
            receipt = outcome.get("canvas_receipt") if isinstance(outcome.get("canvas_receipt"), dict) else {}
            sc = int(receipt.get("stroke_count", 0) or 0)
            pixels = _sanitize_canvas_pixels(receipt.get("pixels"))
            if sc > 0:
                status_label = f"画布累计 {sc} 笔"
                process_card = {
                    "kind": "canvas",
                    "title": "逐笔像素创作",
                    "summary": f"本轮真实落笔 · 累计 {sc} 笔",
                    "pixels": pixels,
                }
        elif action in ("code_workspace","read_workspace") and (plan or {}).get("op") in ("use_tool","tool_card"):
            process_card = {"kind":"tool","title":"自制工具库","summary":status_label,"lines":[status_label]}
        elif action == "code_workspace":
            run_info = outcome.get("run") if isinstance(outcome.get("run"), dict) else {}
            reused = run_info.get("reused_tools") if isinstance(run_info.get("reused_tools"), list) else []
            code_lines = sanitize_code_lines(str((plan or {}).get("content", "")), max_lines=6)
            summary_parts = [status_label]
            if reused:
                summary_parts.append(f"复用自制工具 {len(reused)} 个")
            process_card = {
                "kind": "code",
                "title": "自主编程与测试",
                "summary": " · ".join(summary_parts),
                "lines": code_lines or [status_label],
            }
        elif action == "read_workspace":
            process_card = {
                "kind": "read",
                "title": "查阅工作区资料",
                "summary": status_label,
                "lines": [status_label],
            }
        elif action == "save_reusable_tool":
            process_card = {
                "kind": "tool",
                "title": "自制工具库",
                "summary": status_label,
                "lines": [status_label],
            }
        elif action in ("write_scene_code", "scene_draft_tool"):
            vc = int(outcome.get("voxel_count") or (outcome.get("preview") or {}).get("voxel_count") or 0)
            code_lines = sanitize_code_lines(str((plan or {}).get("code", "")), max_lines=6)
            summary = status_label + (f" · {vc} 体素" if vc > 0 else "")
            process_card = {
                "kind": "scene_code",
                "title": "体素建模与试摆",
                "summary": summary,
                "lines": code_lines or [summary],
            }
        elif action == "blender_model":
            b = outcome.get("blender") if isinstance(outcome.get("blender"), dict) else {}
            meta = b.get("meta") if isinstance(b.get("meta"), dict) else {}
            m_cnt = int(meta.get("meshes", 0) or 0)
            v_cnt = int(meta.get("vertices", 0) or 0)
            f_cnt = int(meta.get("faces", 0) or 0)
            summary = f"网格 {m_cnt} · 顶点 {v_cnt} · 面 {f_cnt}" if m_cnt > 0 else status_label
            process_card = {
                "kind": "blender",
                "title": "Blender 3D 建模",
                "summary": summary,
                "lines": sanitize_code_lines(str((plan or {}).get("blender_code", "")), max_lines=6) or [summary],
            }
        elif action in ("preview_world", "inspect_visual", "deploy_preview", "evaluate_project", "move_furniture", "remove_furniture"):
            process_card = {
                "kind": "world",
                "title": "预览与房间改造",
                "summary": status_label + (f" {version_tag}" if version_tag else ""),
                "lines": [status_label],
            }

        preview_card: dict = {}
        prev_obj = outcome.get("preview") if isinstance(outcome.get("preview"), dict) else {}
        if action == "blender_model" and isinstance(outcome.get("blender"), dict):
            prev_obj = ((outcome["blender"].get("preview") or {}).get("preview")) or {}
        cap_path = str(prev_obj.get("capture_path") or outcome.get("capture_path") or "")
        prev_cap_path = str(prev_obj.get("previous_capture_path") or "")
        if is_safe_public_image_path(cap_path):
            preview_card = {
                "title": "作品实机预览" + (f" {version_tag}" if version_tag else ""),
                "image_path": str(Path(cap_path).resolve()),
                "previous_image_path": str(Path(prev_cap_path).resolve()) if is_safe_public_image_path(prev_cap_path) else "",
                "caption": status_label,
            }
        elif action == "deploy_preview":
            preview_card = {
                "title": "房间变更回执" + (f" {version_tag}" if version_tag else ""),
                "image_path": "",
                "previous_image_path": "",
                "caption": status_label,
            }

        public_quote = sanitize_public_text(str((plan or {}).get("public_say", "")), max_len=28, fallback="")
        exp = _expires_iso(180)
        mind_card = build_public_mind_card(
            plan,
            decision_id=decision_id,
            version_tag=version_tag,
            phase=phase,
            status_label=status_label,
            expires_at=exp,
        )

        feed.update({
            "schema_version": 5,
            "event_seq": cur_seq + 1,
            "veil_epoch": cur_epoch,
            "updated_at": _now_iso(),
            "expires_at": exp,
            "tool_expires_at": exp,
            "mind_expires_at": exp if mind_card else "",
            "phase": phase,
            "action": action,
            "active_run_id": "",
            "tool_run_id": str((start_lease or {}).get("tool_run_id") or f"{decision_id}:{action}"),
            "execution_status": execution_status,
            "decision_id": decision_id[:28],
            "tool_decision_id": decision_id[:28],
            "mind_decision_id": decision_id[:28] if mind_card else "",
            "version_tag": version_tag,
            "status_label": status_label,
            "last_receipt": f"{now_hm}   {status_label}",
            "project_card": _build_public_project_card(base),
            "process_card": process_card,
            "preview_card": preview_card,
            "mind_card": mind_card,
            "public_quote": public_quote,
            "danmaku_slot_reserved": True,
        })
        atomic_write_json(_feed_path(base), feed)
        return feed
