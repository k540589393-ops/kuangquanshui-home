#!/usr/bin/env python3
"""
《矿泉水的家》愿望 ↔ 项目 ↔ 作品 ↔ NAS Mem0 通用关联与核实引擎 (Work Linker)

职责：
  1. 用稳定 ID（project_id / wish_id）关联 active_project.json、completed_projects.jsonl、
     room_layout.json 与 wishes.json。
  2. 通用匹配（显式 wish_id 优先，其次基于标题/提案的中文二字词重叠），绝不硬编码特定作品名。
  3. 幂等计算愿望进度：区分 proposed(0.0)、previewed(0.20)、observing(0.35)、
     completed且仍在房间(0.75，仅当模型明确评价 wish_completed=True 才到 1.0)、
     undone/abandoned/已移出房间(0.0，诚实回退进度)。
  4. 将已核实的造物完成/撤销经历按 home_life 机制幂等写回 NAS Mem0 并做回读校验，绝不重复写入。
"""

from __future__ import annotations

import datetime
import hashlib
import json
import re
import urllib.request
from pathlib import Path

from home_storage import atomic_write_json as _atomic_write_json

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"

STOP_BIGRAMS = {"一个", "一张", "一幅", "这个", "那个", "自己", "房间", "小屋", "体素", "画架", "放在", "旁边"}


def _cjk_bigrams(text: str) -> set[str]:
    cleaned = "".join(re.findall(r"[\u4e00-\u9fff]+", str(text or "")))
    if len(cleaned) < 2:
        return set()
    return {cleaned[i : i + 2] for i in range(len(cleaned) - 1)} - STOP_BIGRAMS


def match_wishes_for_project(project: dict, wishes: list[dict]) -> list[dict]:
    """Authoritative wish matching uses ONLY explicit IDs (wish_id / linked_wish_ids / goal_id).
    Text similarity NEVER auto-links or assumes commitment."""
    if not isinstance(project, dict) or not wishes:
        return []
    explicit_ids: set[str] = set()
    wid = str(project.get("wish_id", "")).strip()
    if wid:
        explicit_ids.add(wid)
    for x in (project.get("linked_wish_ids") or []):
        sx = str(x).strip()
        if sx:
            explicit_ids.add(sx)
    gid = str(project.get("goal_id") or project.get("linked_goal_id") or "").strip()
    if gid:
        explicit_ids.add(gid)
        if gid.startswith("goal_"):
            explicit_ids.add(gid[5:])
    if not explicit_ids:
        return []
    matched = []
    for w in wishes:
        if not isinstance(w, dict):
            continue
        w_id = str(w.get("id", "")).strip()
        if w_id and (w_id in explicit_ids or f"goal_{w_id}" in explicit_ids):
            matched.append(w)
    return matched


def match_wish_for_project(project: dict, wishes: list[dict]) -> dict | None:
    """Returns the first explicitly ID-linked wish, or None. Never guesses from text similarity."""
    matches = match_wishes_for_project(project, wishes)
    return matches[0] if matches else None


def suggest_wish_links_for_project(project: dict, wishes: list[dict]) -> list[dict]:
    """Read-only non-authoritative similarity hints. NEVER modifies wishes or merges projects."""
    if not isinstance(project, dict) or not wishes:
        return []
    already_linked = {str(w.get("id", "")) for w in match_wishes_for_project(project, wishes)}
    proj_text = f"{project.get('name', '')} {project.get('title', '')} {project.get('proposal', '')} {project.get('plan', '')}"
    proj_grams = _cjk_bigrams(proj_text)
    if not proj_grams:
        return []
    hints = []
    for w in wishes:
        if not isinstance(w, dict):
            continue
        wid = str(w.get("id", ""))
        if not wid or wid in already_linked:
            continue
        w_text = f"{w.get('title', '')} {w.get('reason', '')}"
        overlap = proj_grams & _cjk_bigrams(w_text)
        if len(overlap) >= 2:
            hints.append({
                "wish_id": wid,
                "wish_title": str(w.get("title", "")),
                "overlap_terms": sorted(overlap)[:4],
                "authoritative": False,
                "hint_only": True,
            })
    return hints


