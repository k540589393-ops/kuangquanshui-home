"""Read-only, per-instance coverage. No model or life-engine calls."""
from __future__ import annotations
import argparse
import datetime as dt
import json
from pathlib import Path
from collections import Counter
from statistics import median

ROOT = Path(__file__).resolve().parents[1]


def read_rows(path):
    if not path.exists():
        return
    # A write in progress can end mid-codepoint. Preserve the break without
    # exposing any content or dropping the next valid observation.
    with path.open("rb") as source:
        for line in source:
            if not line.strip():
                continue
            try:
                data = json.loads(line.decode("utf-8"))
            except (ValueError, RecursionError):
                data = None
            yield data if isinstance(data, dict) else None


def resources(samples):
    """Descriptive trend only. Do not treat a missing counter as zero or infer a leak."""
    report = {}
    for key in ("rss_kb", "fds", "nodes", "orphans", "video_kib", "fps", "draw_calls", "primitives"):
        values = [s.get(key) for s in samples]
        valid = [v if type(v) is int and v >= 0 else None for v in values]
        known = [v for v in valid if v is not None]
        if not known:
            continue
        stats = dict(count=len(known), low=min(known), peak=max(known), latest=valid[-1])
        # Omit the first ten minutes. Compare disjoint 30-minute windows at
        # the two ends of this segment only, with at least ten probes in each.
        start, end = stamp(samples[0]["at"]), stamp(samples[-1]["at"])
        if end - start >= 4200:
            first, last = [], []
            for event, value in zip(samples, valid):
                if value is None:
                    continue
                t = stamp(event["at"])
                if start + 600 <= t < start + 2400:
                    first.append(value)
                if end - 1800 <= t <= end:
                    last.append(value)
            if min(len(first), len(last)) >= 10:
                stats.update(first_median=median(first), last_median=median(last),
                             median_delta=median(last) - median(first))
        report[key] = stats
    return report


def stamp(iso):
    return dt.datetime.fromisoformat(iso).timestamp()


def child_observations(counts):
    """Consecutive positive samples, not proof that the same PID persisted."""
    positive = longest = current = cleared = 0
    for n in counts:
        if type(n) is not int or n < 0:
            current = None
        elif n == 0:
            cleared += bool(current)
            current = 0
        else:
            positive += 1
            current = (current or 0) + 1
            longest = max(longest, current)
    return dict(positive=positive, longest_run=longest,
                current_run=current if counts else None, followed_by_zero=cleared)


