#!/usr/bin/env python3
"""Controlled 24h Baseline Seal & Single-Instance Desktop Upgrade Gate for Kuangquanshui's Home.

Enforces strict safety invariants before promoting `round67` onto `main` and reloading the desktop wallpaper:
  1. Exclusive flock + completion marker -> strictly idempotent (never executes twice).
  2. Verifies wall clock >= baseline_start + 24h AND effective observed uptime (excluding sleep/downtime
     gaps > 600s) >= 24.0h. If short, honestly reports shortfall and defers without touching PID 95533 or disk!
  3. Seals sanitized 24h observation statistics (zero private text, keys, or raw chats) before touching anything.
  4. Acquires data/.life.lock so no heartbeat/save write is in flight, then backs up data/ outside the Git repo.
  5. Fast-forwards main to target branch (`git merge --ff-only`), restarts single-instance desktop wallpaper,
     verifies new PID != old PID, `/state` fields (`last_execution_fact`, `environment_objects`), 14 items,
     and preserved saves — automatically rolling back to `rollback_sha` + backup if any critical check fails!
"""
from __future__ import annotations

import argparse
import datetime as dt
import fcntl
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

TZ_SHANGHAI = dt.timezone(dt.timedelta(hours=8))
DEFAULT_REPO = (Path.home() / ".gemini/antigravity/scratch/kuangquanshui-home")
DEFAULT_BACKUP_ROOT = (Path.home() / ".gemini/antigravity/scratch/backups")
DEFAULT_BASELINE_START = "2026-12-18T07:48:00+08:00"
DEFAULT_R66_CUTOFF = "2026-12-18T15:24:17+08:00"
DEFAULT_OLD_PID = 95533
DEFAULT_ROLLBACK_SHA = "9fff939"


def _parse_local_iso(ts: str) -> dt.datetime:
    d = dt.datetime.fromisoformat(ts)
    if d.tzinfo is None:
        d = d.replace(tzinfo=TZ_SHANGHAI)
    return d


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _http_state(url: str = "http://127.0.0.1:17890/state", timeout: float = 3.0) -> dict:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception as exc:
        return {"_error": f"{type(exc).__name__}: {exc}"}


def _segment_stats(rows: list[dict]) -> dict:
    total = len(rows)
    faults = [r for r in rows if r.get("degraded") or r.get("execution_status") == "llm_error"]
    non_fault = total - len(faults)
    actions: dict[str, int] = {}
    for r in rows:
        a = str(r.get("action") or ("llm_error" if r.get("degraded") else "unknown"))
        actions[a] = actions.get(a, 0) + 1

    # Consecutive failure episodes & recovery durations
    episodes = []
    cur = []
    for r in rows:
        if r.get("degraded") or r.get("execution_status") == "llm_error":
            cur.append(r)
        else:
            if cur:
                t0 = _parse_local_iso(cur[0]["timestamp"])
                t1 = _parse_local_iso(r["timestamp"])
                episodes.append({
                    "start": cur[0]["timestamp"],
                    "end_fault": cur[-1]["timestamp"],
                    "recovered_at": r["timestamp"],
                    "consecutive_failures": len(cur),
                    "recovery_seconds": round((t1 - t0).total_seconds(), 1),
                    "categories": [str(x.get("llm_error_category") or "legacy_unclassified") for x in cur],
                })
                cur = []
    if cur:
        episodes.append({
            "start": cur[0]["timestamp"],
            "end_fault": cur[-1]["timestamp"],
            "recovered_at": None,
            "consecutive_failures": len(cur),
            "recovery_seconds": None,
            "categories": [str(x.get("llm_error_category") or "legacy_unclassified") for x in cur],
        })

    gaps_gt_420 = []
    downtime_gt_600_sec = 0.0
    missed_ticks_est = 0
    for i in range(1, len(rows)):
        t_prev = _parse_local_iso(rows[i - 1]["timestamp"])
        t_curr = _parse_local_iso(rows[i]["timestamp"])
        sec = (t_curr - t_prev).total_seconds()
        if sec > 420.0:
            gaps_gt_420.append({
                "from": rows[i - 1]["timestamp"],
                "to": rows[i]["timestamp"],
                "gap_seconds": round(sec, 1),
            })
            missed_ticks_est += max(0, int(round(sec / 300.0)) - 1)
        if sec > 600.0:
            downtime_gt_600_sec += max(0.0, sec - 300.0)

    dids = [r.get("decision_id") for r in rows if r.get("decision_id")]
    dup_dids = len(dids) - len(set(dids))

    return {
        "requests_total": total,
        "succeeded": non_fault,
        "failed": len(faults),
        "max_consecutive_failures": max((e["consecutive_failures"] for e in episodes), default=0),
        "fault_episodes": episodes,
        "action_counts": actions,
        "gaps_gt_420s": gaps_gt_420,
        "estimated_missed_ticks": missed_ticks_est,
        "downtime_gt_600s_seconds": round(downtime_gt_600_sec, 1),
        "duplicate_decision_ids": dup_dids,
    }