def _stage_contribution(project: dict, present_in_room: bool) -> tuple[float, bool]:
    """Returns (progress_contribution, explicitly_completed_wish)."""
    stage = str(project.get("stage", ""))
    verdict = str(project.get("verdict", ""))
    wish_done = bool(project.get("wish_completed", False))

    if stage in ("undone", "abandoned") or verdict == "undo":
        return (0.0, False)
    if stage == "completed":
        if not present_in_room:
            return (0.0, False)
        return (1.0 if wish_done else 0.75, wish_done)
    if stage in ("observing", "installed"):
        return (0.35 if present_in_room else 0.0, False)
    if stage == "previewed":
        return (0.20, False)
    return (0.0, False)


def reconcile_wishes_with_works(data_dir: Path | None = None) -> dict:
    """
    Idempotently reconciles wishes.json against active_project.json, completed_projects.jsonl,
    and actual room_layout.json presence. Safe to call on every heartbeat or restart.
    """
    base = data_dir or DATA_DIR
    wishes_path = base / "wishes.json"
    active_path = base / "active_project.json"
    completed_path = base / "works" / "completed_projects.jsonl"

    if not wishes_path.exists():
        return {"ok": False, "updated_wishes": []}

    wdoc = json.loads(wishes_path.read_text(encoding="utf-8"))
    wishes: list[dict] = wdoc.get("wishes", [])

    from world_graph import room_inventory
    from studio.state import shelved_projects
    try:
        inventory = room_inventory(base)
        shelved = shelved_projects(base)
    except (ValueError, KeyError, OSError, AttributeError, TypeError):
        return {"ok": False, "updated_wishes": [], "error": "room_evidence_unavailable"}

    def project_key(project):
        rid = project.get("room_id") or "main_room"
        return project["id"] if rid == "main_room" else rid + "/" + project["id"]

    # Collect latest record per project_id (completed history + current active project)
    latest_projects: dict[str, dict] = {}
    if completed_path.exists():
        for line in completed_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                p = json.loads(line)
                pid = str(p.get("id", "")).strip()
                if pid:
                    latest_projects[project_key(p)] = p
            except Exception:
                continue
    for draft in shelved.values():
        if isinstance(draft, dict) and draft.get("id"):
            latest_projects[project_key(draft)] = draft
    if active_path.exists():
        try:
            ap = json.loads(active_path.read_text(encoding="utf-8"))
            pid = str(ap.get("id", "")).strip()
            if pid:
                latest_projects[project_key(ap)] = ap
        except Exception:
            pass

    # Group projects by explicitly linked wish_id(s) (never text similarity!)
    wish_links: dict[str, dict[str, dict]] = {}
    for pid, proj in latest_projects.items():
        matched_wishes = match_wishes_for_project(proj, wishes)
        if not matched_wishes:
            continue
        rid = proj.get("room_id") or "main_room"
        current = inventory.get(rid, {}).get(proj["id"])
        installed = proj.get("installed_sha256") or ""
        present = current is not None and current == installed
        if "live_verified" in proj and not proj["live_verified"] and base.resolve() == DATA_DIR.resolve():
            present = False
        contrib, wish_done = _stage_contribution(proj, present)
        for w in matched_wishes:
            wid = str(w.get("id", ""))
            wish_links.setdefault(wid, {})[pid] = {
                "project_id": proj["id"],
                "room_id": rid,
                "name": str(proj.get("name", pid)),
                "stage": str(proj.get("stage", "")),
                "present_in_room": present,
                "contribution": contrib,
                "wish_completed": wish_done,
                "script_path": str(proj.get("script_path", "")),
                "updated_at": str(proj.get("finished_at") or proj.get("updated_at") or ""),
            }

    updated_ids: list[str] = []
    changed = False
    for w in wishes:
        wid = str(w.get("id", ""))
        links = wish_links.get(wid)
        if links is None and "linked_works" not in w:
            continue

        if "base_progress" not in w:
            w["base_progress"] = float(w.get("progress", 0.0))

        prev_links = w.get("linked_works", {})
        new_links = links or {}
        base_prog = float(w["base_progress"])
        total_contrib = sum(float(v["contribution"]) for v in new_links.values())
        any_explicit_done = any(bool(v.get("wish_completed")) for v in new_links.values())
        new_prog = round(min(1.0, base_prog + total_contrib), 2)
        new_status = "completed" if (any_explicit_done and new_prog >= 1.0) else str(w.get("status", "active"))
        if new_status == "completed" and new_prog < 1.0:
            new_status = "active"

        if (
            prev_links != new_links
            or round(float(w.get("progress", 0.0)), 2) != new_prog
            or str(w.get("status", "active")) != new_status
        ):
            w["linked_works"] = new_links
            w["progress"] = new_prog
            w["status"] = new_status
            updated_ids.append(wid)
            changed = True

    if changed:
        _atomic_write_json(wishes_path, wdoc)

    return {"ok": True, "updated_wishes": updated_ids, "linked_project_count": len(latest_projects)}


