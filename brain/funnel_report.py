#!/usr/bin/env python3
"""《矿泉水的家》每日创造漏斗与五项自然里程碑自动报表 (Daily Creation Funnel & Milestone Reporter)

从 studio_history.jsonl、.home_life/、
tools/registry.json、tools/reuse_ledger.jsonl 自动汇总：
  1. 五层创造漏斗：想法 (idea) → 写代码/建模 (code_written) → 测试/预览通过 (test_passed)
     → 进入房间 (entered_room) → 工具/作品复用 (reused)
  2. 严格按来源分为四栏，隔离实验与开发者调用绝不混入自然运行：
     - natural: trigger_source in ("scheduled_heartbeat", "focus_continuation")
     - isolated: trigger_source starts with "isolated" / "test" / "round"
     - developer: manual / developer，其他来源记 unknown
  3. 第 55 轮五项无人干预正式自然里程碑实时取证（附 decision_id 列表，零证据即待验收）。

用法：
  python3 -B brain/funnel_report.py             # 打印 Markdown 摘要
  python3 -B brain/funnel_report.py --json      # 输出完整 JSON
"""
from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path

if __package__:
    from .workspace_location import active_root
    from .furniture_evidence import FurnitureEvidence, unique_events
else:
    from workspace_location import active_root
    from furniture_evidence import FurnitureEvidence, unique_events

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATA_DIR = PROJECT_ROOT / "data"
DEFAULT_WS_ROOT = active_root(Path.home())

NATURAL_TRIGGERS = frozenset({"scheduled_heartbeat", "focus_continuation"})
IDEA_ACTIONS = frozenset({"propose_project", "update_long_project"})
WRITE_ACTIONS = frozenset({"code_workspace", "write_scene_code", "blender_model"})
ENTER_ROOM_ACTIONS = frozenset({"install_project", "workspace_to_room", "deploy_preview", "world_expand"})


def classify_provenance(trigger_source: str | None) -> str:
    ts = str(trigger_source or "").strip().lower()
    if ts in NATURAL_TRIGGERS and trigger_source == ts:
        return "natural"
    if ts.startswith(("isolated", "test", "round", "eval", "probe")):
        return "isolated"
    if ts.startswith(("manual", "developer")):
        return "developer"
    return "unknown"


def _read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
            if isinstance(row, dict):
                out.append(row)
        except ValueError:
            continue
    return out


def _empty_bucket() -> dict:
    return {
        "heartbeats": 0,
        "quiet_or_rest": 0,
        "llm_errors": 0,
        "idea": 0,
        "code_written": 0,
        "test_passed": 0,
        "entered_room": 0,
        "tool_saved_verified": 0,
        "reused": 0,
        "decision_ids_by_stage": {
            "idea": [],
            "code_written": [],
            "test_passed": [],
            "entered_room": [],
            "reused": [],
        },
    }


def _bump(bucket: dict, stage: str, did: str) -> None:
    bucket[stage] = int(bucket.get(stage, 0)) + 1
    if did and stage in bucket["decision_ids_by_stage"]:
        arr = bucket["decision_ids_by_stage"][stage]
        if did not in arr and len(arr) < 12:
            arr.append(did)


ROUND55_START_ISO = "2026-12-18T06:27:00"
CODE_FILE_EXTS = (".py", ".js", ".mjs", ".gd", ".gdshader")


SOURCES = ("natural", "isolated", "developer", "unknown")
MILESTONES = ("m1_same_project_fix_reverify", "m2_model_inspect_revise",
              "m3_deploy_and_use_in_room", "m4_expand_room_and_enter",
              "m5_cross_period_tool_reuse")


def mapping(v):
    return v if isinstance(v, dict) else {}