def coverage(events, beats, now, hours=24):
    """Require a single uninterrupted segment, including head and tail samples."""
    if hours not in (24, 48):
        raise ValueError("expected 24 or 48 hours")
    started = [i for i, e in enumerate(events) if e and e.get("event") == "started"]
    if not started:
        return {"ready": False, "reason": "no_start"}
    offset = started[-1]
    start = events[offset]
    pid = start.get("pid")
    if type(pid) is not int or pid <= 0:
        return {"ready": False, "reason": "invalid_pid"}
    # Only inspect the last run, even if a PID is reused or the wall clock changes.
    breaks = Counter()
    # A corrupt row has no trustworthy timestamp. Restart at the next
    # observable sample or heartbeat, even when the numerical gap is small.
    last_gap = -1
    beat_gap = None
    try:
        origin = stamp(start["at"])
        live = []
        for e in events[offset:]:
            if e is None:
                last_gap = len(live)
                breaks["unreadable_record"] += 1
            elif e.get("pid") == pid:
                live.append(e)
        if any(e.get("event") == "exit" for e in live):
            return {"ready": False, "reason": "exited", "pid": pid}
        samples = [e for e in live[max(0, last_gap):] if e.get("event") == "sample"]
        if any(stamp(e["at"]) > now for e in live):
            return {"ready": False, "reason": "clock_reversed", "pid": pid}
        times, invalid = [], []
        for beat in beats:
            if beat is None:
                beat_gap = len(times)
                breaks["unreadable_record"] += 1
                continue
            if beat.get("trigger_source") != "scheduled_heartbeat":
                continue
            t = stamp(beat["timestamp"])
            if not origin <= t <= now:
                continue
            if (beat.get("result_ok") is not True or beat.get("action") != "plan"
                    or beat.get("pid", pid) != pid or beat.get("isolated")):
                invalid.append(t)
                continue
            if times and t < times[-1]:
                return {"ready": False, "reason": "heartbeat_order", "pid": pid}
            if not times or t != times[-1]:
                times.append(t)
    except (KeyError, TypeError, ValueError, OverflowError):
        return {"ready": False, "reason": "invalid_timestamp", "pid": pid}
    if not times:
        return {"ready": False, "reason": "awaiting_heartbeat", "pid": pid}

    # A missing probe, pause, or long heartbeat gap ends the current segment.
    # Resume only at a new scheduled beat, never sum disconnected intervals.
    bound = times[0]
    if last_gap >= 0:
        bound = max(bound, stamp(samples[0]["at"]) if samples else now + 1)
    if beat_gap is not None:
        bound = max(bound, times[beat_gap] if beat_gap < len(times) else now + 1)
    for t in invalid:
        breaks["invalid_heartbeat"] += 1
        bound = max(bound, t+1)
    for last, t in zip(times, times[1:]):
        if t - last > 600:
            breaks["heartbeat_gap"] += 1
            bound = max(bound, t)
    prior = times[0]
    ok = []
    for e in samples:
        t = stamp(e["at"])
        if t < times[0]:
            continue
        if t < prior:
            return {"ready": False, "reason": "sample_order", "pid": pid}
        if t - prior > 300:
            breaks["sample_gap"] += 1
            bound = max(bound, t)
        if e.get("bridge") is not True or e.get("paused") is not False:
            breaks["paused_or_unreachable"] += 1
            bound = max(bound, t+1)
        elif e.get("probe_error") or any(type(e.get(k)) is not int or e[k] <= 0 for k in ("rss_kb", "fds")):
            breaks["missing_resources"] += 1
            bound = max(bound, t+1)
        else:
            ok.append(e)
        prior = t
    active = [t for t in times if t >= bound]
    measures = [s for s in ok if active and stamp(s["at"]) >= active[0]]
    fresh = bool(measures and now - stamp(measures[-1]["at"]) <= 300 and now - times[-1] <= 600)
    end = min(stamp(measures[-1]["at"]), times[-1]) if measures else None
    seconds = max(0, end - active[0]) if end else 0
    result = dict(pid=pid, starts=len(started), target_hours=hours, scheduled_beats=len(times),
                  segment_beats=len(active), samples=len(measures), fresh=fresh,
                  first_beat=dt.datetime.fromtimestamp(times[0]).isoformat(),
                  segment_start=dt.datetime.fromtimestamp(active[0]).isoformat() if active else None,
                  latest_beat=dt.datetime.fromtimestamp(times[-1]).isoformat(),
                  covered_seconds=int(seconds), ready=fresh and seconds >= hours * 3600)
    result.update(breaks=dict(breaks), remaining_seconds=max(0, hours*3600-int(seconds)),
                  last_sample=measures[-1]["at"] if measures else None,
                  earliest_end=dt.datetime.fromtimestamp(active[0]+hours*3600).isoformat() if active else None)
    for metric in ("rss_kb", "fds"):
        vals = [m[metric] for m in measures if metric in m]
        result[metric] = dict(count=len(vals), peak=max(vals), latest=vals[-1]) if vals else None
    result["resources"] = resources(measures)
    # Coverage and resource findings are separate. Missing/legacy probes are unknown.
    children = [m.get("zombie_children") for m in measures]
    counts = [n for n in children if type(n) is int and n >= 0]
    latest = children[-1] if children else None
    result["child_observations"] = child_observations(children)
    result["zombie_children"] = dict(
        count=len(counts), peak=max(counts, default=None),
        latest=latest if type(latest) is int and latest >= 0 else None)
    return result


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--hours", type=int, choices=[24, 48], default=24)
    args = ap.parse_args()
    base = ROOT / "data"
    report = coverage(list(read_rows(base / ".desktop_health.jsonl")),
                      read_rows(base / "life_journal.jsonl"), dt.datetime.now().timestamp(), args.hours)
    # A recent log alone cannot prove the desktop is still serving this process.
    if report.get("ready"):
        from desktop_session import sample
        live = sample(report["pid"])
        if (live.get("bridge") is not True or live.get("paused") is not False
                or live.get("probe_error") or not live.get("rss_kb") or not live.get("fds")):
            report.update(ready=False, reason="final_live_check_failed")
    print(json.dumps(report, indent=2))