def sync_completed_creations_to_mem0(
    memory_cfg: dict,
    data_dir: Path | None = None,
) -> dict:
    """
    Idempotently writes verified completed/undone creation episodes to NAS Mem0
    using a persistent ledger (data/.home_life/creation_ledger.json) so restarts
    or repeated heartbeats NEVER create duplicate Mem0 records.
    """
    if not memory_cfg.get("enabled") or not memory_cfg.get("write_home"):
        return {"ok": False, "status": "mem0_write_disabled", "written": []}

    base = data_dir or DATA_DIR
    completed_path = base / "works" / "completed_projects.jsonl"
    ledger_path = base / ".home_life" / "creation_ledger.json"
    if not completed_path.exists():
        return {"ok": True, "status": "no_completed_works", "written": []}

    ledger = {"sent": {}}
    if ledger_path.exists():
        try:
            ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
        except Exception:
            ledger = {"sent": {}}
    sent: dict = ledger.setdefault("sent", {})

    base_url = str(memory_cfg.get("base_url", "")).rstrip("/")
    user_id = str(memory_cfg.get("user_id", "muika"))
    if not base_url:
        return {"ok": False, "status": "missing_base_url", "written": []}

    written = []
    for line in completed_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            proj = json.loads(line)
        except Exception:
            continue
        stage = str(proj.get("stage", ""))
        if stage not in ("completed", "undone"):
            continue
        pid = str(proj.get("id", ""))
        finished = str(proj.get("finished_at", ""))
        ep_key = hashlib.sha256(f"{pid}:{stage}:{finished}".encode()).hexdigest()[:20]
        if ep_key in sent:
            continue

        day = finished[:10] if len(finished) >= 10 else datetime.date.today().isoformat()
        verdict_cn = "决定保留在房间里" if stage == "completed" else "观察后决定撤销"
        reflection = str(proj.get("reflection", "")).strip()
        content = (
            f"{day}，我在自己的体素小屋里自己写代码做了「{proj.get('name', pid)}」"
            f"（{proj.get('voxel_count', 0)}体素），{verdict_cn}。"
        )
        if reflection:
            content += reflection

        payload = {
            "messages": [{"role": "assistant", "content": content}],
            "user_id": user_id,
            "infer": False,
            "metadata": {
                "kind": "home_creation",
                "source": "kuangquanshui-home",
                "visibility": "local",
                "day": day,
                "creation_id": "creation-" + ep_key,
                "project_id": pid,
                "stage": stage,
            },
        }
        try:
            import room_memory

            request = room_memory.connect(memory_cfg)

            def _lookup_creation() -> str:
                res = request(
                    "/search",
                    {
                        "user_id": user_id,
                        "query": content,
                        "top_k": 5,
                        "filters": {
                            "kind": "home_creation",
                            "source": "kuangquanshui-home",
                            "creation_id": "creation-" + ep_key,
                        },
                    },
                )
                rows = res if isinstance(res, list) else res.get("results", [])
                for row in rows if isinstance(rows, list) else []:
                    if isinstance(row, dict) and isinstance(row.get("metadata"), dict):
                        if row["metadata"].get("creation_id") == "creation-" + ep_key and row.get("id"):
                            return str(row["id"])
                return ""

            mem_id = _lookup_creation()
            if not mem_id:
                request("/memories", payload)
                mem_id = _lookup_creation()
            if not mem_id:
                return {"ok": False, "status": "mem0_no_readback", "written": written}

            sent[ep_key] = {
                "project_id": pid,
                "stage": stage,
                "day": day,
                "creation_id": "creation-" + ep_key,
                "mem0_id": mem_id,
                "written_at": datetime.datetime.now().isoformat(timespec="seconds"),
            }
            _atomic_write_json(ledger_path, ledger)
            written.append(sent[ep_key])
        except Exception as exc:
            return {"ok": False, "status": f"mem0_error:{type(exc).__name__}", "written": written}

    return {"ok": True, "status": "synced", "written": written, "total_sent": len(sent)}