def _version(o):
    rel, sha = o.get("written_rel_path"), o.get("written_sha256")
    w, run = mapping(o.get("write")), mapping(o.get("run"))
    # Older writers supplied only nested path/hash. A real write still counts,
    # but a pre-binding record can never establish same-version execution.
    if "written_rel_path" not in o and "written_sha256" not in o:
        rel, sha = w.get("path"), w.get("source_sha256")
        return bool(isinstance(rel, str) and rel.lower().endswith(CODE_FILE_EXTS)
                    and sha and sha == o.get("source_sha256") and w.get("ok")), False
    written = bool(isinstance(rel, str) and rel.lower().endswith(CODE_FILE_EXTS)
                   and sha and w.get("ok") and sha == w.get("source_sha256"))
    executed = (written and o.get("tested") is True and o.get("ran_written_version") is True
                and rel == o.get("run_script_rel_path") == run.get("script_rel_path")
                and sha == o.get("run_script_sha256") == run.get("script_sha256")
                and sha == o.get("source_sha256")
                and isinstance(o.get("run_argv"), list) and bool(o["run_argv"])
                and o["run_argv"] == run.get("run_argv") and type(run.get("returncode")) is int)
    return written, executed


def _check_identity(o):
    """Match the same validation independently of the process exit code."""
    run, driver = mapping(o.get("run")), mapping(o.get("test_run"))
    digest = str(o.get("test_digest") or "")
    if digest.startswith("driver:"):
        if (driver.get("not_started") is True and run.get("ok") is False
                and type(run.get("returncode")) is int and run["returncode"] > 0
                and driver.get("script_rel_path") and driver["script_rel_path"] != o.get("written_rel_path")
                and driver.get("script_sha256") and digest == "driver:" + driver["script_sha256"]
                and driver.get("run_argv") and driver.get("planned_assert_digest")):
            return (digest, json.dumps(driver["run_argv"]), driver["planned_assert_digest"])
        if not (driver.get("observed_module") == {"path": o.get("written_rel_path"), "sha256": o.get("written_sha256")}
                and driver.get("script_rel_path") and driver["script_rel_path"] != o.get("written_rel_path")
                and driver.get("script_sha256") and digest == "driver:" + driver["script_sha256"]
                and driver.get("assert_digest") and driver.get("run_argv") and run.get("ok")
                and type(driver.get("returncode")) is int and driver["returncode"] >= 0
                and driver.get("ok") is (driver["returncode"] == 0)):
            return ""
        return (digest, json.dumps(driver["run_argv"]), driver["assert_digest"])
    if digest.startswith("stdout:"):
        expected = run.get("expected_stdout_sha256")
        if not (expected and digest == "stdout:" + expected and run.get("stdout_sha256")
                and run.get("output_matches") is (expected == run["stdout_sha256"])):
            return ""
    elif "assert_digest" in run and digest != run.get("assert_digest"):
        if not (digest and run.get("ok") is False and type(run.get("returncode")) is int and run["returncode"] > 0
                and digest == run.get("unreached_assert_digest")):
            return ""
    return digest


def _source(h):
    return "isolated" if h.get("isolated") is True else classify_provenance(h.get("trigger_source"))


def _installation(o, wid, act):
    i = mapping(o.get("install") or mapping(o.get("deploy")).get("install"))
    r = mapping(i.get("live_readback"))
    room, sha = i.get("room_id"), i.get("source_sha256")
    if act == "workspace_to_room":
        run = mapping(o.get("run"))
        if not (run.get("ok") and run.get("returncode") == 0 and run.get("script_rel_path")
                and o.get("script_sha256") and o["script_sha256"] == run.get("script_sha256")
                and o.get("scene_sha256") == sha):
            return None
    if (wid and i.get("id") == wid and i.get("ok") and sha and room
            and mapping(r.get("live_item_versions")).get(wid) == sha
            and o.get("scene_sha256", sha) == sha
            and room == r.get("live_room_id") == r.get("room_id")
            and all(r.get(k) is True for k in ("disk_verified", "verified", "synced", "ok"))):
        return (room, wid, sha)