def audit_baseline(
    repo: Path,
    baseline_start_iso: str = DEFAULT_BASELINE_START,
    r66_cutoff_iso: str = DEFAULT_R66_CUTOFF,
    now_dt: dt.datetime | None = None,
    min_hours: float = 24.0,
) -> dict:
    now = now_dt or dt.datetime.now(TZ_SHANGHAI)
    start_dt = _parse_local_iso(baseline_start_iso)
    r66_dt = _parse_local_iso(r66_cutoff_iso)

    hist_path = repo / "data" / "studio_history.jsonl"
    rows: list[dict] = []
    if hist_path.exists():
        for line in hist_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                r = json.loads(line)
            except ValueError:
                continue
            ts = str(r.get("timestamp", ""))
            if not ts or r.get("trigger_source") not in ("scheduled_heartbeat", "focus_continuation"):
                continue
            try:
                rdt = _parse_local_iso(ts)
            except ValueError:
                continue
            if rdt >= start_dt and rdt <= now + dt.timedelta(seconds=60):
                rows.append(r)

    rows.sort(key=lambda x: str(x.get("timestamp", "")))
    pre_r66 = [r for r in rows if _parse_local_iso(r["timestamp"]) < r66_dt]
    post_r66 = [r for r in rows if _parse_local_iso(r["timestamp"]) >= r66_dt]

    all_stats = _segment_stats(rows)
    wall_elapsed_sec = max(0.0, (now - start_dt).total_seconds())
    # Also include tail gap if latest heartbeat is > 600s old (e.g., Mac just woke from sleep)
    tail_downtime_sec = 0.0
    if rows:
        last_dt = _parse_local_iso(rows[-1]["timestamp"])
        tail_gap = (now - last_dt).total_seconds()
        if tail_gap > 600.0:
            tail_downtime_sec = max(0.0, tail_gap - 300.0)
    total_downtime_sec = all_stats["downtime_gt_600s_seconds"] + tail_downtime_sec
    effective_sec = max(0.0, wall_elapsed_sec - total_downtime_sec)
    min_sec = float(min_hours) * 3600.0
    shortfall_sec = max(0.0, min_sec - effective_sec)
    ready = (now >= start_dt + dt.timedelta(hours=min_hours)) and (effective_sec >= min_sec)
    earliest_ready_at = (now + dt.timedelta(seconds=shortfall_sec)).isoformat(timespec="seconds") if not ready else now.isoformat(timespec="seconds")

    live_state = _http_state()
    studio_state = {}
    ss_path = repo / "data" / ".studio_state.json"
    if ss_path.exists():
        try:
            studio_state = json.loads(ss_path.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            pass

    return {
        "audited_at": now.isoformat(timespec="seconds"),
        "baseline_start": start_dt.isoformat(timespec="seconds"),
        "observation_type": "mixed_version_round60_gdscript_plus_disk_python",
        "min_effective_hours_required": min_hours,
        "wall_elapsed_hours": round(wall_elapsed_sec / 3600.0, 3),
        "detected_downtime_hours": round(total_downtime_sec / 3600.0, 3),
        "effective_observed_hours": round(effective_sec / 3600.0, 3),
        "ready_for_upgrade": ready,
        "shortfall_minutes": round(shortfall_sec / 60.0, 1),
        "earliest_ready_at": earliest_ready_at,
        "live_probe": {
            "room_pid": live_state.get("room_pid"),
            "home_live": live_state.get("home_live"),
            "autonomy_paused": live_state.get("autonomy_paused"),
            "items_count": len((live_state.get("room_layout") or {}).get("items", [])) if isinstance(live_state.get("room_layout"), dict) else None,
            "has_last_execution_fact": "last_execution_fact" in live_state,
            "has_environment_objects": "environment_objects" in live_state,
            "error": live_state.get("_error", ""),
        },
        "studio_state_stats": studio_state.get("stats", {}),
        "overall": all_stats,
        "segments": {
            "seg1_0748_to_1524_pre_r66": _segment_stats(pre_r66),
            "seg2_1524_to_now_post_r66": _segment_stats(post_r66),
        },
    }


def _backup_data(repo: Path, backup_root: Path, tag: str) -> Path:
    dest = backup_root / f"pre_r67_upgrade_{tag}"
    dest.mkdir(parents=True, exist_ok=True)
    data_src = repo / "data"
    if data_src.exists():
        shutil.copytree(data_src, dest / "data", dirs_exist_ok=True)
    return dest


def _wait_for_life_lock(repo: Path, timeout_sec: float = 30.0):
    lock_path = repo / "data" / ".life.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    fh = lock_path.open("a")
    deadline = time.time() + timeout_sec
    while True:
        try:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return fh
        except BlockingIOError:
            if time.time() >= deadline:
                fh.close()
                raise TimeoutError("Timed out waiting for data/.life.lock (in-flight write active)")
            time.sleep(0.5)


def _list_godot_home_pids(repo: Path) -> list[int]:
    proc = subprocess.run(["pgrep", "-f", f"godot.*{repo}"], capture_output=True, text=True)
    if proc.returncode != 0:
        return []
    return [int(x) for x in proc.stdout.split() if x.strip().isdigit()]


def seal_and_upgrade(
    *,
    repo: Path,
    target_branch: str,
    rollback_sha: str,
    state_dir: Path,
    backup_root: Path,
    baseline_start_iso: str,
    min_hours: float,
    dry_run: bool = False,
) -> dict:
    state_dir.mkdir(parents=True, exist_ok=True)
    marker_path = state_dir / "maintenance_r67_completed.json"
    lock_file = state_dir / "maintenance_upgrade.lock"

    with lock_file.open("a") as ml:
        try:
            fcntl.flock(ml, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return {"ok": False, "status": "already_running_locked"}

        if marker_path.exists():
            prev = json.loads(marker_path.read_text(encoding="utf-8"))
            return {"ok": True, "status": "already_completed_idempotent", "previous": prev}

        audit = audit_baseline(repo, baseline_start_iso=baseline_start_iso, min_hours=min_hours)
        if not audit["ready_for_upgrade"]:
            return {
                "ok": False,
                "status": "deferred_insufficient_effective_window",
                "effective_observed_hours": audit["effective_observed_hours"],
                "min_effective_hours_required": min_hours,
                "shortfall_minutes": audit["shortfall_minutes"],
                "earliest_ready_at": audit["earliest_ready_at"],
                "audit": audit,
            }

        sealed_path = state_dir / f"baseline_24h_sealed_{dt.datetime.now(TZ_SHANGHAI).strftime('%Y%m%d_%H%M%S')}.json"
        if dry_run:
            return {"ok": True, "status": "dry_run_ready", "would_seal_to": str(sealed_path), "audit": audit}

        sealed_path.write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")

        # Verify repo working tree is clean before fast-forwarding
        gs = subprocess.run(["git", "-C", str(repo), "status", "--porcelain"], capture_output=True, text=True, check=True)
        if gs.stdout.strip():
            return {"ok": False, "status": "aborted_dirty_working_tree", "dirty_files": gs.stdout.strip().splitlines()[:20]}

        old_pid = int(audit["live_probe"].get("room_pid") or 0)
        old_items = audit["live_probe"].get("items_count")
        tag = dt.datetime.now(TZ_SHANGHAI).strftime("%Y%m%d_%H%M%S")

        life_fh = _wait_for_life_lock(repo, timeout_sec=30.0)
        backup_dir = None
        try:
            backup_dir = _backup_data(repo, backup_root, tag)
            # Fast-forward main to target_branch
            subprocess.run(["git", "-C", str(repo), "merge", "--ff-only", target_branch], capture_output=True, text=True, check=True)
            new_sha = subprocess.run(["git", "-C", str(repo), "rev-parse", "--short", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
        finally:
            fcntl.flock(life_fh, fcntl.LOCK_UN)
            life_fh.close()

        # Controlled single-instance reload
        for pid in _list_godot_home_pids(repo):
            try:
                os.kill(pid, 15)
            except OSError:
                pass
        time.sleep(2.0)
        for pid in _list_godot_home_pids(repo):
            try:
                os.kill(pid, 9)
            except OSError:
                pass
        time.sleep(0.5)

        log_out = state_dir / f"reloaded_home_{tag}.log"
        with log_out.open("w", encoding="utf-8") as lf:
            subprocess.Popen(
                ["bash", str(repo / "run_home.sh")],
                cwd=str(repo),
                stdout=lf,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )

        # Wait up to 25s for new instance HTTP bridge
        post_state = {}
        for _ in range(25):
            time.sleep(1.0)
            st = _http_state()
            if st.get("room_pid") and int(st["room_pid"]) != old_pid:
                post_state = st
                break

        pids_after = _list_godot_home_pids(repo)
        checks = {
            "single_instance": len(pids_after) == 1,
            "pid_changed": bool(post_state.get("room_pid") and int(post_state["room_pid"]) != old_pid),
            "home_live": bool(post_state.get("home_live")),
            "not_paused": post_state.get("autonomy_paused") is False,
            "has_last_execution_fact": "last_execution_fact" in post_state,
            "has_environment_objects": "environment_objects" in post_state,
            "items_preserved": (
                old_items is None
                or len((post_state.get("room_layout") or {}).get("items", [])) == old_items
            ),
        }
        if not all(checks.values()):
            # Auto-rollback cleanly!
            for pid in _list_godot_home_pids(repo):
                try:
                    os.kill(pid, 15)
                except OSError:
                    pass
            time.sleep(1.5)
            subprocess.run(["git", "-C", str(repo), "reset", "--hard", rollback_sha], check=False)
            if backup_dir and (backup_dir / "data").exists():
                shutil.copytree(backup_dir / "data", repo / "data", dirs_exist_ok=True)
            with (state_dir / f"rollback_home_{tag}.log").open("w", encoding="utf-8") as lf:
                subprocess.Popen(["bash", str(repo / "run_home.sh")], cwd=str(repo), stdout=lf, stderr=subprocess.STDOUT, start_new_session=True)
            return {
                "ok": False,
                "status": "rolled_back_post_check_failed",
                "checks": checks,
                "rollback_sha": rollback_sha,
                "backup_dir": str(backup_dir),
                "post_state_keys": sorted(post_state.keys()),
            }

        receipt = {
            "ok": True,
            "status": "upgraded_and_verified",
            "upgraded_at": dt.datetime.now(TZ_SHANGHAI).isoformat(timespec="seconds"),
            "old_pid": old_pid,
            "new_pid": post_state.get("room_pid"),
            "rollback_sha": rollback_sha,
            "deployed_sha": new_sha,
            "sealed_baseline_path": str(sealed_path),
            "backup_dir": str(backup_dir),
            "checks": checks,
        }
        marker_path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding="utf-8")
        return receipt


def main() -> None:
    ap = argparse.ArgumentParser(description="24h Baseline Audit & Controlled Desktop Upgrade Gate")
    ap.add_argument("--repo", type=Path, default=DEFAULT_REPO)
    ap.add_argument("--audit", action="store_true", help="Read-only 24h baseline audit")
    ap.add_argument("--seal-and-upgrade", action="store_true", help="Seal 24h baseline and execute controlled upgrade if ready")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--target-branch", type=str, default="round67")
    ap.add_argument("--rollback-sha", type=str, default=DEFAULT_ROLLBACK_SHA)
    ap.add_argument("--baseline-start", type=str, default=DEFAULT_BASELINE_START)
    ap.add_argument("--min-hours", type=float, default=24.0)
    ap.add_argument("--state-dir", type=Path, default=(Path.home() / ".gemini/antigravity/brain/local/scratch/maintenance_r67"))
    ap.add_argument("--backup-root", type=Path, default=DEFAULT_BACKUP_ROOT)
    args = ap.parse_args()

    if args.seal_and_upgrade:
        res = seal_and_upgrade(
            repo=args.repo,
            target_branch=args.target_branch,
            rollback_sha=args.rollback_sha,
            state_dir=args.state_dir,
            backup_root=args.backup_root,
            baseline_start_iso=args.baseline_start,
            min_hours=args.min_hours,
            dry_run=args.dry_run,
        )
    else:
        res = audit_baseline(args.repo, baseline_start_iso=args.baseline_start, min_hours=args.min_hours)
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
