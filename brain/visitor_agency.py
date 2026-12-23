#!/usr/bin/env python3
"""
《矿泉水的家》真实大模型建议决策与真正沉默层 (Real-LLM Visitor Agency & True Silence)

核心原则（参考 desk-pet 凌凌的自主架构）：
  1. 把「要不要说话 (speak_decision: speak | silent)」与
     「要不要做这件事 (action_decision: accept | defer | refuse | ignore)」彻底分开。
  2. 沉默（silent）绝不会被强制转换成 defer、refuse 或 accept，也不会被塞进 deferred_suggestions！
     她可以：
       - silent + ignore（不回复、不中断，继续做自己的事）
       - silent + accept（不说话，但默默去做了）
       - silent + defer / refuse
       - speak + accept / defer / refuse / ignore
  3. 当她选择 silent 时，通知 Godot 进入本轮沉默态（/set_silence），定时问候、点击与气泡均尊重沉默，
     不替她反悔或强行开口；同时保留她之后自主恢复开口的能力。
  4. 模型离线/失败时如实标记 degraded=True, decided_by="system_degraded"，不伪造她的决定。
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import subprocess
import time
import urllib.request
from pathlib import Path

from home_storage import recent_jsonl

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
SUGGESTIONS_PATH = DATA_DIR / "suggestions.jsonl"
AGENCY_MEMORIES_PATH = DATA_DIR / "agency_memories.jsonl"
AGENCY_LOG_PATH = DATA_DIR / "agency_log.jsonl"
ACTIVE_PROJECT_PATH = DATA_DIR / "active_project.json"
WISHES_PATH = DATA_DIR / "wishes.json"
LLM_CALL_SCRIPT = PROJECT_ROOT / "brain" / "llm_call.mjs"
NODE_BIN = os.environ.get("KQS_NODE_BIN", str(Path.home() / ".nvm/versions/node/v22.22.1/bin/node"))
BRIDGE_URL = os.environ.get("KQS_ROOM_URL", "http://127.0.0.1:17890").rstrip("/")


def _now_iso() -> str:
    return datetime.datetime.now().isoformat(timespec="seconds")


def _append_jsonl(path: Path, obj: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(obj, ensure_ascii=False) + "\n")


def _read_jsonl(path: Path, limit: int = 50) -> list[dict]:
    return recent_jsonl(path, limit)


def _http_json(method: str, path: str, payload: dict | None = None, timeout: float = 5.0) -> dict:
    url = BRIDGE_URL + path
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    headers = {"Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json; charset=utf-8"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


class LLMCallError(RuntimeError):
    """Typed, sanitized LLM failure carrying category/status without leaking secrets."""

    def __init__(
        self,
        summary: str,
        *,
        error_category: str = "unknown_error",
        http_status: int | None = None,
        retryable: bool = False,
        retry_after_seconds: float | None = None,
        attempts: int = 1,
    ) -> None:
        super().__init__(summary)
        self.summary = summary
        self.error_category = error_category
        self.http_status = http_status
        self.retryable = retryable
        self.retry_after_seconds = retry_after_seconds
        self.attempts = attempts

    def to_diagnostic(self) -> dict:
        return {
            "error_category": self.error_category,
            "http_status": self.http_status,
            "retryable": self.retryable,
            "retry_after_seconds": self.retry_after_seconds,
            "attempts": self.attempts,
            "summary": self.summary,
        }


def sanitize_llm_error_text(text: str) -> str:
    s = re.sub(r"\s+", " ", str(text or "")).strip()
    s = re.sub(r"(?i)(?:bearer|token|api[_-]?key|password|secret|cookie|authorization)\s*[:=]?\s*[^\s,;'\"]+", "[REDACTED]", s)
    s = re.sub(r"sk-[A-Za-z0-9_-]{8,}", "[REDACTED]", s)
    s = re.sub(r"file:///[^\s:'\"]+", "[PATH]", s)
    s = re.sub(r"/Users/[^\s:'\"]+", "[PATH]", s)
    return s[:220]


def _extract_retry_after_py(raw_val, combined: str = "") -> float | None:
    if raw_val is not None and raw_val != "":
        try:
            n = float(raw_val)
            if n > 0:
                return n if n < float('inf') else None
        except (TypeError, ValueError):
            pass
    m = re.search(r"retry[_ -]?after\s*[:=]?\s*(\d+(?:\.\d+)?)", combined, re.IGNORECASE) or re.search(r"(\d+)\s*(?:秒后|秒再试)", combined)
    if m:
        try:
            n = float(m.group(1))
            if n > 0:
                return n if n < float('inf') else None
        except ValueError:
            pass
    return None


def parse_llm_bridge_error(stderr: str = "", stdout: str = "", returncode: int | None = None) -> dict:
    """Parse structured JSON diagnostics from llm_call.mjs stderr, or safely classify raw errors."""
    for blob in (stderr, stdout):
        for line in reversed(str(blob or "").splitlines()):
            line = line.strip()
            if not (line.startswith("{") and line.endswith("}")):
                continue
            try:
                obj = json.loads(line)
                if isinstance(obj, dict) and obj.get("error_category"):
                    ra = _extract_retry_after_py(obj.get("retry_after_seconds"), str(obj.get("summary") or ""))
                    return {
                        "error_category": str(obj.get("error_category", "unknown_error")),
                        "http_status": int(obj["http_status"]) if obj.get("http_status") else None,
                        "retryable": bool(obj.get("retryable", False)),
                        "retry_after_seconds": ra,
                        "summary": sanitize_llm_error_text(str(obj.get("summary") or obj.get("error") or "LLM error")),
                    }
            except Exception:
                continue

    combined = f"{stderr}\n{stdout}"
    m = re.search(r"\bHTTP\s+(\d{3})\b", combined, re.IGNORECASE) or re.search(r"\bstatus\s*[:=]?\s*(\d{3})\b", combined, re.IGNORECASE)
    http_status = int(m.group(1)) if m else None
    retry_after = _extract_retry_after_py(None, combined)

    if re.search(r"冷却|cooldown|账号均在冷却", combined, re.IGNORECASE):
        cat, retryable = "account_cooldown", False
    elif http_status in (401, 403) or re.search(r"\b(401|403|unauthorized|forbidden)\b", combined, re.IGNORECASE):
        cat, retryable = "auth_error", False
    elif re.search(r"找不到.*登录态|登录态不可用|未设置\s*LLM_API_KEY|not.?logged.?in|auth.?unavailable", combined, re.IGNORECASE):
        cat, retryable = "auth_unavailable", False
    elif http_status == 402 or re.search(r"\b(402|payment required|quota.?exhausted)\b", combined, re.IGNORECASE):
        cat, retryable = "quota_exhausted", False
    elif http_status == 429 or re.search(r"\b(429|rate.?limit|too many requests)\b", combined, re.IGNORECASE):
        cat = "rate_limited"
        retryable = not (retry_after is not None and retry_after > 5.0)
    elif http_status is not None and 500 <= http_status < 600:
        cat = "upstream_server_error"
        retryable = not (retry_after is not None and retry_after > 5.0)
    elif re.search(r"共享账号选择服务不可用|自动切换配置无效|service.?unavailable|unknown system error -11.*read|EAGAIN.*read", combined, re.IGNORECASE):
        cat, retryable = "service_unavailable", False
    elif re.search(r"\b(timeout|timed out|ETIMEDOUT|AbortError)\b", combined, re.IGNORECASE):
        cat, retryable = "timeout", True
    elif re.search(r"\b(ECONNREFUSED|ECONNRESET|ENOTFOUND|fetch failed|network)\b", combined, re.IGNORECASE):
        cat, retryable = "network_error", True
    elif re.search(r"\b(valid JSON|JSONDecodeError|SyntaxError)\b", combined, re.IGNORECASE):
        cat, retryable = "format_error", True
    else:
        cat, retryable = "unknown_error", False

    summary = sanitize_llm_error_text(stderr.strip() or stdout.strip() or f"llm_call exited with code {returncode}")
    return {
        "error_category": cat,
        "http_status": http_status,
        "retryable": retryable,
        "retry_after_seconds": retry_after,
        "summary": summary,
    }


def call_real_llm(
    system_prompt: str,
    user_payload: dict,
    timeout: float = 45.0,
    max_retries: int = 1,
    retry_backoff_sec: float = 1.5,
    *, studio_global: bool = False, studio_model: str | None = None,
) -> dict:
    """Invoke the shared persona-engine LLM with sanitized error classification and bounded
    retry strictly on transient errors (NEVER retrying auth/cooldown or long server Retry-After)."""
    node = NODE_BIN if Path(NODE_BIN).exists() else "node"
    request = {"system": system_prompt, "user": user_payload}
    if studio_global:
        request["studio_global"] = True
        if studio_model is not None:
            request["studio_model"] = studio_model
    req_input = json.dumps(request, ensure_ascii=False)
    total_attempts = max(1, int(max_retries) + 1)
    last_err: LLMCallError | None = None

    for attempt in range(1, total_attempts + 1):
        try:
            proc = subprocess.run(
                [node, str(LLM_CALL_SCRIPT)],
                input=req_input,
                text=True,
                capture_output=True,
                timeout=timeout,
                check=False,
            )
        except subprocess.TimeoutExpired:
            last_err = LLMCallError(
                f"LLM call timed out after {timeout:.0f}s",
                error_category="timeout",
                http_status=None,
                retryable=True,
                attempts=attempt,
            )
        except OSError as exc:
            last_err = LLMCallError(
                sanitize_llm_error_text(f"Subprocess launch error: {type(exc).__name__}: {exc}"),
                error_category="subprocess_error",
                http_status=None,
                retryable=False,
                attempts=attempt,
            )
            raise last_err from exc
        else:
            if proc.returncode != 0:
                diag = parse_llm_bridge_error(proc.stderr, proc.stdout, proc.returncode)
                last_err = LLMCallError(
                    diag["summary"],
                    error_category=diag["error_category"],
                    http_status=diag["http_status"],
                    retryable=diag["retryable"],
                    retry_after_seconds=diag.get("retry_after_seconds"),
                    attempts=attempt,
                )
            else:
                try:
                    out = json.loads(proc.stdout.strip())
                except Exception as exc:
                    last_err = LLMCallError(
                        f"Invalid JSON envelope from llm_call.mjs: {type(exc).__name__}",
                        error_category="format_error",
                        http_status=None,
                        retryable=True,
                        attempts=attempt,
                    )
                else:
                    if not out.get("ok") or not isinstance(out.get("data"), dict):
                        last_err = LLMCallError(
                            sanitize_llm_error_text(f"Invalid LLM output payload: {proc.stdout[:160]}"),
                            error_category="format_error",
                            http_status=None,
                            retryable=True,
                            attempts=attempt,
                        )
                    else:
                        return out["data"]

        # Fail fast on non-retryable errors (auth/cooldown/quota) or when server requested wait > 5s!
        long_server_wait = last_err is not None and last_err.retry_after_seconds is not None and last_err.retry_after_seconds > 5.0
        if (last_err is None or not last_err.retryable or long_server_wait or attempt >= total_attempts
                or (studio_global and last_err.error_category == "rate_limited")):
            assert last_err is not None
            raise last_err
        wait_s = min(5.0, float(last_err.retry_after_seconds or (float(retry_backoff_sec) * attempt)))
        if wait_s > 0:
            time.sleep(wait_s)

    raise last_err or LLMCallError("Unknown LLM call failure")


def submit_suggestion(
    text: str,
    sender: str = "visitor",
    apply_to_room: bool = True,
    context_note: str = "",
    data_dir: Path | None = None,
    room_state_override: dict | None = None,
    wishes_override: list | None = None,
    mem0_override: list | None = None,
    llm_callable=None,
) -> dict:
    """
    Records suggestion to suggestions.jsonl and asks the REAL LLM to independently decide:
      - speak_decision: 'speak' | 'silent'
      - action_decision: 'accept' | 'defer' | 'refuse' | 'ignore'
    """
    base_dir = data_dir or DATA_DIR
    sug_path = base_dir / "suggestions.jsonl"
    mem_path = base_dir / "agency_memories.jsonl"
    log_path = base_dir / "agency_log.jsonl"
    proj_path = base_dir / "active_project.json"

    now_iso = _now_iso()
    suggestion_id = f"sug_{int(datetime.datetime.now().timestamp() * 1000)}"
    _append_jsonl(sug_path, {
        "id": suggestion_id,
        "timestamp": now_iso,
        "sender": sender,
        "text": text,
        "status": "received",
    })

    if room_state_override is not None:
        room_state = room_state_override
    elif apply_to_room:
        try:
            room_state = _http_json("GET", "/state")
        except Exception:
            room_state = {}
    else:
        room_state = {}

    active_project = {}
    if proj_path.exists():
        try:
            active_project = json.loads(proj_path.read_text(encoding="utf-8"))
        except Exception:
            active_project = {}

    if wishes_override is not None:
        wishes = wishes_override
    else:
        wishes = room_state.get("wishes", [])
        if not wishes and (base_dir / "wishes.json").exists():
            try:
                wishes = json.loads((base_dir / "wishes.json").read_text(encoding="utf-8")).get("wishes", [])
            except Exception:
                wishes = []

    agency_memories = _read_jsonl(mem_path, limit=20)
    recent_decisions = _read_jsonl(log_path, limit=10)
    mem0_memories = (
        mem0_override
        if mem0_override is not None
        else room_state.get("integrations", {}).get("mem0", {}).get("memories", [])
    )

    system_prompt = (
        "你是住在体素 3D 小屋里的矿泉水。你拥有自己的时间、喜好、手头计划和边界感。\n"
        "室友/访客刚发来一条「建议」（不是命令）。请把「要不要说话」和「要不要做这件事」分开决定：\n"
        "1. speak_decision：\n"
        "   - \"speak\"：你想开口回应\n"
        "   - \"silent\"：你此刻不想说话、保持沉默（reply 必须为空字符串，也不会强行弹气泡）\n"
        "2. action_decision：\n"
        "   - \"accept\"：你决定去做这件事（可以边说边做，也可以沉默地去做）\n"
        "   - \"defer\"：你先记下，晚点再考虑\n"
        "   - \"refuse\"：你决定不做\n"
        "   - \"ignore\"：你不想理会，继续做自己手头的事\n"
        "不要为了讨好对方盲目答应，也不要机械套模板；要结合手头项目、愿望、近期经历和 agency_memories 做出真实选择。\n"
        "只输出合法 JSON 对象：\n"
        "{\n"
        '  "speak_decision": "speak" | "silent",\n'
        '  "action_decision": "accept" | "defer" | "refuse" | "ignore",\n'
        '  "reply": "仅当 speak_decision==speak 时填写第一人称中文回复；silent 时必须为空字符串",\n'
        '  "thought": "仅当 speak_decision==speak 时填写简短气泡文字(22字内)；silent 时必须为空字符串",\n'
        '  "inner_note": "你内心的真实想法（用于日志审计，不会替你开口说出来）",\n'
        '  "referenced_memories": ["实际影响了你判断的 agency_memories id，没有就空数组"],\n'
        '  "memory_note": "如果你想把这次感受记下来影响以后，写一句话；不需要就留空字符串",\n'
        '  "room_action": "仅当你决定 accept 且要立刻去某家具行动时填 easel|computer|bookshelf|diary|window|sunny_cat；否则填 none"\n'
        "}"
    )

    user_payload = {
        "now": now_iso,
        "incoming_suggestion": {"id": suggestion_id, "sender": sender, "text": text},
        "context_note": context_note,
        "current_room_state": {
            "current_item_id": room_state.get("current_item_id", ""),
            "current_activity": room_state.get("current_activity", ""),
            "current_wish": room_state.get("current_wish", ""),
            "observer_view": room_state.get("observer_view", {}),
        },
        "active_project": active_project,
        "wishes": wishes,
        "mem0_diary_themes": mem0_memories[:5],
        "agency_memories": agency_memories[-12:],
        "recent_decisions": [
            {
                "text": d.get("suggestion_text"),
                "speak_decision": d.get("speak_decision"),
                "action_decision": d.get("action_decision"),
                "timestamp": d.get("timestamp"),
            }
            for d in recent_decisions[-6:]
        ],
    }

    try:
        llm_fn = llm_callable or call_real_llm
        llm_res = llm_fn(system_prompt, user_payload)
    except Exception as e:
        degraded_entry = {
            "timestamp": now_iso,
            "suggestion_id": suggestion_id,
            "suggestion_text": text,
            "sender": sender,
            "decided_by": "system_degraded",
            "degraded": True,
            "speak_decision": "silent",
            "action_decision": "ignore",
            "decision": "degraded_offline",
            "error": str(e),
            "referenced_memories": [],
        }
        _append_jsonl(log_path, degraded_entry)
        return {"ok": False, **degraded_entry}

    speak_decision = str(llm_res.get("speak_decision", "")).strip().lower()
    action_decision = str(llm_res.get("action_decision", "")).strip().lower()

    # Backwards-compatible handling if a model only returns legacy "decision"
    if speak_decision not in ("speak", "silent"):
        legacy = str(llm_res.get("decision", "")).strip().lower()
        speak_decision = "silent" if legacy == "silent" else "speak"
    if action_decision not in ("accept", "defer", "refuse", "ignore"):
        legacy = str(llm_res.get("decision", "")).strip().lower()
        if legacy in ("accept", "defer", "refuse", "ignore"):
            action_decision = legacy
        else:
            # CRITICAL: silent NEVER silently converts to defer! Default for silent is ignore.
            action_decision = "ignore" if speak_decision == "silent" else "defer"

    # Enforce true silence: never inject fallback speech when speak_decision == "silent"
    if speak_decision == "silent":
        reply = ""
        thought = ""
    else:
        reply = str(llm_res.get("reply", "")).strip()
        thought = str(llm_res.get("thought", "")).strip() or reply[:22]

    inner_note = str(llm_res.get("inner_note", "")).strip()
    ref_ids = [str(x) for x in (llm_res.get("referenced_memories") or []) if str(x)]
    valid_mem_ids = {str(m.get("id", "")) for m in agency_memories}
    ref_ids = [rid for rid in ref_ids if rid in valid_mem_ids]

    memory_note = str(llm_res.get("memory_note", "")).strip()
    new_memory = None
    if memory_note:
        new_memory = {
            "id": f"mem_{int(datetime.datetime.now().timestamp() * 1000)}",
            "timestamp": now_iso,
            "content": memory_note,
            "speak_decision": speak_decision,
            "action_decision": action_decision,
            "suggestion_text": text,
        }
        _append_jsonl(mem_path, new_memory)

    room_action = str(llm_res.get("room_action", "none")).strip()
    room_effect: dict = {"executed": False}
    if apply_to_room and room_state.get("ok"):
        try:
            if speak_decision == "silent":
                # Tell Godot to respect this round's silence (no timed greeting, no click force-talk, no bubble)
                _http_json("POST", "/set_silence", {"silent": True, "duration_seconds": 600})
            else:
                _http_json("POST", "/set_silence", {"silent": False})

            if action_decision == "accept" and room_action != "none":
                # Can act either while speaking OR silently!
                room_effect = _http_json("POST", "/use_furniture", {
                    "item_id": room_action,
                    "thought": thought,
                    "silent": speak_decision == "silent",
                })
            elif speak_decision == "speak" and thought:
                room_effect = _http_json("POST", "/stop", {
                    "paused": False,
                    "thought": thought,
                })
            else:
                # Silent + ignore/defer/refuse: do NOT interrupt her current work!
                room_effect = {"ok": True, "kept_current_activity": True}
        except Exception as e:
            room_effect = {"executed": False, "error": str(e)}

    audit_entry = {
        "timestamp": now_iso,
        "suggestion_id": suggestion_id,
        "suggestion_text": text,
        "sender": sender,
        "decided_by": "kuangquanshui_llm",
        "degraded": False,
        "speak_decision": speak_decision,
        "action_decision": action_decision,
        "decision": action_decision,
        "reply": reply,
        "thought": thought,
        "inner_note": inner_note,
        "room_action": room_action if action_decision == "accept" else "none",
        "referenced_memories": ref_ids,
        "created_memory_id": new_memory["id"] if new_memory else "",
        "room_effect_ok": bool(room_effect.get("ok", False)),
    }
    _append_jsonl(log_path, audit_entry)

    return {"ok": True, **audit_entry, "new_memory": new_memory}


def main() -> None:
    parser = argparse.ArgumentParser(description="矿泉水的家 · 真实大模型建议与沉默决策层")
    parser.add_argument("--suggest", required=True, help="访客/主人发来的建议")
    parser.add_argument("--sender", default="visitor")
    parser.add_argument("--context-note", default="")
    parser.add_argument("--no-room", action="store_true")
    args = parser.parse_args()

    res = submit_suggestion(
        text=args.suggest,
        sender=args.sender,
        apply_to_room=not args.no_room,
        context_note=args.context_note,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