def _preview(o):
    blender = mapping(o.get("blender"))
    wrapped = mapping(blender.get("preview"))
    return mapping(o.get("preview") or wrapped.get("preview"))


def _world_receipt(o):
    """Check both sides of a room transition, including the active room on entry."""
    sync = mapping(o.get("live_sync"))
    rb = mapping(sync.get("readback"))
    if not (o.get("sync_state") == "synced" and sync.get("synced") is True and not sync.get("skipped")
            and rb.get("ok") is True and rb.get("active_room_id")
            and type(rb.get("room_count")) is int and rb["room_count"] >= 2
            and type(rb.get("world_version")) is int):
        return False
    if o.get("op") == "enter_room":
        result = mapping(o.get("result"))
        return (rb["active_room_id"] == o.get("room_id") == result.get("room_id")
                and result.get("ok") is True and isinstance(rb.get("character_grid"), list)
                and len(rb["character_grid"]) == 2 and rb["character_grid"] == result.get("grid"))
    exp = mapping(o.get("expansion"))
    return (exp.get("ok") is True and exp.get("room_id") == o.get("room_id")
            and exp.get("world_version") == rb["world_version"] == o.get("world_version"))


def _activity_rows(base):
    for path in sorted((base / ".home_life").glob("????-??-??.jsonl")):
        yield from _read_jsonl(path)


def _activities(base, conflicts=None):
    events, ambiguous = unique_events(e for e in _activity_rows(base)
                                      if not (e.get("isolated") or e.get("is_test") or e.get("test")))
    if conflicts is not None:
        conflicts.extend(sorted(ambiguous))
    for e in events.values():
        if (e.get("source") == "autonomous_studio"
                    and e.get("room_id") and e.get("actual") and e["actual"] != "idle"
                    and e.get("status") == "completed"
                    and e.get("reached_target") is True and e.get("contact") is not False
                    and all(isinstance(e.get(k), str) and len(e[k]) >= 19 for k in ("started", "ended"))
                    and e["ended"] >= e["started"]):
            yield e["decision_id"], e


def _confirmed_call(row, h):
    run = mapping(mapping(h.get("outcome")).get("run"))
    n, sha = row.get("call_count"), row.get("tool_sha256")
    outcome = mapping(h.get("outcome"))
    if (h.get("ok") is not True or h.get("degraded") or outcome.get("ok") is False
            or outcome.get("run_target_mismatch") or outcome.get("test_passed") is False
            or run.get("output_matches") is False
            or (run.get("stdout_sha256") and run["stdout_sha256"] != row.get("output_sha256"))
            or (outcome.get("tool_card") and (h.get("execution_status")!="tool_reused"
                or h.get("work_id")!=row.get("tool_id") or outcome.get("source_sha256")!=sha))
            or (not h.get("isolated") and row.get("provenance") != h.get("trigger_source"))
            or h.get("action") not in ("workspace_to_room", "code_workspace", "world_expand", "preview_world")):
        return False
    if not (type(n) is int and n > 0 and sha and row.get("tool_id") and run.get("ok")
            and run.get("returncode") == 0 and row.get("output_sha256")
            and all(row.get(k) and row[k] == run.get(k)
                    for k in ("script_rel_path", "script_sha256", "run_argv"))):
        return False
    return any(t.get("id") == row["tool_id"] and type(t.get("call_count")) is int and t["call_count"] == n
               and t.get("verified") is True and t.get("loaded_from_tools") is True and t.get("invoked") is True
               and t.get("actual_sha256") == t.get("source_sha256") == sha
               and all(t.get(k) == row.get(k) for k in ("input_signature", "input_evidence", "output_sha256"))
               for t in run.get("reused_tools") or [] if isinstance(t, dict))


