"""Bounded private feedback. No scheduled retries or implicit source endorsements."""
import fcntl
import hashlib
import json
import re
from urllib.parse import urlsplit

from studio.context import ActionResult
from home_storage import atomic_write_json


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def sources(plan, payload):
    ids = plan.get("reference_decision_ids")
    if not isinstance(ids, list):
        return []
    refs = []
    for row in payload.get("recent_tool_results") or []:
        if row.get("action") != "web_read" or not row.get("ok") or row.get("decision_id") not in ids:
            continue
        data = row.get("result_digest") or {}
        try:
            url = urlsplit(data.get("url") or "")
            if url.scheme not in ("http", "https") or not url.hostname or url.username or url.password:
                continue
        except ValueError:
            continue
        if data.get("excerpt"):
            refs.append({"decision_id": row["decision_id"], "host": url.hostname,
                         "excerpt_sha256": _digest(data["excerpt"]), "untrusted_reference": True})
    return refs[-4:]


def debug_context(history, redact):
    """A successful invocation says nothing about another project, input or assertion."""
    cases = {}
    for row in history:
        out = row.get("outcome") or {}
        run = out.get("run") or {}
        if out.get("tool_card") or not isinstance(run, dict) or not run.get("script_rel_path") or not run.get("run_argv"):
            continue
        if not run.get("script_sha256") or out.get("run_target_mismatch"):
            continue
        scope = (row.get("project_id") or "", row.get("goal_id") or "")
        if not any(scope):
            continue
        driver = out.get("test_run") or {}
        key = (*scope, run["script_rel_path"], _digest([run["run_argv"], driver.get("run_argv")]))
        refs = (row.get("references") or {}).get("web_reads", [])
        receipt = {"decision_id": row.get("decision_id"), "version": run["script_sha256"],
                   "test_digest": out.get("test_digest", ""), "web_reads": refs}
        if run.get("ok") is False or run.get("output_matches") is False or driver.get("ok") is False or out.get("test_passed") is False:
            error = str(out.get("error") or run.get("stderr") or run.get("error") or "")
            cases.pop(key, None)
            cases[key] = {"project_id": scope[0], "goal_id": scope[1], "file": key[2],
                          "command_sha256": key[3], "failure": receipt,
                          "kind": "timeout" if "timed out" in error.lower() else
                                  "service_error" if run.get("returncode") == -1 else "execution_error",
                          "error": redact(error, 180), "status": "unresolved"}
        elif key in cases and run.get("ok") is True and run.get("returncode") == 0:
            case = cases[key]
            case["later_run"] = receipt
            previous = case["failure"]
            case["same_recorded_tests"] = bool(previous["test_digest"] and
                                                previous["test_digest"] == receipt["test_digest"])
            case["version_changed"] = previous["version"] != receipt["version"]
            case["status"] = "same_command_passed"
    return list(cases.values())[-5:]


def dispatch_once(handler, context, plan):
    """Persist a claim before invocation. Unknown completion is never an invitation to retry."""
    operation = plan.get("operation_id") or context.decision_id
    action = context.action

    def reject(status, prior=""):
        return ActionResult({"ok": False, "action": action, "execution_status": status,
                             "original_decision_id": prior})

    if not isinstance(operation, str) or not re.fullmatch(r"[a-zA-Z0-9_.:-]{1,128}", operation):
        return reject("invalid_operation_id")
    root = context.base_dir / ".studio_operations"
    path = root / _digest(operation)
    fingerprint = _digest({k: v for k, v in plan.items()
                           if k not in ("thought", "public_note", "reference_decision_ids")})
    # The pending record is the claim. Never create an empty claim before the intent.
    pending = root / "pending" / path.name
    try:
        root.mkdir(exist_ok=True, mode=0o700)
        with (root / ".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if pending.exists() or path.exists():
                old = json.loads((pending if pending.exists() else path).read_text())
                status = "operation_already_claimed" if old.get("request") == fingerprint else "operation_id_conflict"
                return reject(status, old["decision_id"])
            atomic_write_json(pending, {"request": fingerprint, "decision_id": context.decision_id,
                                        "action": action, "operation_id": operation, "at": context.now_iso,
                                        "project_id": str(plan.get("project_id") or "")[:96],
                                        "goal_id": str(plan.get("goal_id") or "")[:96],
                                        "state": "completion_unknown"})
    except (OSError, KeyError, ValueError, TypeError):
        return reject("operation_claim_unavailable")
    try:
        result = handler(context, plan)
    except Exception as exc:
        return ActionResult({"action": action, "ok": False, "execution_status": "completion_unknown",
                             "operation_id": operation, "error": type(exc).__name__})
    result[0]["operation_id"] = operation
    return result


def finish_claim(base, record, project):
    """After the durable history append, retain only ambiguous outcomes or a failed handoff."""
    outcome = record.get("outcome") or {}
    op = outcome.get("operation_id")
    if not op:
        return
    root = base / ".studio_operations"
    path = root / _digest(op)
    pending = root / "pending" / path.name
    claim = json.loads(pending.read_text())
    if claim.get("decision_id") != record["decision_id"]:
        return
    status = record.get("execution_status")
    claim.update(status=status, project_receipt=project, state="recorded" if status != "completion_unknown" else status)
    atomic_write_json(path, claim)
    if status == "completion_unknown":
        return
    if project.get("reason") in ("project_write_failed", "ambiguous_goal"):
        note = json.loads(pending.read_text())
        note.update(state=project["reason"], execution_status=status)
        atomic_write_json(pending, note)
    else:
        pending.unlink(missing_ok=True)


def pending_operations(base):
    rows = []
    for path in (base / ".studio_operations" / "pending").glob("*"):
        try:
            row = json.loads(path.read_text())
            if isinstance(row, dict) and row.get("decision_id"):
                rows.append({k: str(row.get(k, ""))[:128] for k in (
                    "decision_id", "operation_id", "action", "state", "execution_status", "at",
                    "project_id", "goal_id")})
        except (OSError, ValueError):
            continue
    return sorted(rows, key=lambda row: row["at"])[-8:]