def unique_calls(ledger, rejected):
    # Conflicting receipts have no winner, even if one looks individually valid.
    unique, conflicts = {}, set()
    for row in ledger:
        fields = (row.get("decision_id"), row.get("tool_id"))
        if not all(isinstance(k,str) and k for k in fields):
            continue
        if fields in unique:
            if row != unique[fields]:
                conflicts.add(fields)
            rejected["duplicate_reuse"].append(fields[0])
        else:
            unique[fields] = row
    for key,row in unique.items():
        if key not in conflicts:
            yield row


def creation_facts(h):
    """One source of truth for both project handoffs and acceptance reports."""
    act, status, wid = h.get("action"), h.get("execution_status"), h.get("work_id")
    o = mapping(h.get("outcome"))
    ok = h.get("ok") is True and not h.get("degraded")
    written, executed = _version(o)
    run = mapping(o.get("run"))
    passed = (act == "code_workspace" and executed and ok and status == "executed_passed"
              and run.get("ok") and run.get("returncode") == 0 and o.get("test_passed") is True
              and run.get("output_matches") is not False
              and (not o.get("test_run") or (mapping(o["test_run"]).get("ok") and _check_identity(o))))
    p = _preview(o)
    draft = act == "scene_draft_tool" and o.get("op") == "preview_model"
    previewed = (ok and (draft or act in ("preview_world", "blender_model", "workspace_to_room"))
                 and status in ("preview_verified", "blender_preview_verified")
                 and p.get("verified_preview") and wid and p.get("preview_id") == ("draft_" + wid if draft else wid) and p.get("source_sha256"))
    install = _installation(o, wid, act) if ok and act in ENTER_ROOM_ACTIONS and status in (
        "installed", "installed_verified", "deployed_verified") else None
    op, room = o.get("op"), o.get("room_id")
    expanded = (act == "world_expand" and op in ("expand_from_script", "deploy_expansion")
                and room and ok and o.get("disk_state") == "written" and _world_receipt(o))
    receipt = mapping(o.get("tool"))
    entry, check = mapping(receipt.get("tool")), mapping(receipt.get("verify"))
    verified = (act == "save_reusable_tool" and ok and status == "tool_verified_saved"
                and o.get("verified") is True and receipt.get("ok") is True
                and entry.get("verified") is True and check.get("ok") is True and check.get("returncode")==0
                and check.get("script_sha256")==entry.get("source_sha256")==o.get("source_sha256")
                and wid and entry.get("id")==wid and o.get("source_sha256"))
    return dict(written=written, executed=executed, passed=bool(passed), preview=p,
                previewed=bool(previewed), install=install, expanded=bool(expanded), saved_sha=verified,
                verified=bool(passed or previewed or install or expanded or verified))


def generate_funnel_report(data_dir: Path | None = None, ws_root: Path | None = None,
                           since_iso: str = "", milestone_since_iso: str = ROUND55_START_ISO) -> dict:
    base, ws = data_dir or DEFAULT_DATA_DIR, ws_root or DEFAULT_WS_ROOT
    history = _read_jsonl(base / "studio_history.jsonl")
    ledger = _read_jsonl(ws / "tools" / "reuse_ledger.jsonl")
    try:
        tools = mapping(json.loads((ws / "tools" / "registry.json").read_text(encoding="utf-8"))).get("tools") or []
    except (ValueError, OSError):
        tools = []
    def buckets():
        return {k: _empty_bucket() for k in SOURCES}
    totals, days = buckets(), defaultdict(buckets)
    evidence = {k: [] for k in MILESTONES}
    def credit(index, *ids):
        evidence[MILESTONES[index-1]].append(list(ids))
    rejected = defaultdict(list)
    failures, previews, inspected, installs, expansions, visits, saved = {}, {}, {}, {}, {}, {}, {}
    usage = FurnitureEvidence()
    ambiguous = []
    completed = dict(_activities(base, ambiguous))
    if ambiguous:
        rejected["conflicting_activity"] = ambiguous
    writes, waiting, installed_versions = {}, {}, {}
    records, periods = {}, {}
    conflicts = set()
    for h in history:
        did = h.get("decision_id")
        if did and did in records and records[did] != h:
            conflicts.add(did)
        if did:
            records[did] = h
    seen = set()
    for order, h in enumerate(history):
        ts = str(h.get("timestamp") or "")
        if ts < since_iso:
            continue
        did = h.get("decision_id") or ""
        if did and did in seen:
            rejected["duplicate_or_conflicting_id"].append(did)
            continue
        seen.add(did)
        trigger = h.get("trigger_source")
        prov = _source(h)
        root = h.get("focus_root_decision_id")
        if (not did or did in conflicts or len(ts) < 19
                or (prov == "natural" and trigger == "focus_continuation" and root not in periods)):
            prov = "unknown"
            rejected["missing_or_ambiguous_origin"].append(did or f"row-{order+1}")
        if prov == "natural":
            periods[did] = (order, periods[root][1] if trigger == "focus_continuation" else did)
        group = (days[ts[:10] or "unknown"][prov], totals[prov])
        act, status, wid = h.get("action"), h.get("execution_status"), h.get("work_id")
        o = mapping(h.get("outcome"))
        ok = h.get("ok") is True and not h.get("degraded")
        def count(stage):
            for b in group:
                _bump(b, stage, did)
        count("heartbeats")
        if h.get("degraded") or status == "llm_error":
            count("llm_errors")
            continue
        if act in ("do_nothing", "keep_current", "rest"):
            count("quiet_or_rest")
        if ok and act in IDEA_ACTIONS:
            count("idea")
        facts = creation_facts(h)
        written, executed, run = facts["written"], facts["executed"], mapping(o.get("run"))
        p, passed, previewed = facts["preview"], facts["passed"], facts["previewed"]
        install, expanded, verified = facts["install"], facts["expanded"], facts["saved_sha"]
        op, room = o.get("op"), o.get("room_id")
        project = (h.get("project_id") or "", h.get("goal_id") or o.get("goal_id") or "")
        writer = ""
        if written:
            path = o.get("written_rel_path") or mapping(o.get("write")).get("path")
            writes.pop(path, None)
            if prov == "natural" and ts >= milestone_since_iso and any(project) and o.get("written_sha256"):
                writes[path] = (project, o["written_sha256"], did, o["write"])
        elif (act == "code_workspace" and prov == "natural" and mapping(o.get("write")).get("skipped")
              and o.get("run_script_rel_path") in writes):
            path = o["run_script_rel_path"]
            prior_project, prior_sha, prior_id, prior_write = writes[path]
            if project == prior_project and prior_sha == o.get("run_script_sha256"):
                # A later run may verify an earlier write. Keep both decisions in evidence.
                o = dict(o, written_rel_path=path, written_sha256=prior_sha, write=prior_write)
                joined = creation_facts(dict(h, outcome=o))
                executed, passed, writer = joined["executed"], joined["passed"], prior_id
        if act in WRITE_ACTIONS and not (act=="code_workspace" and o.get("tool_card")):
            if ((act == "code_workspace" and written)
                    or (act == "write_scene_code" and o.get("source_sha256") and o.get("draft_path"))
                    or (act == "blender_model" and mapping(o.get("blender")).get("glb_sha256") and o.get("source_sha256"))):
                count("code_written")
            else:
                rejected["no_verified_write"].append(did)
        if passed or previewed:
            count("test_passed")
        elif act == "code_workspace" and status == "executed_passed":
            rejected["not_same_written_version"].append(did)
        if install or expanded:
            count("entered_room")
        if verified:
            count("tool_saved_verified")
        if act == "workshop" and ok and did and did not in conflicts:
            if usage.workshop(h, installs, prov == "natural" and ts >= milestone_since_iso):
                count("entered_room")
        if prov != "natural" or ts < milestone_since_iso:
            continue
        if verified:
            saved.setdefault((wid, verified), (order, did))
        if act == "code_workspace" and executed:
            key = (project, o["written_rel_path"], json.dumps(o["run_argv"]), _check_identity(o))
            if any(project) and key[-1]:
                if status == "executed_failed" and (
                        (isinstance(key[-1], tuple) and mapping(o.get("test_run")).get("ok") is False)
                        or (run["returncode"] > 0 and run.get("ok") is False)
                        or (run["returncode"] == 0 and run.get("output_matches") is False
                            and key[-1] == "stdout:" + str(run.get("expected_stdout_sha256") or ""))):
                    failures[key] = (did, o["written_sha256"], writer)
                if passed and key in failures:
                    old, sha, old_writer = failures[key]
                    if sha != o["written_sha256"]:
                        del failures[key]
                        credit(1, *(x for x in (old_writer, old, writer, did) if x))
        if previewed and wid and p.get("model_sha256") and p.get("capture_sha256"):
            pid = p["preview_id"]
            views = mapping(p.get("view_hashes")) or {"main": p["capture_sha256"]}
            scope = (("project", project[0]) if project[0] else ("goal", project[1]))
            item = p.get("item_id")
            identity = ("item", item) if scope[1] and item and item != "ws_obj" else ("preview", pid)
            key = (scope, mapping(p.get("room_binding")).get("room_id", ""), identity)
            # An explicit predecessor also lets a renamed item keep its history within this scope.
            predecessor = mapping(p.get("revises"))
            prior = previews.get((predecessor.get("preview_id"), predecessor.get("source_sha256")), {}).get(scope)
            old_key = key
            if prior and prior["key"][:2] == key[:2] and scope[1]:
                old_key = prior["key"]
            for angle, (old, look) in list(inspected.get(old_key, {}).items()):
                if (old["source"] != p["source_sha256"] and old["model"] != p["model_sha256"]
                        and views.get(angle) and views[angle] != old["views"][angle]
                        and (old_key == key or old == prior)):
                    credit(2, old["id"], look, did)
                    inspected.pop(old_key, None)
                    break
            previews.setdefault((pid, p["source_sha256"]), {})[scope] = dict(key=key, id=did, views=views,
                source=p["source_sha256"], model=p["model_sha256"])
        if act == "inspect_visual" and ok and o.get("vision_used"):
            versions = previews.get((wid, o.get("source_sha256")), {})
            look_scope = ("project", project[0]) if project[0] else ("goal", project[1])
            ver = versions.get(look_scope) if any(project) else (
                next(iter(versions.values())) if len(versions) == 1 else None)
            seen_views = mapping(mapping(o.get("visual")).get("seen_views"))
            matched = [k for k, digest in seen_views.items() if ver and digest and ver["views"].get(k) == digest]
            if matched:
                for angle in matched:
                    inspected.setdefault(ver["key"], {})[angle] = (ver, did)
            else:
                rejected["unconfirmed_preview_view"].append(did)
        if install:
            installs[install[:2]] = (install[2], did)
            installed_versions[install] = did
        if expanded:
            expansions[room] = [did]
            visits.pop(room, None)
            waiting.pop(room, None)
        elif (act == "world_expand" and op == "deploy_expansion" and room and o.get("disk_state") == "written"
              and o.get("sync_state") == "pending_sync" and mapping(o.get("expansion")).get("ok")
              and o["expansion"].get("room_id") == room and type(o.get("world_version")) is int
              and o["world_version"] == o["expansion"].get("world_version")
              and o.get("expansion_sha256") and o["expansion_sha256"] == o["expansion"].get("expansion_sha256")):
            waiting[room] = (o["expansion_sha256"], did, o.get("world_version"))
        if act == "world_expand" and ok and op in ("sync_world", "reconcile_world"):
            sync = mapping(o.get("live_sync"))
            rb = mapping(sync.get("readback"))
            for rid, (version, original, world_version) in list(waiting.items()):
                if (o.get("sync_state") == "synced" and sync.get("synced") and not sync.get("skipped")
                        and rb.get("ok") is True and rb.get("active_room_id")
                        and type(rb.get("room_count")) is int and rb["room_count"] >= 2
                        and world_version and rb.get("world_version") == o.get("world_version") == world_version
                        and mapping(o.get("confirmed_expansions")).get(rid) == version):
                    expansions[rid] = [original, did]
                    waiting.pop(rid)
                    count("entered_room")
        if act == "remove_furniture" and ok:
            installs.pop((mapping(o.get("remove")).get("room_id"), wid), None)
        if act in ("deploy_preview", "evaluate_project") and (
                (ok and status == "undone") or (status == "undo_unconfirmed" and mapping(o.get("undo")).get("restored_from"))):
            undo = mapping(o.get("undo"))
            rid = undo.get("room_id")
            restored = mapping(undo.get("restored_versions"))
            for key in list(installs):
                if key[0] == rid and restored.get(key[1]) != installs[key][0]:
                    del installs[key]
            if ok and mapping(undo.get("live_reload")).get("verified"):
                for iid, version in restored.items():
                    origin = installed_versions.get((rid, iid, version))
                    if origin:
                        installs[rid, iid] = (version, origin)
        if act == "world_expand" and op == "rollback_expansion" and (ok or o.get("disk_state") == "restored"):
            result = mapping(o.get("result"))
            removed = result.get("removed_room_ids")
            def affected(rid):
                return rid in removed if isinstance(removed, list) else rid not in (result.get("restored_rooms") or [])
            for table in (expansions, visits, waiting, installs, installed_versions):
                for key in list(table):
                    if affected(key[0] if isinstance(key, tuple) else key):
                        del table[key]
        if act == "world_expand" and ok and op == "enter_room" and room in expansions and _world_receipt(o):
            visits[room] = did
        if act == "daily_activity" and o.get("install_id"):
            if o.get("fixture_visible") is True:
                usage.counts["selected_visible"] += 1
            if o.get("facility_checked") is True:
                usage.counts["checked"] += 1
            if ok and status == "accepted" and did not in completed:
                usage.counts["unconfirmed_completion"] += 1
        if act == "daily_activity" and ok and status == "accepted" and did in completed:
            e = completed[did]
            item, rid = h.get("target_item") or o.get("item_id"), e["room_id"]
            if not item or item != e.get("object_id") or e["started"] < ts:
                continue
            sha, deploy = installs.get((rid, item), ("", ""))
            if sha:
                verdict = (usage.classify(h, e, deploy, records[deploy].get("timestamp"))
                           if sha == e.get("source_sha256") else "wrong_version")
                usage.counts[verdict] += 1
                if verdict == "functional":
                    operation = e.get("facility_op") or e["actual"]
                    usage.counts["op_" + operation] += 1
                    if (deploy, rid, item) not in usage.credited:
                        credit(3, deploy, did)
                        usage.credited.add((deploy, rid, item))
            if rid in visits:
                credit(4, *expansions.pop(rid), visits.pop(rid), did)

    calls = defaultdict(list)
    for row in unique_calls(ledger, rejected):
        did, ts = row.get("decision_id"), str(row.get("timestamp") or "")
        h = records.get(did, {})
        if ts < since_iso or str(h.get("timestamp") or "") < since_iso:
            continue
        prov = classify_provenance(row.get("provenance"))
        tool = (row.get("tool_id"), row.get("tool_sha256"))
        if (not did or did in conflicts or prov != _source(h)
                or (prov == "natural" and did not in periods) or not _confirmed_call(row, h)):
            rejected["unmatched_reuse"].append(did or "")
            continue
        for b in (days[ts[:10] or "unknown"][prov], totals[prov]):
            _bump(b, "reused", did)
        if (prov == "natural" and tool in saved and min(ts, h["timestamp"]) >= milestone_since_iso
                and periods[did][0] > saved[tool][0] and row.get("input_signature")
                and isinstance(row["input_signature"],str)
                and records[saved[tool][1]]["timestamp"] < h["timestamp"] <= ts
                and row.get("input_evidence") == "captured_full_arg_digest"):
            calls[tool].append((periods[did][0], periods[did][1], row["input_signature"], did))
    for tool, uses in calls.items():
        earlier = []
        for _, period, sig, did in sorted(uses):
            prior = next((old for session, value, old in earlier if session != period and value != sig
                          and records[old]["timestamp"] < records[did]["timestamp"]), None)
            if prior:
                credit(5, saved[tool][1], prior, did)
                break
            earlier.append((period, sig, did))
    return {
        "since_iso": since_iso or "all",
        "registered_verified_tools_count": sum(1 for t in tools if mapping(t).get("verified")),
        "totals": totals, "by_day": dict(sorted(days.items())),
        "furniture_usage": dict(usage.counts),
        "excluded_decision_ids": dict(rejected),
        "round55_natural_milestones": {
            k: {"passed": bool(v), "natural_decision_ids": [chain[-1] for chain in v],
                "evidence_chains": v} for k, v in evidence.items()
        },
    }


def format_markdown(report: dict) -> str:
    lines = [
        "### 每日创造漏斗（按来源严格分离：自然运行 / 隔离实验 / 开发者调用 / 未知）",
        "",
        "| 日期 | 来源 | 心跳 | 静默/休息 | 故障 | 想法/立项 | 写代码/建模 | 测试/预览通过 | 进入房间 | 工具入库(验) | 工具复用 |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for day, buckets in report.get("by_day", {}).items():
        for prov in SOURCES:
            b = buckets[prov]
            if b["heartbeats"] == 0 and b["reused"] == 0:
                continue
            lines.append(
                f"| {day} | {prov} | {b['heartbeats']} | {b['quiet_or_rest']} | {b['llm_errors']} "
                f"| {b['idea']} | {b['code_written']} | {b['test_passed']} | {b['entered_room']} "
                f"| {b['tool_saved_verified']} | {b['reused']} |"
            )
    lines.append("| **累计** | **natural** | " + " | ".join(
        str(report["totals"]["natural"][k])
        for k in ("heartbeats", "quiet_or_rest", "llm_errors", "idea", "code_written", "test_passed", "entered_room", "tool_saved_verified", "reused")
    ) + " |")
    lines.append("")
    lines.append("### 第 55 轮五项自然运行里程碑（仅计 `natural`，隔离不抵扣）")
    labels = {
        "m1_same_project_fix_reverify": "1. 同项目遇错修复复验",
        "m2_model_inspect_revise": "2. 建模看图改版",
        "m3_deploy_and_use_in_room": "3. 作品部署入屋并实际使用",
        "m4_expand_room_and_enter": "4. 扩建房间并进入使用",
        "m5_cross_period_tool_reuse": "5. 跨自然时段复用自制工具",
    }
    for k, label in labels.items():
        m = report["round55_natural_milestones"][k]
        st = f"已达成（{', '.join(m['natural_decision_ids'][:3])}）" if m["passed"] else "待验收（0）"
        lines.append(f"- {label}：**{st}**")
    usage = report.get("furniture_usage", {})
    lines.append(f"\n自制家具 · 实际使用核对（自然记录）　查看 {usage.get('inspection', 0)}　"
                 f"功能使用 {usage.get('functional', 0)}　接触未知 {usage.get('unknown_contact', 0)}")
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(description="《矿泉水的家》每日创造漏斗与自然里程碑报表")
    ap.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    ap.add_argument("--ws-root", type=Path, default=DEFAULT_WS_ROOT)
    ap.add_argument("--since", type=str, default="", help="可选过滤起点 ISO 时间")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    args = ap.parse_args()
    rep = generate_funnel_report(data_dir=args.data_dir, ws_root=args.ws_root, since_iso=args.since)
    if args.json:
        print(json.dumps(rep, ensure_ascii=False, indent=2))
    else:
        print(format_markdown(rep))


if __name__ == "__main__":
    main()
